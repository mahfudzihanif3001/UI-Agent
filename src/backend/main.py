"""
UI Analysis AI Agent — FastAPI Backend
=======================================
This file is the entire backend. Read it top-to-bottom:

  1. CONFIGURATION    — load .env, validate API key, set constants
  2. PYDANTIC MODELS  — define the HTTP request/response shapes
  3. MCP TOOL SPECS   — declare which local tools Gemini may call
  4. SYSTEM PROMPT    — few-shot + CoT instructions for the model
  5. TOOL EXECUTOR    — sandboxed implementations of each tool
  6. AGENTIC LOOP     — the core Gemini ↔ tool-call feedback loop
  7. API ENDPOINTS    — POST /api/v1/analyze-task, GET /health, GET /

The key idea: Gemini decides WHAT to do (call a tool vs. answer).
The backend decides HOW to do it (executes tools, feeds results back).

Endpoint:
  POST /api/v1/analyze-task
    body   : { "user_prompt": str, "target_ui_file": str }
    returns: { "status": "success", "data": { "thought_process": [...], "steps": [...] } }
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import google.generativeai as genai
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator

# ---------------------------------------------------------------------------
# 1. CONFIGURATION
# ---------------------------------------------------------------------------
load_dotenv()  # Read variables from src/backend/.env into os.environ

GEMINI_API_KEY: str       = os.getenv("GEMINI_API_KEY", "")
UI_FILES_DIR:   Path      = Path(os.getenv("UI_FILES_DIR", Path(__file__).parent / "ui_files")).resolve()
CORS_ORIGINS:   list[str] = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

MODEL          = "gemini-2.5-flash"   # Model used for all API calls
MAX_ITERATIONS = 10                   # Max tool-call rounds before giving up
MAX_PROMPT_LEN = 2_000               # Character cap on user prompts (synced with frontend)

# Fail fast — do not start without a valid API key.
if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is not set. Add it to src/backend/.env before starting.")

genai.configure(api_key=GEMINI_API_KEY)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

# Optional psutil for enriched health metrics.
try:
    import psutil as _psutil
except ImportError:
    _psutil = None

# ---------------------------------------------------------------------------
# 2. FASTAPI APP + CORS
# ---------------------------------------------------------------------------
app = FastAPI(
    title="UI Analysis AI Agent",
    description="MCP-style agentic pipeline powered by Gemini 2.5 Flash.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# ---------------------------------------------------------------------------
# 3. PYDANTIC MODELS  (define the API contract in Python types)
# ---------------------------------------------------------------------------
class AnalyzeRequest(BaseModel):
    """Incoming request body for POST /api/v1/analyze-task."""
    user_prompt:    str
    target_ui_file: str = "login_context.json"

    @field_validator("user_prompt")
    @classmethod
    def validate_prompt(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("user_prompt must not be empty.")
        if len(v) > MAX_PROMPT_LEN:
            raise ValueError(f"user_prompt must not exceed {MAX_PROMPT_LEN} characters.")
        return v

    @field_validator("target_ui_file")
    @classmethod
    def validate_filename(cls, v: str) -> str:
        name = Path(v).name
        if name != v:
            raise ValueError("target_ui_file must be a plain filename, not a path.")
        return name


class Step(BaseModel):
    """A single numbered action in the generated instructions."""
    step:   int
    action: str


class AgentData(BaseModel):
    """The AI's response payload: reasoning trace + action list."""
    thought_process: list[str]
    steps:           list[Step]


class AnalyzeResponse(BaseModel):
    """Top-level HTTP response wrapper."""
    status: str
    data: AgentData


# ---------------------------------------------------------------------------
# 4. MCP TOOL DEFINITIONS
#
# These plain Python dicts describe the three tools the agent can call.
# _build_gemini_tools() converts them into the Gemini SDK proto format.
# Gemini reads these descriptions to decide WHEN and HOW to call each tool.
# ---------------------------------------------------------------------------
_MCP_TOOL_SPECS: list[dict] = [
    {
        "name": "read_ui_file",
        "description": (
            "Reads a mock UI context file from the local ui_files directory. "
            "Returns the full structured content (JSON, XML, or Markdown). "
            "Always call this before generating instructions."
        ),
        "parameters": {
            "properties": {
                "filepath": {"description": "Filename to read, e.g. 'login_context.json'. Plain filename only."},
            },
            "required": ["filepath"],
        },
    },
    {
        "name": "list_ui_files",
        "description": "Lists all available mock UI files in the ui_files directory.",
        "parameters": {"properties": {}, "required": []},
    },
    {
        "name": "search_element",
        "description": (
            "Searches for a UI element within a UI file by id, class name, or HTML tag. "
            "Returns all matching elements."
        ),
        "parameters": {
            "properties": {
                "filepath": {"description": "Filename of the UI file to search."},
                "query":    {"description": "ID, class name, or tag name to search for."},
            },
            "required": ["filepath", "query"],
        },
    },
]


