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
    case "message": // Learn: what the student said next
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

// LaTeX spans, masked out so a full stop inside the maths doesn't end a sentence
const MATH_SPAN = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+?\$/g;

/** Split a reply into its first sentence (or first line) and the rest. For a question above
 * the student's grade, the tutor's first reply opens with one friendly line saying the topic
 * is usually covered later (prompt rule 4); that line is shown highlighted. */
export function splitFirstSentence(message: string): [string, string] {
  const masked = message.replace(MATH_SPAN, (m) => "x".repeat(m.length));
  const end = masked.search(/[.!?](?=\s)|\n/);
  if (end < 0) return [message.trim(), ""];
  return [message.slice(0, end + 1).trim(), message.slice(end + 1).trim()];
}

/** The "usually covered later" line, as its own card between the question and the reply. */
export function LevelNote({ text }: { text: string }) {
  return (
    <li className="level-note" role="note">
      <span className="level-note-tag">Challenge question</span>
      <MathText text={text} />
    </li>
  );
}

/** A tutor reply. `message` overrides the reply's text (the reply minus its level note). */
export function TutorBubble({ turn, message }: { turn: TurnView; message?: string }) {
  const { reply } = turn;
  const text = message ?? reply.message;
  return (
    <li className="bubble tutor">
      {(reply.answer_verdict === "correct" || reply.answer_verdict === "correct_step") && (
        <span className="verdict correct">Correct!</span>
      )}
      {reply.answer_verdict === "incorrect" && <span className="verdict wrong">Not quite</span>}
      {text && <MathText text={text} />}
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
  // only the first above-level reply carries the "usually covered later" line
  const levelNoteAt = turns.find((t) => t.reply.flags.above_level)?.position;
  return (
    <ul className="chat-list" aria-live="polite">
      {turns.map((turn, i) => {
        const said = studentBubble(turn, turns[i - 1]);
        const [note, rest] =
          turn.position === levelNoteAt ? splitFirstSentence(turn.reply.message) : ["", undefined];
        return [
          said && (
            <li key={`s${turn.position}`} className="bubble student">
              <MathText text={said} />
            </li>
          ),
          note && <LevelNote key={`n${turn.position}`} text={note} />,
          <TutorBubble key={`t${turn.position}`} turn={turn} message={rest} />,
        ];
      })}
      {extra}
    </ul>
  );
}
