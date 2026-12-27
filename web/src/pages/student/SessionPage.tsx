import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError, api, apiStream } from "../../api";
import { Transcript } from "../../components/Transcript";
import { MathText } from "../../MathText";
import { MathQuestionInput } from "../../components/MathQuestionInput";
import type {
  ActionResponse,
  ActionType,
  SessionDetail,
  SessionSummary,
  TurnView,
} from "../../types";

const EXPLAIN_STYLES = ["more simply", "step by step", "with a real-life example", "in Bangla"];

function pendingBubble(type: ActionType, text: string): string {
  if (type === "answer" || type === "message") return text;
  if (type === "explain") return `Can you explain it ${text}?`;
  return type === "hint" ? "Can I have a hint?" : "Show me the solution, please.";
}

/** Solve or Learn, with the current one highlighted. Tapping the other one starts a new
 * session in that mode: Learn -> Solve makes a practice problem on the topic, Solve -> Learn
 * opens a chat that explains the question's topic. */
function ModeSwitch({
  session,
  busy,
  onSwitch,
}: {
  session: SessionSummary;
  busy: boolean;
  onSwitch: () => void;
}) {
  const learn = session.mode === "learn";
  return (
    <div className="mode-switch">
      <div className="segmented" role="group" aria-label="Mode">
        <button
          className={learn ? "" : "active"}
          aria-pressed={!learn}
          disabled={busy || !learn}
          onClick={onSwitch}
          title={learn ? "Try a practice problem on this topic" : undefined}
        >
          Solve a problem
        </button>
        <button
          className={learn ? "active" : ""}
          aria-pressed={learn}
          disabled={busy || learn}
          onClick={onSwitch}
          title={learn ? undefined : "Learn the topic behind this question"}
        >
          Learn a topic
        </button>
      </div>
      <p className="small muted">
        {learn
          ? "Learn: ask anything about the topic. Tap Solve a problem for one to try."
          : "Solve: work it out with hints. Tap Learn a topic to understand it first."}
      </p>
    </div>
  );
}