def _build_gemini_tools() -> genai.protos.Tool:
    """
    Convert _MCP_TOOL_SPECS (plain dicts) into Gemini SDK proto objects.
    This is called once per agentic loop run to attach tool definitions to the model.
    """
    declarations = []
    for spec in _MCP_TOOL_SPECS:
        props = {
            k: genai.protos.Schema(
                type=genai.protos.Type.STRING,
                description=v.get("description", ""),
            )
            for k, v in spec["parameters"]["properties"].items()
        }
        declarations.append(
            genai.protos.FunctionDeclaration(
                name=spec["name"],
                description=spec["description"],
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties=props,
                    required=spec["parameters"].get("required", []),
                ),
            )
        )
    return genai.protos.Tool(function_declarations=declarations)

# ---------------------------------------------------------------------------
# System prompt (few-shot + chain-of-thought enforcement)
# ---------------------------------------------------------------------------
_SYSTEM_PROMPT = """You are an expert UI Analyst AI Agent. You analyze structured UI context \
files (JSON/XML/Markdown) and generate precise, step-by-step task instructions.

STRICT RULES:
1. You MUST respond ONLY with valid JSON. No prose, no markdown fences outside the JSON.
2. Your final answer MUST follow this exact schema:
   {
     "thought_process": ["<internal reasoning string>", ...],
     "steps": [
       {"step": <integer starting at 1>, "action": "<user-facing instruction string>"}
     ]
   }
3. "thought_process" documents EACH observation you made while reading the UI file.
   Every entry must reference a real element (tag, id, class, or text) found in the file.
4. "steps" contains numbered, clear, user-facing action instructions.
5. Always call the read_ui_file or search_element tool BEFORE generating your final answer.
   Never invent UI elements that are not present in the file.
6. If a requested element is not found, include a step: "Element not found in the current UI."

--- FEW-SHOT EXAMPLE 1 ---
User: "How do I submit the search form?"
After calling read_ui_file and finding: {"tag":"input","id":"search-btn","type":"submit","value":"Search"}

Response:
{
  "thought_process": [
    "Read the UI file and located form elements.",
    "Found an <input> element with id='search-btn', type='submit', value='Search'.",
    "This confirms the search submission button exists."
  ],
  "steps": [
    {"step": 1, "action": "Type your search query into the search input field."},
    {"step": 2, "action": "Click the 'Search' button (id: search-btn) to submit the form."}
  ]
}

--- FEW-SHOT EXAMPLE 2 ---
User: "Find the username and password fields."
After calling read_ui_file and finding input elements with id='user-name' and id='password':

Response:
{
  "thought_process": [
    "Read the UI file successfully.",
    "Located <input> with id='user-name', type='text', placeholder='Username'.",
    "Located <input> with id='password', type='password', placeholder='Password'.",
    "Both fields belong to a login form."
  ],
  "steps": [
    {"step": 1, "action": "Click on the 'Username' field (id: user-name)."},
    {"step": 2, "action": "Type your username into the field."},
    {"step": 3, "action": "Click on the 'Password' field (id: password)."},
    {"step": 4, "action": "Type your password into the field."}
  ]
}
--- END EXAMPLES ---
"""

# ---------------------------------------------------------------------------
# 5. SANDBOXED TOOL EXECUTOR
#
# Each function below implements one MCP tool.
# IMPORTANT: _safe_resolve() ensures the agent can ONLY read files inside
# the ui_files/ directory — path traversal attacks are blocked here.
# ---------------------------------------------------------------------------

def _safe_resolve(filename: str) -> Path:
    """
    Convert a bare filename into a safe, absolute path inside UI_FILES_DIR.

    Security: strips any directory components (so '../../etc/passwd' becomes
    just 'passwd') and then verifies the resolved path is still inside
    UI_FILES_DIR using the stdlib Path.is_relative_to() method.
    """
    resolved = (UI_FILES_DIR / Path(filename).name).resolve()
    if not resolved.is_relative_to(UI_FILES_DIR):
        raise PermissionError(f"Access denied: '{filename}' resolves outside the ui_files directory.")
    return resolved


