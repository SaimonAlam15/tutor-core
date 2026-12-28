import { type FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { formatDate, formatTime, outcomeLabel } from "../../format";
import { type FlagDetail, OUTCOMES, type ReviewOutcome } from "../../types";

export function FlagDetailPage() {
  const { flagId } = useParams();
  const [flag, setFlag] = useState<FlagDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<FlagDetail>(`/admin/safety-flags/${flagId}`)
      .then(setFlag)
      .catch((e) => setError(e instanceof ApiError && e.status === 404 ? "This flag doesn't exist." : "Could not load the flag."));
  }, [flagId]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!flag) return <p className="muted">Loading…</p>;

  return (
    <section>
      <Link to="/admin/safety" className="back">
        ← Back to the queue
      </Link>
      <h1>Flag #{flag.id}</h1>
      {flag.erased_on && (
        <p className="notice">
          <strong>This account is being deleted.</strong> This flag and the whole session are erased
          for good after {formatDate(flag.erased_on)}, reviewed or not. If something here is a real
          concern, act on it before then.
        </p>
      )}

      <div className="panels">
        <div className="panel">
          <h2>Student</h2>
          {flag.student ? (
            <p>
              <strong>{flag.student.display_name}</strong>, grade {flag.student.grade}
              <br />
              <span className="muted">Sign-in: {flag.student.login}</span>
            </p>
          ) : (
            <p className="muted">Session from before sign-in existed.</p>
          )}
          <p className="muted small">Flagged {formatTime(flag.created_at)}</p>
        </div>
        <div className="panel">
          <h2>Parents to contact</h2>
          {flag.parents.length === 0 ? (
            <p className="muted">No linked parents.</p>
          ) : (
            <ul className="plain">
              {flag.parents.map((p, i) => (
                <li key={i}>
                  {p.display_name}
                  {p.email && (
                    <>
                      {" · "}
                      <a href={`mailto:${p.email}`}>{p.email}</a>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
          {flag.permission_from && (
            <p>
              {flag.permission_from.name} · {flag.permission_from.contact}
              <br />
              <span className="small muted">
                Gave permission without an account. They can't see {flag.student?.display_name}'s
                work, so share only what they need to know.
              </span>
            </p>
          )}
        </div>
      </div>

      <h2>Whole session</h2>
      <p className="muted small">
        Question{flag.from_photo && " (read from a photo, which isn't kept)"}: {flag.question}
      </p>
      <ol className="transcript">
        {flag.turns.map((t) => {
          const flagged = t.position === flag.flagged_position;
          return (
            <li key={t.position} className={flagged ? "flagged" : ""} aria-current={flagged ? "true" : undefined}>
              {flagged && <span className="pill escalate">Flagged turn</span>}
              {t.student_input && (
                <p className="student">
                  <span className="who">Student ({t.action})</span>{t.student_input}
                </p>
              )}
              <p className="tutor">
                <span className="who">Tutor ({t.step})</span>{t.reply.message}
              </p>
            </li>
          );
        })}
      </ol>

      {flag.reviewed_at ? <ReviewedBox flag={flag} /> : <ReviewForm flag={flag} onDone={setFlag} />}
    </section>
  );
}

function ReviewedBox({ flag }: { flag: FlagDetail }) {
  return (
    <div className="panel reviewed">
      <h2>Review</h2>
      <p>
        <span className={`pill ${flag.outcome}`}>{outcomeLabel(flag.outcome)}</span> by {flag.reviewed_by ?? "unknown"},{" "}
        {formatTime(flag.reviewed_at!)}
      </p>
      {flag.review_note && <p className="note">{flag.review_note}</p>}
    </div>
  );
}

function ReviewForm({ flag, onDone }: { flag: FlagDetail; onDone: (f: FlagDetail) => void }) {
  const [outcome, setOutcome] = useState<ReviewOutcome | null>(null);
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!outcome) return;
    if (!confirming) {
      setConfirming(true); // a review can't be changed later, so ask once more
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await api<FlagDetail>(`/admin/safety-flags/${flag.id}/review`, {
        method: "POST",
        body: JSON.stringify({ outcome, note: note.trim() || null }),
      });
      onDone(updated);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError("Someone else reviewed this flag already. Reload to see their review.");
      } else {
        setError(err instanceof ApiError ? err.detail : "Could not save the review.");
      }
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2>Review</h2>
      <fieldset>
        <legend>Outcome</legend>
        {OUTCOMES.map((o) => (
          <label key={o.value} className="choice">
            <input
              type="radio"
              name="outcome"
              value={o.value}
              checked={outcome === o.value}
              onChange={() => {
                setOutcome(o.value);
                setConfirming(false);
              }}
            />
            <span>
              <strong>{o.label}</strong> <span className="muted small">{o.help}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <label>
        Note (optional)
        <textarea value={note} maxLength={4000} rows={4} onChange={(e) => setNote(e.target.value)} />
      </label>
      {outcome === "contact_parent" && flag.parents.length === 0 && !flag.permission_from && (
        <p className="notice">We have no parent's contact for this student.</p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {confirming && <p className="notice">A review can't be changed later. Press again to save it.</p>}
      <button type="submit" disabled={!outcome || busy}>
        {busy ? "Saving…" : confirming ? `Confirm: ${outcomeLabel(outcome)}` : "Save review"}
      </button>
    </form>
  );
}
