import { useRef, useState } from "react";

const API_BASE      = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const UI_FILES      = ["login_context.json", "login.json", "login_context.md"];
const MAX_PROMPT_LEN = 2_000;
const EXAMPLES      = [
  "Find the login button",
  "How do I reset my password?",
  "What fields are on this page?",
];

/** Calls the analyse endpoint and returns the parsed JSON body. */
async function analyzeTask(userPrompt, targetFile, signal) {
  const res = await fetch(`${API_BASE}/api/v1/analyze-task`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_prompt: userPrompt, target_ui_file: targetFile }),
    signal,
  });
  const json = await res.json();
  if (!res.ok) throw new Error(json.detail || `HTTP ${res.status}`);
  if (json.status !== "success" || !json.data) throw new Error("Unexpected response format.");
  return json;
}

const I = {
  Cpu: () => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/>
      <path d="M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/>
    </svg>
  ),
  Brain: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M9.5 2A2.5 2.5 0 0 1 12 4.5v15a2.5 2.5 0 0 1-4.96-.46 2.5 2.5 0 0 1-2.96-3.08 3 3 0 0 1-.34-5.58 2.5 2.5 0 0 1 1.32-4.24 2.5 2.5 0 0 1 4.44-1.14z"/>
      <path d="M14.5 2A2.5 2.5 0 0 0 12 4.5v15a2.5 2.5 0 0 0 4.96-.46 2.5 2.5 0 0 0 2.96-3.08 3 3 0 0 0 .34-5.58 2.5 2.5 0 0 0-1.32-4.24 2.5 2.5 0 0 0-4.44-1.14z"/>
    </svg>
  ),
  CheckList: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
    </svg>
  ),
  Search: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
    </svg>
  ),
  AlertCircle: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
    </svg>
  ),
  Code2: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="m18 16 4-4-4-4"/><path d="m6 8-4 4 4 4"/><path d="m14.5 4-5 16"/>
    </svg>
  ),
  Shield: () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
    </svg>
  ),
  Server: () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/>
      <line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/>
    </svg>
  ),
  Layers: () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <polygon points="12 2 2 7 12 12 22 7 12 2"/>
      <polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>
    </svg>
  ),
  Play: () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
      <polygon points="5 3 19 12 5 21 5 3"/>
    </svg>
  ),
  RotateCcw: () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 .49-3.96"/>
    </svg>
  ),
  ChevronDown: () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="6 9 12 15 18 9"/>
    </svg>
  ),
  ChevronRight: () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="9 18 15 12 9 6"/>
    </svg>
  ),
  Check: () => (
    <svg width="11" height="11" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="20 6 9 17 4 12"/>
    </svg>
  ),
  ExternalLink: () => (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>
      <polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>
    </svg>
  ),
};

function Topbar() {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        {/* Brand */}
        <a href="#" className="topbar-brand">
          <div className="brand-icon" aria-hidden="true">
            <I.Cpu />
          </div>
          <span className="brand-name">UIAgent</span>
          <span className="brand-tag">Beta</span>
        </a>

        {/* Navigation */}
        <nav className="topbar-nav" aria-label="Primary">
          <a href="#analyze" className="nav-link">Analyze</a>
          <a
            href={`${API_BASE}/docs`}
            target="_blank"
            rel="noopener noreferrer"
            className="nav-link"
          >
            API Docs
          </a>
          <a
            href={`${API_BASE}/health`}
            target="_blank"
            rel="noopener noreferrer"
            className="nav-link"
          >
            Health Check
          </a>
        </nav>
      </div>
    </header>
  );
}

function PageHeader() {
  return (
    <section className="page-header">
      <div className="page-header-inner">
        {/* Status pill */}
        <div className="status-pill" aria-label="Service status: live">
          <span className="status-pip" aria-hidden="true" />
          Gemini 2.5 Flash Live
        </div>

        <h1 className="page-title">
          UI Task Analysis<br />
          <span className="page-title-accent">Powered by AI Reasoning</span>
        </h1>

        <p className="page-desc">
          Describe any interface task in plain language. The agent reads your UI
          files, reasons step-by-step, and outputs precise instructions.
        </p>

        {/* Trust row */}
        <div className="trust-row">
          <div className="trust-item">
            <I.Shield />
            <span>Sandboxed tools</span>
          </div>
          <div className="trust-sep" aria-hidden="true" />
          <div className="trust-item">
            <I.Server />
            <span>FastAPI MCP backend</span>
          </div>
          <div className="trust-sep" aria-hidden="true" />
          <div className="trust-item">
            <I.Layers />
            <span>Next.js frontend</span>
          </div>
        </div>
      </div>
    </section>
  );
}