def _tool_read_ui_file(filepath: str) -> str:
    """Read the full contents of a UI file. Returns a JSON error string on failure."""
    try:
        path    = _safe_resolve(filepath)
        content = path.read_text(encoding="utf-8")
        logger.info("tool_read_ui_file: %s (%d bytes)", filepath, len(content))
        return content
    except FileNotFoundError:
        return json.dumps({"error": f"File '{filepath}' not found in ui_files directory."})
    except PermissionError as exc:
        return json.dumps({"error": str(exc)})


def _tool_list_ui_files() -> str:
    """List all file names in ui_files/. Used by the agent for discovery."""
    files = sorted(f.name for f in UI_FILES_DIR.iterdir() if f.is_file())
    logger.info("tool_list_ui_files: %d file(s)", len(files))
    return json.dumps({"files": files})


def _tool_search_element(filepath: str, query: str) -> str:
    """
    Search a UI JSON file for elements whose serialised form contains *query*.
    Works with both top-level lists and dicts that have an 'elements' key.
    """
    try:
        path  = _safe_resolve(filepath)
        data  = json.loads(path.read_text(encoding="utf-8"))

        elements: list[dict] = []
        if isinstance(data, list):
            elements = data
        elif isinstance(data, dict) and "elements" in data:
            elements = [
                {"tag": el.get("tag", ""), **el.get("attrs", {}), "text": el.get("text", "")}
                for el in data["elements"]
            ]

        query_lower = query.lower()
        matches     = [el for el in elements if query_lower in json.dumps(el).lower()]
        logger.info("tool_search_element: query='%s' → %d match(es)", query, len(matches))
        return json.dumps({"matches": matches, "count": len(matches)})
    except Exception as exc:
        return json.dumps({"error": str(exc)})


# Dispatch table: map tool name → lambda that calls the right function.
# Using a dict instead of if/elif keeps _execute_tool() O(1) and easy to extend.
_TOOL_DISPATCH: dict = {
    "read_ui_file":   lambda args: _tool_read_ui_file(args["filepath"]),
    "list_ui_files":  lambda _:    _tool_list_ui_files(),
    "search_element": lambda args: _tool_search_element(args["filepath"], args["query"]),
}


def _execute_tool(tool_name: str, tool_args: dict) -> str:
    """
    Entry point for all tool calls from the agentic loop.
    Returns a JSON string that gets fed back to Gemini as a tool_result.
    """
    handler = _TOOL_DISPATCH.get(tool_name)
    if handler is None:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    return handler(tool_args)


# ---------------------------------------------------------------------------
# 6. AGENTIC LOOP
#
# This is the core of the project. The loop works like this:
#
#   STEP 1: Send the user's prompt + tool definitions to Gemini.
#   STEP 2: Gemini responds — it either wants to call a tool OR is done.
#   STEP 3a (tool call): Execute the tool locally, send the result back → go to STEP 2.
#   STEP 3b (done): Parse Gemini's JSON text response and return it.
#
# The agent is autonomous: we never hardcode WHICH tool to call or when.
# Gemini decides that by itself based on the prompt and tool descriptions.
# ---------------------------------------------------------------------------

