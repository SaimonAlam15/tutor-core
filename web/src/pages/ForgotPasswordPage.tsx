import { type FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";

/** "Forgot password?": asks the server to email a link. The answer never says whether the account
 * exists, so this page mustn't either. */
export function ForgotPasswordPage() {
  const [name, setName] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [contact, setContact] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api<{ privacy_contact: string | null }>("/auth/signup-options")
      .then((o) => live && setContact(o.privacy_contact))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ login: name.trim() }),
      });
      setSent(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Forgot your password?</h1>
      {sent ? (
        <div role="status">
          <p>
            If that account has an email address, we've sent it a link to choose a new password. The
            link works once, and only for a short time.
          </p>
          <p className="muted">Nothing after a few minutes? Check your spam folder.</p>
        </div>
      ) : (
        <form onSubmit={submit}>
          <label>
            Your email
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="username"
              inputMode="email"
              autoCapitalize="none"
              required
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy}>
            {busy ? "Sending…" : "Email me a link"}
          </button>
        </form>
      )}
      <p className="small muted">
        <strong>Do you sign in with a username, not an email?</strong> A parent linked to your
        account can set a new password: they open your name, then "Account and privacy". No linked
        parent? Contact {contact ?? "the person who invited you"}.
      </p>
      <p className="center-text">
        <Link to="/">Back to sign in</Link>
      </p>
    </main>
  );
}
