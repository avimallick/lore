import { useEffect, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function api(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || response.statusText);
  }
  return response.json();
}

function SignalScores({ signals }) {
  if (!signals) return null;
  const keys = ["resolution", "authority", "consensus", "repetition", "durability"];
  return (
    <div className="signals" title="resolution / authority / consensus / repetition / durability">
      {keys.map((key) => (
        <div className="signal" key={key} title={key}>
          {signals[key]}
        </div>
      ))}
    </div>
  );
}

function CaseList({ cases, selectedId, onSelect }) {
  return (
    <div className="panel">
      <h2>Cases</h2>
      {cases.length === 0 && <p className="muted">No cases ingested yet.</p>}
      {cases.map((item) => {
        const ext = item.latest_extraction;
        const surfaceable = ext?.surfaceable;
        return (
          <div
            key={item.id}
            className={`case-item ${selectedId === item.id ? "selected" : ""}`}
            onClick={() => onSelect(item.id)}
          >
            <div>
              <strong>{item.source_ref}</strong>
            </div>
            <div>{item.title}</div>
            {ext ? (
              <>
                <div style={{ marginTop: 8 }}>
                  <span className="chip">{ext.primary_label}</span>
                  <span className="chip">{ext.confidence}</span>
                  <span className={`chip ${surfaceable ? "surfaceable" : "not-surfaceable"}`}>
                    {surfaceable ? "surfaceable" : "not surfaceable"}
                  </span>
                  {item.partial_visibility && <span className="badge">partial view</span>}
                </div>
                <SignalScores signals={ext} />
              </>
            ) : (
              <p className="muted">Not extracted</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

function CaseDetail({ detail }) {
  if (!detail) {
    return (
      <div className="panel">
        <h2>Case detail</h2>
        <p className="muted">Select a case to inspect extraction and thread events.</p>
      </div>
    );
  }

  const ext = detail.latest_extraction;
  return (
    <div className="panel">
      <h2>{detail.title}</h2>
      <p>
        <a href={detail.url} target="_blank" rel="noreferrer">
          Open source thread
        </a>
      </p>
      <p className="muted">
        {detail.source_ref} · platform status (audit only): {detail.platform_status || "none"}
      </p>
      {detail.partial_visibility && (
        <p className="badge">
          Partial visibility: fetched {detail.fetched_comment_count} of {detail.total_comment_count} comments
        </p>
      )}
      {ext ? (
        <>
          <h3>Extraction</h3>
          <p>
            <span className="chip">{ext.primary_label}</span>
            <span className="chip">{ext.confidence}</span>
          </p>
          <p>{ext.rationale}</p>
          <p className="muted">{ext.confidence_reason}</p>
          {ext.had_disputed_phase && (
            <p>
              Prior label: {ext.prior_label || "unknown"} · had disputed phase: yes
            </p>
          )}
          <p>{ext.surfaceable_summary}</p>
          <SignalScores signals={ext} />
        </>
      ) : (
        <p className="muted">No extraction yet.</p>
      )}
      <h3>Events</h3>
      {detail.events.map((event) => (
        <div className="event" key={event.id}>
          <div className="event-meta">
            [{event.ordinal}] {event.author} ({event.author_association || "NONE"}) — {event.posted_at}
          </div>
          <pre style={{ whiteSpace: "pre-wrap", font: "inherit" }}>{event.body}</pre>
        </div>
      ))}
    </div>
  );
}

function QueryPanel() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  async function onSubmit(event) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const data = await api("/query", {
        method: "POST",
        body: JSON.stringify({ question }),
      });
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="panel query-box">
      <h2>Query</h2>
      <form onSubmit={onSubmit}>
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about how the team handled something..."
        />
        <button type="submit" disabled={loading || !question.trim()}>
          {loading ? "Searching..." : "Ask Lore"}
        </button>
      </form>
      {error && <p className="error">{error}</p>}
      {result && (
        <>
          <h3>{result.found_precedent ? "Answer" : "No precedent"}</h3>
          <pre style={{ whiteSpace: "pre-wrap", font: "inherit" }}>{result.answer}</pre>
          {result.receipts.map((receipt, index) => (
            <div className="receipt" key={`${receipt.url}-${index}`}>
              <strong>{receipt.case_title}</strong>
              <div>
                <a href={receipt.url} target="_blank" rel="noreferrer">
                  {receipt.url}
                </a>
              </div>
              <div>
                {receipt.label} · {receipt.surface_tier} · {receipt.confidence}
                {receipt.partial_visibility ? " · partial view" : ""}
              </div>
              <SignalScores signals={receipt.signals} />
            </div>
          ))}
        </>
      )}
    </div>
  );
}

export default function App() {
  const [cases, setCases] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/cases")
      .then(setCases)
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    api(`/cases/${selectedId}`)
      .then(setDetail)
      .catch((err) => setError(err.message));
  }, [selectedId]);

  return (
    <>
      {error && <p className="error" style={{ padding: 8 }}>{error}</p>}
      <div className="app">
        <CaseList cases={cases} selectedId={selectedId} onSelect={setSelectedId} />
        <CaseDetail detail={detail} />
        <QueryPanel />
      </div>
    </>
  );
}
