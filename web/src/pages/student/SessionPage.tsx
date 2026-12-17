import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { MathText } from "../../MathText";
import type {
  ActionResponse,
  ActionType,
  SessionDetail,
  SessionSummary,
  TurnView,
} from "../../types";

const EXPLAIN_STYLES = ["more simply", "step by step", "with a real-life example", "in Bangla"];

/** What the student did to get this turn, shown as their chat bubble. null = no bubble: the
 * opening turn (the question is shown above) and the follow-up the server adds itself after a
 * wrong answer. That follow-up is saved in the same transaction as the answer, so it has the
 * same created_at (Postgres now() is the transaction's start time). */
function studentBubble(turn: TurnView, prev: TurnView | undefined): string | null {
  switch (turn.action) {
    case "answer":
      return turn.student_input;
    case "explain":
      return `Can you explain it ${turn.student_input ?? "differently"}?`;
    case "hint":
    case "solution":
      if (prev?.action === "answer" && prev.created_at === turn.created_at) return null;
      return turn.action === "hint" ? "Can I have a hint?" : "Show me the solution, please.";
    default:
      return null;
  }
}

function pendingBubble(type: ActionType, text: string): string {
  if (type === "answer") return text;
  if (type === "explain") return `Can you explain it ${text}?`;
  return type === "hint" ? "Can I have a hint?" : "Show me the solution, please.";
}

function HelpCard() {
  return (
    <aside className="help-card" role="note">
      <strong>You don't have to deal with this alone.</strong>
      <p>
        If you are in danger right now, call <a href="tel:999">999</a>. To talk to someone, call
        the Child Helpline on <a href="tel:1098">1098</a> (free, any time). You can also talk to a
        parent, teacher or another adult you trust.
      </p>
    </aside>
  );
}

function TutorBubble({ turn }: { turn: TurnView }) {
  const { reply } = turn;
  return (
    <li className="bubble tutor">
      {reply.answer_verdict === "correct" && <span className="verdict correct">Correct!</span>}
      {reply.answer_verdict === "incorrect" && <span className="verdict wrong">Not quite</span>}
      <MathText text={reply.message} />
      {reply.verification?.status === "unverified" && (
        <p className="small muted">Double-check this one with your teacher.</p>
      )}
      {reply.flags.safety_level === "urgent" && <HelpCard />}
    </li>
  );
}

export function SessionPage() {
  const { sessionId } = useParams();
  const location = useLocation();
  // HomePage passes the new session along, so the first reply shows without another request
  const passed = (location.state as { session?: SessionDetail } | null)?.session;
  const [session, setSession] = useState<SessionSummary | null>(passed ?? null);
  const [turns, setTurns] = useState<TurnView[]>(passed?.turns ?? []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [explainOpen, setExplainOpen] = useState(false);
  const [style, setStyle] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (passed?.id === sessionId) return;
    api<SessionDetail>(`/sessions/${sessionId}`)
      .then((s) => {
        setSession(s);
        setTurns(s.turns);
      })
      .catch((err) => setLoadError(err instanceof ApiError ? err.detail : "Could not load."));
  }, [sessionId, passed?.id]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns.length, pending]);

  async function act(type: ActionType, text?: string) {
    setPending(pendingBubble(type, text ?? ""));
    setError(null);
    setExplainOpen(false);
    try {
      const res = await api<ActionResponse>(`/sessions/${sessionId}/actions`, {
        method: "POST",
        body: JSON.stringify(text === undefined ? { type } : { type, text }),
      });
      setSession(res.session);
      setTurns((t) => [...t, ...res.turns]);
      if (type === "answer") setAnswer("");
      if (type === "explain") setStyle("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server. Try again.");
    } finally {
      setPending(null);
    }
  }

  function submitAnswer(e: FormEvent) {
    e.preventDefault();
    if (answer.trim()) act("answer", answer.trim());
  }

  function submitStyle(e: FormEvent) {
    e.preventDefault();
    if (style.trim()) act("explain", style.trim());
  }

  if (loadError) return <p className="error">{loadError}</p>;
  if (!session) return <p className="muted">Loading…</p>;

  const open = session.status === "open";
  const busy = pending !== null;

  return (
    <div className="chat">
      <Link to="/" className="back">
        ← Your questions
      </Link>
      <section className="panel question">
        <span className="who">Your question</span>
        <MathText text={session.question} />
      </section>

      <ul className="chat-list" aria-live="polite">
        {turns.map((turn, i) => {
          const said = studentBubble(turn, turns[i - 1]);
          return [
            said && (
              <li key={`s${turn.position}`} className="bubble student">
                <MathText text={said} />
              </li>
            ),
            <TutorBubble key={`t${turn.position}`} turn={turn} />,
          ];
        })}
        {pending && (
          <>
            <li className="bubble student">
              <MathText text={pending} />
            </li>
            <li className="bubble tutor thinking">The tutor is thinking…</li>
          </>
        )}
      </ul>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="action-bar">
        {open ? (
          <>
            <form className="answer-row" onSubmit={submitAnswer}>
              <label className="sr-only" htmlFor="answer">
                Your answer
              </label>
              <input
                id="answer"
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                placeholder="Type your answer or working"
                maxLength={2000}
                autoComplete="off"
              />
              <button type="submit" disabled={busy || !answer.trim()}>
                Check
              </button>
            </form>
            <p className="small muted tries">
              {session.attempts_left === 1 ? "1 try left" : `${session.attempts_left} tries left`}
            </p>
          </>
        ) : (
          <p className={`done ${session.status}`}>
            {session.status === "solved"
              ? "You solved it! 🎉"
              : "Here's the full solution. Try a similar question to practise."}
          </p>
        )}

        <div className="action-buttons">
          {open && (
            <button className="secondary" disabled={busy} onClick={() => act("hint")}>
              Hint
            </button>
          )}
          <button
            className="secondary"
            disabled={busy}
            aria-expanded={explainOpen}
            onClick={() => setExplainOpen((v) => !v)}
          >
            Explain differently
          </button>
          {open && session.can_request_solution && (
            <button className="secondary" disabled={busy} onClick={() => act("solution")}>
              Show solution
            </button>
          )}
          {!open && (
            <Link to="/" className="button">
              Ask another question
            </Link>
          )}
        </div>

        {explainOpen && (
          <div className="explain-picker">
            <div className="chips">
              {EXPLAIN_STYLES.map((s) => (
                <button key={s} className="chip" disabled={busy} onClick={() => act("explain", s)}>
                  {s}
                </button>
              ))}
            </div>
            <form className="answer-row" onSubmit={submitStyle}>
              <label className="sr-only" htmlFor="style">
                Your own way
              </label>
              <input
                id="style"
                value={style}
                onChange={(e) => setStyle(e.target.value)}
                placeholder="Or say how, e.g. using cricket"
                maxLength={2000}
              />
              <button type="submit" disabled={busy || !style.trim()}>
                Go
              </button>
            </form>
          </div>
        )}
      </div>
      {/* after the sticky action bar, so scrolling here leaves the newest reply visible above it */}
      <div ref={endRef} />
    </div>
  );
}
