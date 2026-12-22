import { type FormEvent, type KeyboardEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../../api";
import { PhotoPicker } from "../../components/PhotoPicker";
import { formatTime } from "../../format";
import { MathText } from "../../MathText";
import type { SessionDetail, SessionStatus, SessionSummary } from "../../types";

export const STATUS_LABEL: Record<SessionStatus, string> = {
  open: "In progress",
  solved: "Solved",
  solution_shown: "Solution shown",
};

/** A session's pill: Learn chats have no progress, so they just say Learn. */
export function SessionPill({ session }: { session: SessionSummary }) {
  if (session.mode === "learn") return <span className="pill learn">Learn</span>;
  return <span className={`pill ${session.status}`}>{STATUS_LABEL[session.status]}</span>;
}

export function HomePage() {
  const navigate = useNavigate();
  const [question, setQuestion] = useState("");
  // set while the box holds text read from a photo (the student may still edit it)
  const [photoReadId, setPhotoReadId] = useState<number | null>(null);
  const [hasDiagram, setHasDiagram] = useState(false);
  // the photo was of a page explaining a topic, so the box asks to learn it
  const [photoTopic, setPhotoTopic] = useState(false);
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
        body: JSON.stringify({
          question: question.trim(),
          subject: "maths",
          ...(photoReadId !== null ? { photo_read_id: photoReadId } : {}),
        }),
      });
      navigate(`/s/${session.id}`, { state: { session } });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  /** Enter asks the question; Shift+Enter starts a new line. Not while an input method
   * (e.g. a Bangla keyboard) is still composing a word. */
  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (!busy && question.trim()) e.currentTarget.form?.requestSubmit();
  }

  return (
    <>
      <form className="panel ask" onSubmit={start}>
        <h1>What do you want to work on?</h1>
        <p className="small muted">
          Ask a question to solve, or a topic you want to understand. The tutor picks{" "}
          <strong>Solve</strong> or <strong>Learn</strong> for you.
        </p>
        <label className="sr-only" htmlFor="question">
          Your question
        </label>
        <textarea
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onKeyDown}
          rows={4}
          maxLength={4000}
          placeholder="e.g. Solve 3x + 5 = 20, or: What are fractions used for?"
          required
          aria-describedby="question-tip"
        />
        <p id="question-tip" className="small muted">
          Press Enter to ask. Shift+Enter starts a new line.
        </p>
        <PhotoPicker
          note={photoReadId === null ? question : ""}
          disabled={busy}
          onRead={(r) => {
            // anything typed before the photo (e.g. "only part b") stays, after the question
            const typed = photoReadId === null ? question.trim() : "";
            setQuestion(typed ? `${r.text}\n\n${typed}` : r.text);
            setPhotoReadId(r.photo_read_id);
            setHasDiagram(r.has_diagram);
            setPhotoTopic(r.kind === "topic");
          }}
          onCleared={() => {
            if (photoReadId !== null) setQuestion("");
            setPhotoReadId(null);
            setHasDiagram(false);
            setPhotoTopic(false);
          }}
        />
        {photoReadId !== null && (
          <div className="photo-read">
            {photoTopic ? (
              <p className="notice" role="status">
                <strong>This page explains a topic, so the tutor will teach it.</strong> Change the
                line above to ask about something specific if you like.
              </p>
            ) : (
              <p className="notice" role="status">
                <strong>Here's what I read from your photo.</strong> Check it against the photo and
                fix anything I got wrong in the box above, then ask the tutor.
                {hasDiagram &&
                  " I've described the diagram in words, so check the numbers on it too."}
              </p>
            )}
            <MathText text={question} />
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? "The tutor is reading your message…" : "Ask the tutor"}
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
                <p className="quote clamp">{s.question}</p>
                <div className="row small muted">
                  <SessionPill session={s} />
                  {s.from_photo && <span>📷 Photo</span>}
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
