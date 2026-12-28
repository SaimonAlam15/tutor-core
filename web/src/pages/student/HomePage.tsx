import { type FormEvent, type KeyboardEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api, apiStream } from "../../api";
import { InviteLinkPanel } from "../../components/InviteLinkPanel";
import { MathQuestionInput } from "../../components/MathQuestionInput";
import { PhotoPicker } from "../../components/PhotoPicker";
import { formatTime } from "../../format";
import { MathText } from "../../MathText";
import type {
  SessionDetail,
  SessionMode,
  SessionStatus,
  SessionSummary,
  StudentProfile,
} from "../../types";

const MODE_KEY = "tutor.mode";

/** The mode the student picked last time on this device; Solve for a new student. */
function savedMode(): SessionMode {
  try {
    return localStorage.getItem(MODE_KEY) === "learn" ? "learn" : "solve";
  } catch {
    return "solve";
  }
}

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
  const [mode, setMode] = useState<SessionMode>(savedMode);
  // set while the box holds text read from a photo (the student may still edit it)
  const [photoReadId, setPhotoReadId] = useState<number | null>(null);
  const [hasDiagram, setHasDiagram] = useState(false);
  // the photo was of a page explaining a topic, so the box asks to learn it
  const [photoTopic, setPhotoTopic] = useState(false);
  const [busy, setBusy] = useState(false);
  // a Learn reply as the tutor writes it, shown under the box until the chat opens
  const [live, setLive] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // no parent has agreed yet, so the server would refuse any question
  const [needsParent, setNeedsParent] = useState(false);

  useEffect(() => {
    api<StudentProfile>("/students/me")
      .then((p) => setNeedsParent(p.has_consent === false))
      .catch(() => {}); // the server still checks
  }, []);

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
      setLive("");
      const session = await apiStream<SessionDetail>(
        "/sessions",
        {
          method: "POST",
          body: JSON.stringify({
            question: question.trim(),
            subject: "maths",
            mode,
            ...(photoReadId !== null ? { photo_read_id: photoReadId } : {}),
          }),
        },
        (text) => setLive((t) => t + text),
      );
      try {
        localStorage.setItem(MODE_KEY, mode);
      } catch {
        // private mode etc.: the choice just isn't remembered
      }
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
      {needsParent ? (
        <InviteLinkPanel
          title="Ask a parent to approve your account"
          description="You can ask the tutor questions once a parent or guardian agrees. If your parent's account is already linked with yours, ask them to open Tutor and approve. If not, send them this link."
        />
      ) : (
        <form className="panel ask" onSubmit={start}>
          <h1>What do you want to work on?</h1>
          <div className="segmented mode-pick" role="group" aria-label="Mode">
            <button
              type="button"
              className={mode === "solve" ? "active" : ""}
              aria-pressed={mode === "solve"}
              onClick={() => setMode("solve")}
            >
              Solve a problem
            </button>
            <button
              type="button"
              className={mode === "learn" ? "active" : ""}
              aria-pressed={mode === "learn"}
              onClick={() => setMode("learn")}
            >
              Learn a topic
            </button>
          </div>
          <p className="small muted">
            {mode === "solve"
              ? "Work through a specific question with hints, one step at a time."
              : "Ask about any idea and the tutor explains it, with examples."}
          </p>
          <label className="sr-only" htmlFor="question">
            Your question
          </label>
          <MathQuestionInput
            id="question"
            value={question}
            onChange={setQuestion}
            onKeyDown={onKeyDown}
            rows={4}
            maxLength={4000}
            placeholder={
              mode === "solve" ? "e.g. Solve 3x + 5 = 20" : "e.g. What are fractions used for?"
            }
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
                  <strong>This page explains a topic rather than asking a question.</strong>{" "}
                  {mode === "solve" ? (
                    <>
                      Solve is for specific problems, so Learn fits this better.{" "}
                      <button type="button" className="link" onClick={() => setMode("learn")}>
                        Switch to Learn a topic
                      </button>
                    </>
                  ) : (
                    "The tutor will teach it. Change the line above to ask about something " +
                    "specific if you like."
                  )}
                </p>
              ) : (
                <p className="notice" role="status">
                  <strong>Here's what I read from your photo.</strong> Check it against the photo and
                  fix anything I got wrong in the box above (the preview under it shows the maths),
                  then ask the tutor.
                  {hasDiagram &&
                    " I've described the diagram in words, so check the numbers on it too."}
                </p>
              )}
            </div>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {busy && live && (
            <div className="bubble tutor live-reply" aria-live="polite">
              <MathText text={live} />
            </div>
          )}
          <button type="submit" disabled={busy || !question.trim()}>
            {busy ? "The tutor is reading your message…" : "Ask the tutor"}
          </button>
        </form>
      )}

      <h2>Your questions</h2>
      {loadError && <p className="error">{loadError}</p>}
      {sessions === null && !loadError && <p className="muted">Loading…</p>}
      {sessions?.length === 0 && (
        <p className="muted">
          {needsParent ? "Nothing yet." : "Nothing yet. Ask your first question above."}
        </p>
      )}
      {sessions && sessions.length > 0 && (
        <ul className="flag-list">
          {sessions.map((s) => (
            <li key={s.id}>
              <Link to={`/s/${s.id}`} className="flag-card">
                <MathText text={s.question} className="quote clamp math-text" />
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