// Loading Indicator
function LoadingCard() {
  return (
    <div className="loading-card" aria-live="polite" aria-label="AI agent processing">
      <div className="loading-bar-track" aria-hidden="true">
        <div className="loading-bar-fill" />
      </div>
      <p className="loading-title">Agent is analyzing</p>
      <p className="loading-sub">Reading file · Reasoning · Generating steps</p>
    </div>
  );
}

//  Thought Process 
function ThoughtProcess({ thoughts }) {
  if (!thoughts?.length) return null;
  return (
    <div className="card card-accent-left">
      <div className="card-head">
        <div className="card-head-icon">
          <I.Brain />
        </div>
        <span className="card-title">Reasoning trace</span>
        <div className="card-meta">
          <span className="tag tag-neutral">{thoughts.length} steps</span>
        </div>
      </div>
      <ol className="thoughts-list" aria-label="AI reasoning steps">
        {thoughts.map((t, i) => (
          <li key={i} className="thought-row">
            <span className="thought-num">{String(i + 1).padStart(2, "0")}</span>
            <span className="thought-text">{t}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

//  Step List 
function StepList({ steps }) {
  const [checked, setChecked] = useState({});
  if (!steps?.length) return null;

  const toggle = (i) => setChecked((p) => ({ ...p, [i]: !p[i] }));
  const doneCount = steps.filter((_, i) => checked[i]).length;
  const allDone   = doneCount === steps.length;

  return (
    <div className="card card-accent-blue">
      <div className="card-head">
        <div className="card-head-icon">
          <I.CheckList />
        </div>
        <span className="card-title">Instructions</span>
        <div className="card-meta">
          <span className="step-prog">{doneCount}/{steps.length}</span>
          {allDone && <span className="tag tag-success">Complete</span>}
        </div>
      </div>

      <ol className="steps-list" aria-label="Generated instructions">
        {steps.map((s, i) => (
          <li
            key={i}
            className={`step-row${checked[i] ? " done" : ""}`}
            onClick={() => toggle(i)}
            role="checkbox"
            aria-checked={!!checked[i]}
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && toggle(i)}
          >
            <span className="step-num" aria-hidden="true">{s.step}</span>
            <span className="step-text">{s.action}</span>
            <span className="step-tick" aria-hidden="true">
              {checked[i] && <I.Check />}
            </span>
          </li>
        ))}
      </ol>
      <p className="step-hint">Click or press Enter on a step to mark it complete.</p>
    </div>
  );
}

//  JSON Inspector 
function JSONInspector({ data }) {
  const [open, setOpen] = useState(false);
  if (!data) return null;
  return (
    <div className="card">
      <button
        className="inspector-toggle"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        {open ? <I.ChevronDown /> : <I.ChevronRight />}
        {open ? "Hide" : "Inspect"} raw JSON response
      </button>
      {open && (
        <pre className="raw-block" aria-label="Raw JSON response">
          {JSON.stringify(data, null, 2)}
        </pre>
      )}
    </div>
  );
}

//  Main App 
export default function App() {
  const [prompt, setPrompt]     = useState("Find the login button and explain how to log in.");
  const [targetFile, setTarget] = useState("login_context.json");
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState(null);
  const [result, setResult]     = useState(null);
  const [rawResponse, setRaw]   = useState(null);
  const abortRef                = useRef(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!prompt.trim()) return;
    if (prompt.length > MAX_PROMPT_LEN) {
      setError(`Prompt must not exceed ${MAX_PROMPT_LEN} characters.`);
      return;
    }

    // Cancel any in-flight request before starting a new one.
    abortRef.current?.abort();
    abortRef.current = new AbortController();

    setLoading(true);
    setError(null);
    setResult(null);
    setRaw(null);

    try {
      const json = await analyzeTask(prompt, targetFile, abortRef.current.signal);
      setRaw(json);
      setResult(json.data);
    } catch (err) {
      if (err.name !== "AbortError") {
        setError(err.message || "An unknown error occurred.");
      }
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    abortRef.current?.abort();
    setResult(null);
    setRaw(null);
    setError(null);
  };

  return (
    <div className="app-container">

      {/*  Topbar  */}
      <Topbar />

      {/*  Page header  */}
      <PageHeader />

      {/*  Main content  */}
      <main className="main-content" id="analyze">

        {/*  Query form  */}
        <div className="card card-accent-blue">
          <div className="card-head">
            <div className="card-head-icon">
              <I.Search />
            </div>
            <span className="card-title">New analysis</span>
          </div>

          <form onSubmit={handleSubmit} className="form-stack" noValidate>
            {/* File selector */}
            <div className="form-row">
              <label htmlFor="file-select" className="form-label">
                UI file
              </label>
              <select
                id="file-select"
                className="form-select"
                value={targetFile}
                onChange={(e) => setTarget(e.target.value)}
                disabled={loading}
              >
                {UI_FILES.map((f) => (
                  <option key={f} value={f}>{f}</option>
                ))}
              </select>
            </div>

            {/* Prompt */}
            <div className="form-row">
              <label htmlFor="prompt" className="form-label">
                Instruction
              </label>
              <textarea
                id="prompt"
                className="form-textarea"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                rows={3}
                maxLength={MAX_PROMPT_LEN}
                placeholder="e.g. Find the login button and explain how to log in."
                disabled={loading}
              />
            </div>

            {/* Actions */}
            <div className="form-actions">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={loading || !prompt.trim()}
              >
                <I.Play />
                {loading ? "Analyzing…" : "Run agent"}
              </button>
              {(result || error) && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={reset}
                >
                  <I.RotateCcw />
                  Reset
                </button>
              )}
            </div>
          </form>

          {/* Suggestion chips */}
          <div className="suggestions">
            <span className="suggestions-label">Try:</span>
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                className="chip"
                onClick={() => setPrompt(ex)}
                disabled={loading}
                type="button"
              >
                {ex}
              </button>
            ))}
          </div>
        </div>

        {/*  Loading  */}
        {loading && <LoadingCard />}

        {/*  Error  */}
        {error && !loading && (
          <div className="card" role="alert" aria-live="assertive">
            <div className="card-head">
              <div className="card-head-icon err"><I.AlertCircle /></div>
              <span className="card-title">Request failed</span>
            </div>
            <p className="error-msg">{error}</p>
            <p className="error-hint">
              Make sure the FastAPI backend is running at{" "}
              <code>{API_BASE}</code> and{" "}
              <code>GEMINI_API_KEY</code> is set in{" "}
              <code>src/backend/.env</code>.
            </p>
          </div>
        )}

        {/*  Results  */}
        {result && !loading && (
          <>
            <div className="divider-row" aria-hidden="true">
              <div className="divider-line" />
              <span className="divider-label">Results</span>
              <div className="divider-line" />
            </div>
            <div className="results-section">
              <ThoughtProcess thoughts={result.thought_process} />
              <StepList steps={result.steps} />
              <JSONInspector data={rawResponse} />
            </div>
          </>
        )}
      </main>

      {/*  Footer  */}
      <footer className="site-footer">
        <div className="site-footer-inner">
          <a href="#" className="footer-brand">
            <div className="footer-brand-icon" aria-hidden="true"><I.Cpu /></div>
            UIAgent
          </a>
          <nav className="footer-nav" aria-label="Footer">
            <a
              href={`${API_BASE}/docs`}
              target="_blank"
              rel="noopener noreferrer"
              className="footer-lnk"
            >
              API Docs
            </a>
            <a
              href={`${API_BASE}/health`}
              target="_blank"
              rel="noopener noreferrer"
              className="footer-lnk"
            >
              Health
            </a>
            <a
              href="https://ai.google.dev"
              target="_blank"
              rel="noopener noreferrer"
              className="footer-lnk"
            >
              Gemini
            </a>
          </nav>
          <p className="footer-copy">
            Gemini 2.5 Flash &middot; FastAPI &middot; Next.js &middot;{" "}
            &copy; {new Date().getFullYear()} UIAgent. All rights reserved.
          </p>
        </div>
      </footer>

    </div>
  );
}