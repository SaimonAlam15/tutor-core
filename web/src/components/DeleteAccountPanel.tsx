import { type FormEvent, type ReactNode, useState } from "react";
import { ApiError, api } from "../api";

/** "Delete this account", which opens a form asking for the signed-in person's password.
 * `path` is the POST .../deletion endpoint. */
export function DeleteAccountPanel<T>({
  title,
  path,
  children,
  onDeleted,
}: {
  title: string;
  path: string;
  /** What will happen, in words. */
  children: ReactNode;
  onDeleted: (result: T) => void;
}) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDeleted(await api<T>(path, { method: "POST", body: JSON.stringify({ password }) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <section className="panel top-gap">
      <h2>{title}</h2>
      <div className="small muted">{children}</div>
      {open ? (
        <form className="top-gap" onSubmit={submit}>
          <label>
            Your password, to confirm
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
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
            <button type="submit" className="danger" disabled={busy}>
              {busy ? "Deleting…" : "Delete account"}
            </button>
            <button type="button" className="secondary" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <button type="button" className="secondary danger top-gap" onClick={() => setOpen(true)}>
          {title}
        </button>
      )}
    </section>
  );
}