export function SessionPage() {
  const { sessionId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  // a new session is passed along, so its first reply shows without another request
  const passed = (location.state as { session?: SessionDetail } | null)?.session;
  // a detail, so it knows the other mode's chat (an action's summary keeps that, see act)
  const [session, setSession] = useState<SessionDetail | null>(passed ?? null);
  const [turns, setTurns] = useState<TurnView[]>(passed?.turns ?? []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [explainOpen, setExplainOpen] = useState(false);
  const [style, setStyle] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // the same page shows the next session after a mode switch, so start it afresh
    setError(null);
    setAnswer("");
    setExplainOpen(false);
    if (passed && passed.id === sessionId) {
      setSession(passed);
      setTurns(passed.turns);
      return;
    }
    setSession(null);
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

  // a Learn reply as the tutor writes it, shown in place of "The tutor is thinking…"
  const [live, setLive] = useState("");
  const addLive = (text: string) => setLive((t) => t + text);

  async function act(type: ActionType, text?: string) {
    setPending(pendingBubble(type, text ?? ""));
    setError(null);
    setExplainOpen(false);
    try {
      const res = await apiStream<ActionResponse>(
        `/sessions/${sessionId}/actions`,
        { method: "POST", body: JSON.stringify(text === undefined ? { type } : { type, text }) },
        addLive,
      );
      setSession((s) => (s ? { ...s, ...res.session } : s));
      setTurns((t) => [...t, ...res.turns]);
      if (type === "answer" || type === "message") setAnswer("");
      if (type === "explain") setStyle("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server. Try again.");
    } finally {
      setPending(null);
      setLive("");
    }
  }

  /** Start another session from this one and go to it. */
  async function startNew(path: string, body: object | null, waiting: string) {
    setPending(waiting);
    setError(null);
    setExplainOpen(false);
    try {
      const next = await apiStream<SessionDetail>(
        path,
        { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) },
        addLive,
      );
      navigate(`/s/${next.id}`, { state: { session: next } });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server. Try again.");
    } finally {
      setPending(null);
      setLive("");
    }
  }

  function switchMode() {
    // back to this question's chat in the other mode, as it was: no new tutor reply needed
    if (session?.other_mode_session_id) {
      navigate(`/s/${session.other_mode_session_id}`);
      return;
    }
    if (session?.mode === "learn")
      startNew(`/sessions/${sessionId}/practice`, null, "Give me a problem to try.");
    else
      startNew(
        `/sessions/${sessionId}/learn`,
        null,
        // a topic sent to Solve moves over as it is; a problem's topic gets explained
        session?.learn_instead ? session.question : "Can you teach me the topic behind this?",
      );
  }

  /** Always a fresh practice problem, even when the Learn chat already has a Solve side. */
  function newPractice() {
    startNew(`/sessions/${sessionId}/practice`, null, "Give me a problem to try.");
  }

  function solveProblem(problem: string) {
    startNew(
      "/sessions",
      { question: problem, mode: "solve", from_session_id: sessionId },
      problem,
    );
  }

  function submitAnswer(e: FormEvent) {
    e.preventDefault();
    if (answer.trim()) act(session?.mode === "learn" ? "message" : "answer", answer.trim());
  }

  function submitStyle(e: FormEvent) {
    e.preventDefault();
    if (style.trim()) act("explain", style.trim());
  }

  if (loadError) return <p className="error">{loadError}</p>;
  if (!session) return <p className="muted">Loading…</p>;

  const learn = session.mode === "learn";
  // sent to Solve, but it's a topic: the tutor pointed to Learn and the ladder is closed
  const redirected = !learn && !!session.learn_instead;
  const open = session.status === "open" && !redirected;
  const busy = pending !== null;
  // a problem typed into a Learn chat isn't solved there: offer to work through it in Solve
  const last = turns[turns.length - 1]?.reply;
  const handOff = learn && last?.flags.homework_problem && last.problem ? last.problem : null;

  return (
    <div className="chat">
      <div className="row">
        <Link to="/" className="back">
          ← Your questions
        </Link>
        {session.from_session_id && (
          <Link to={`/s/${session.from_session_id}`} className="back">
            ← Back to the earlier chat
          </Link>
        )}
      </div>
      <ModeSwitch session={session} busy={busy} onSwitch={switchMode} />
      <section className="panel question">
        <span className="who">
          {learn ? "You asked" : "Your question"}
          {session.from_photo && " (from your photo)"}
        </span>
        <MathText text={session.question} />
      </section>

      <Transcript
        turns={turns}
        extra={
          pending && (
            <>
              <li className="bubble student">
                <MathText text={pending} />
              </li>
              {live ? (
                <li className="bubble tutor" aria-live="polite">
                  <MathText text={live} />
                </li>
              ) : (
                <li className="bubble tutor thinking">The tutor is thinking…</li>
              )}
            </>
          )
        }
      />

      {redirected && !busy && (
        <div className="handoff">
          <button onClick={switchMode}>Learn about this instead</button>
        </div>
      )}

      {handOff && !busy && (
        <div className="handoff">
          <button onClick={() => solveProblem(handOff)}>Solve it step by step</button>
        </div>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="action-bar">
        {learn ? (
          <form className="answer-row" onSubmit={submitAnswer}>
            <label className="sr-only" htmlFor="answer">
              Your message
            </label>
            <MathQuestionInput
              singleLine
              id="answer"
              value={answer}
              onChange={setAnswer}
              placeholder="Ask a follow-up question"
              maxLength={2000}
              autoComplete="off"
            />
            <button type="submit" disabled={busy || !answer.trim()}>
              Send
            </button>
          </form>
        ) : open ? (
          <>
            <form className="answer-row" onSubmit={submitAnswer}>
              <label className="sr-only" htmlFor="answer">
                Your answer
              </label>
              <MathQuestionInput
                singleLine
                id="answer"
                value={answer}
                onChange={setAnswer}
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
        ) : redirected ? (
          <p className="small muted">
            Solve mode is for working through a specific problem. Next time, pick{" "}
            <strong>Learn a topic</strong> for questions like this.
          </p>
        ) : (
          <p className={`done ${session.status}`}>
            {session.status === "solved"
              ? "You solved it! 🎉"
              : "Here's the full solution. Try a similar question to practise."}
          </p>
        )}

        <div className="action-buttons">
          {!learn && open && (
            <button className="secondary" disabled={busy} onClick={() => act("hint")}>
              Hint
            </button>
          )}
          {!redirected && (
            <button
              className="secondary"
              disabled={busy}
              aria-expanded={explainOpen}
              onClick={() => setExplainOpen((v) => !v)}
            >
              Explain differently
            </button>
          )}
          {learn && (
            <button className="secondary" disabled={busy} onClick={newPractice}>
              Give me a problem to try
            </button>
          )}
          {!learn && open && session.can_request_solution && (
            <button className="secondary" disabled={busy} onClick={() => act("solution")}>
              Show solution
            </button>
          )}
          {!learn && !open && (
            <Link to="/" className="button">
              Ask another question
            </Link>
          )}
        </div>

        {explainOpen && !redirected && (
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
