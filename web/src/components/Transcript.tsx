import type { ReactNode } from "react";
import { MathText } from "../MathText";
import type { TurnView } from "../types";

/** What the student did to get this turn, shown as their chat bubble. null = no bubble: the
 * opening turn (the question is shown above) and the follow-up the server adds itself after a
 * wrong answer. That follow-up is saved in the same transaction as the answer, so it has the
 * same created_at (Postgres now() is the transaction's start time). */
export function studentBubble(turn: TurnView, prev: TurnView | undefined): string | null {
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

export function HelpCard() {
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

export function TutorBubble({ turn }: { turn: TurnView }) {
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

/** The student and tutor bubbles of a session, as the student sees it and (read-only) as a
 * linked parent sees it. */
export function Transcript({ turns, extra }: { turns: TurnView[]; extra?: ReactNode }) {
  return (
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
      {extra}
    </ul>
  );
}
