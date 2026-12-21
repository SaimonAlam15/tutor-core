import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../../api";
import { MathText } from "../../MathText";
import { MathQuestionInput } from "../../components/MathQuestionInput";
import { formatTime } from "../../format";
import type { SessionDetail, SessionStatus, SessionSummary } from "../../types";

export const STATUS_LABEL: Record<SessionStatus, string> = {
  open: "In progress",
  solved: "Solved",
  solution_shown: "Solution shown",
};

export function HomePage() {
  const navigate = useNavigate();
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    api<SessionSummary[]>("/sessions")
      .then(setSessions)
      .catch((err) => setLoadError(err instanceof ApiError ? err.detail : "Could not load."));
  }, []);

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session = await api<SessionDetail>("/sessions", {
        method: "POST",
        body: JSON.stringify({ question: question.trim(), subject: "maths" }),
      });
      navigate(`/s/${session.id}`, { state: { session } });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <>
      <form className="panel ask" onSubmit={start}>
        <h1>What maths question are you stuck on?</h1>
        <label className="sr-only" htmlFor="question">
          Your question
        </label>
        <MathQuestionInput
          id="question"
          value={question}
          onChange={setQuestion}
          rows={4}
          maxLength={4000}
          placeholder="Type the question the way it's written, e.g. Solve 3x + 5 = 20"
          required
        />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? "The tutor is reading your question…" : "Ask the tutor"}
        </button>
      </form>

      <h2>Your questions</h2>
      {loadError && <p className="error">{loadError}</p>}
      {sessions === null && !loadError && <p className="muted">Loading…</p>}
      {sessions?.length === 0 && (
        <p className="muted">Nothing yet. Ask your first question above.</p>
      )}
      {sessions && sessions.length > 0 && (
        <ul className="flag-list">
          {sessions.map((s) => (
            <li key={s.id}>
              <Link to={`/s/${s.id}`} className="flag-card">
                <MathText text={s.question} className="quote clamp math-text" />
                <div className="row small muted">
                  <span className={`pill ${s.status}`}>{STATUS_LABEL[s.status]}</span>
                  <span>{formatTime(s.created_at)}</span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
