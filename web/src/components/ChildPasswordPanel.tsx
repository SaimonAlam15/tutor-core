import { type FormEvent, useState } from "react";
import { ApiError, api } from "../api";
import type { ChildProfile } from "../types";

/** A parent sets a new password for a child who signs in with a username. A child with an email
 * uses "Forgot password?" instead. */
export function ChildPasswordPanel({ child }: { child: ChildProfile }) {
  const name = child.display_name;
  const [open, setOpen] = useState(false);
  const [next, setNext] = useState("");
  const [own, setOwn] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api<ChildProfile>(`/parents/me/children/${child.id}/password`, {
        method: "POST",
        body: JSON.stringify({ password: own, new_password: next }),
      });
      setDone(true);
      setOpen(false);
      setNext("");
      setOwn("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel top-gap">
      <h2>{name}'s password</h2>
      {child.has_email ? (
        <p className="small muted">
          If {name} forgets it, they can tap "Forgot password?" on the sign-in page to get a link by
          email.
        </p>
      ) : (
        <>
          <p className="small muted">
            {name} signs in with the username <strong>{child.username}</strong>. If they forgot their
            password, choose a new one here and tell them. It signs them out on every device.
          </p>
          {done && <p role="status">Password changed. {name} can sign in with the new one.</p>}
          {open ? (
            <form className="top-gap" onSubmit={submit}>
              <label>
                {name}'s new password (at least 8 characters)
                {/* visible, so the parent can pass it on */}
                <input
                  value={next}
                  onChange={(e) => setNext(e.target.value)}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  minLength={8}
                  maxLength={200}
                  required
                />
              </label>
              <label>
                Your own password, to confirm
                <input
                  type="password"
                  value={own}
                  onChange={(e) => setOwn(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </label>
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
              <div className="action-buttons">
                <button type="submit" disabled={busy}>
                  {busy ? "Saving…" : "Save password"}
                </button>
                <button type="button" className="secondary" onClick={() => setOpen(false)}>
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setOpen(true);
                setDone(false);
              }}
            >
              Set a new password
            </button>
          )}
        </>
      )}
    </section>
  );
}
