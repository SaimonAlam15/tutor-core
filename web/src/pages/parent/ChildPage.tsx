import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { MathText } from "../../MathText";
import { formatTime } from "../../format";
import type { ChildReport } from "../../types";
import { SessionPill } from "../student/HomePage";

const PERIODS = [7, 30, 90];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div className="stat">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

/** Sessions per day as thin bars, one series. Hover or focus a bar for its day and count;
 * the same numbers are in a visually hidden table for screen readers. */
function DayBars({ days }: { days: ChildReport["by_day"] }) {
  const max = Math.max(1, ...days.map((d) => d.sessions));
  const label = (d: { day: string; sessions: number }) =>
    `${new Date(`${d.day}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}: ` +
    `${d.sessions} ${d.sessions === 1 ? "question" : "questions"}`;
  return (
    <figure className="day-bars-figure">
      <div className="day-bars" aria-hidden="true">
        {days.map((d) => (
          <div key={d.day} className="day-bar-slot" title={label(d)}>
            <div className="day-bar" style={{ height: `${(d.sessions / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <figcaption className="row small muted">
        <span>{days.length ? new Date(`${days[0].day}T00:00`).toLocaleDateString() : ""}</span>
        <span>most in a day: {max}</span>
        <span>today</span>
      </figcaption>
      <table className="sr-only">
        <caption>Questions per day</caption>
        <tbody>
          {days.map((d) => (
            <tr key={d.day}>
              <td>{label(d)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export function ChildPage() {
  const { childId } = useParams();
  const [days, setDays] = useState<number | null>(null); // null = the parent's report frequency
  const [report, setReport] = useState<ChildReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const query = days ? `?days=${days}` : "";
    api<ChildReport>(`/parents/me/children/${childId}/report${query}`)
      .then(setReport)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
  }, [childId, days]);

  if (error) return <p className="error">{error}</p>;
  if (!report) return <p className="muted">Loading…</p>;

  return (
    <>
      <Link to="/" className="back">
        ← Your children
      </Link>
      <h1>{report.display_name}</h1>
      <div className="segmented" role="group" aria-label="Period">
        {PERIODS.map((p) => (
          <button
            key={p}
            className={report.days === p ? "active" : ""}
            aria-pressed={report.days === p}
            onClick={() => setDays(p)}
          >
            Last {p} days
          </button>
        ))}
      </div>

      <section className="panel top-gap">
        <div className="stats">
          <Stat value={report.sessions} label="questions" />
          <Stat value={report.solved} label="solved" />
          <Stat value={report.solved_first_try} label="first try, no hints" />
          <Stat value={report.solution_shown} label="needed the solution" />
        </div>
        {report.sessions > 0 && <DayBars days={report.by_day} />}
        <p className="small muted">
          {plural(report.hints_used, "hint")} and {plural(report.attempts, "answer")} checked
          since{" "}
          {formatTime(report.since)}.
        </p>
      </section>

      {report.topics.length > 0 && (
        <section className="panel">
          <h2>Topics practised</h2>
          <ul className="plain topics">
            {report.topics.map((t) => (
              <li key={t.topic} className="row">
                <span>{t.topic}</span>
                <span className="muted small">
                  {t.solved} of {t.sessions} solved
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {report.learn_sessions > 0 && (
        <section className="panel">
          <h2>Topics explored</h2>
          <p className="small muted">
            {report.display_name} opened {plural(report.learn_sessions, "Learn chat")} to understand
            a topic, not just solve a problem.
          </p>
          {report.explored_topics.length > 0 && (
            <ul className="chips plain">
              {report.explored_topics.map((t) => (
                <li key={t} className="pill learn">
                  {t}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <h2>Recent questions</h2>
      {report.recent.length === 0 ? (
        <p className="muted">No questions in this period.</p>
      ) : (
        <ul className="flag-list">
          {report.recent.map((s) => (
            <li key={s.id}>
              <Link to={`/child/${childId}/s/${s.id}`} className="flag-card">
                <MathText text={s.question} className="quote clamp math-text" />
                <div className="row small muted">
                  <SessionPill session={s} />
                  <span>{formatTime(s.created_at)}</span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="small muted top-gap">
        Some messages may be left out of what you see here. Our team reviews anything the tutor
        flags as a worry and will contact you if needed.
      </p>
      <p>
        <Link to={`/child/${childId}/account`}>Account and privacy</Link>
      </p>
    </>
  );
}