def run_agentic_loop(user_prompt: str, target_file: str) -> dict:
    """
    Drive the Gemini MCP agentic loop until the model produces its final answer.

    Parameters
    ----------
    user_prompt : str
        The user's natural-language request (e.g. "Find the login button").
    target_file : str
        The UI file name the agent should focus on (e.g. "login_context.json").

    Returns
    -------
    dict
        Parsed JSON from Gemini with keys: thought_process, steps, _meta.

    Raises
    ------
    RuntimeError
        If MAX_ITERATIONS rounds pass without a final answer.
    """
    # Build the model once — system prompt and tools are attached here.
    model = genai.GenerativeModel(
        model_name=MODEL,
        system_instruction=_SYSTEM_PROMPT,
        tools=[_build_gemini_tools()],
    )
    # disable_automatic_function_calling=False means WE handle tool execution,
    # not the SDK — this gives us full control and logging.
    chat = model.start_chat(enable_automatic_function_calling=False)

    initial_message = (
        f"Target UI file: {target_file}\n\n"
        f"User request: {user_prompt}\n\n"
        "Read the target UI file using your tools, then respond with the "
        "structured JSON analysis as described in your instructions."
    )

    input_tokens  = 0
    output_tokens = 0

    # STEP 1 — send the initial user message.
    response = chat.send_message(initial_message)

    for iteration in range(MAX_ITERATIONS):  # hard cap prevents infinite loops
        logger.info("Agentic loop — iteration %d", iteration + 1)

        try:
            # Accumulate token counts across all loop iterations for cost tracking.
            input_tokens  += response.usage_metadata.prompt_token_count or 0
            output_tokens += response.usage_metadata.candidates_token_count or 0
        except Exception:
            pass  # usage_metadata may be absent in some SDK versions

        # STEP 2 — check whether Gemini wants to call a tool.
        # Gemini embeds a function_call part in the response when it needs data.
        fn_call = next(
            (part.function_call for part in response.parts if part.function_call.name),
            None,  # None means no tool call — Gemini is done
        )

        if fn_call:
            # STEP 3a — TOOL CALL PATH
            tool_name  = fn_call.name
            tool_args  = dict(fn_call.args)
            logger.info("Tool call: %s(%s)", tool_name, tool_args)

            # Execute the tool locally (sandboxed, never hits the network)
            result_str = _execute_tool(tool_name, tool_args)

            # Feed the tool result back to Gemini so it can continue reasoning.
            response = chat.send_message(
                genai.protos.Content(
                    parts=[
                        genai.protos.Part(
                            function_response=genai.protos.FunctionResponse(
                                name=tool_name,
                                response={"result": result_str},
                            )
                        )
                    ]
                )
            )
            continue  # go back to STEP 2

        # STEP 3b — DONE PATH
        # No function_call in this response means Gemini has finished reasoning
        # and produced its final JSON text answer.
        parsed = _extract_json(response.text)
        parsed["_meta"] = {
            "model":               MODEL,
            "total_input_tokens":  input_tokens,
            "total_output_tokens": output_tokens,
            # Gemini 2.5 Flash pricing: ~$0.075 / 1M input, $0.30 / 1M output
            "estimated_cost_usd": round(
                (input_tokens * 0.075 + output_tokens * 0.30) / 1_000_000, 6
            ),
            "iterations": iteration + 1,
            "timestamp":  datetime.now(timezone.utc).isoformat(),
        }
        return parsed

    raise RuntimeError(f"Agentic loop exceeded {MAX_ITERATIONS} iterations without a final answer.")


def _extract_json(text: str) -> dict:
    """
    Robustly extract the first valid JSON object from *text*.

    Tries three strategies in order:
      1. Direct parse   — the happy path when the model returns clean JSON.
      2. Markdown fence — strips ```json ... ``` wrappers the model sometimes adds.
      3. Brace search   — finds the outermost { } block as a last resort.
    """
    text = text.strip()

    # Strategy 1: direct parse (model returned clean JSON)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Strategy 2: strip markdown code fences (```json ... ``` or ``` ... ```)
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # Strategy 3: find the outermost { } block when there is surrounding prose
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not parse JSON from model response: {text[:500]}")


# ---------------------------------------------------------------------------
# 7. API ENDPOINTS
# ---------------------------------------------------------------------------

@app.post("/api/v1/analyze-task", response_model=AnalyzeResponse)
async def analyze_task(request: AnalyzeRequest):
    """
    Main endpoint — receives a user prompt + UI file name, runs the agentic
    loop, and returns structured step-by-step instructions.

    Pydantic validates the request body before this function is called,
    so by the time we reach run_agentic_loop() the inputs are already safe.
    """
    logger.info(
        "Request | prompt='%s…' | file='%s'",
        request.user_prompt[:60],
        request.target_ui_file,
    )

    try:
        result = run_agentic_loop(request.user_prompt, request.target_ui_file)
    except Exception as exc:
        logger.exception("Agentic loop failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    # Strip the internal _meta key; it is not part of AnalyzeResponse schema.
    # (It appears in the raw JSON the frontend can inspect via JSONInspector.)
    thought_process = result.get("thought_process", [])
    steps = [
        {"step": s["step"], "action": s["action"]}
        for s in result.get("steps", [])
    ]

    return {
        "status": "success",
        "data": {
            "thought_process": thought_process,
            "steps": steps,
        },
    }


@app.get("/health")
def health_check():
    """Liveness probe — returns system resource stats when psutil is available."""
    payload: dict = {
        "status":   "ok",
        "model":    MODEL,
        "ui_files": sorted(f.name for f in UI_FILES_DIR.iterdir() if f.is_file()),
    }
    if _psutil:
        payload.update(
            cpu_percent=_psutil.cpu_percent(interval=0.5),
            ram_used_mb=round(_psutil.virtual_memory().used / 1_048_576, 1),
            ram_percent=_psutil.virtual_memory().percent,
        )
    return payload


@app.get("/")
def root():
    return {
        "message": "UI Analysis AI Agent (Gemini)",
        "docs":    "/docs",
        "health":  "/health",
        "analyze": "POST /api/v1/analyze-task",
    }
