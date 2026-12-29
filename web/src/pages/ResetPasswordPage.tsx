import { type FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError, api, logout } from "../api";

/** /reset-password#<token>, opened from the email. Works whoever is signed in on this device. */
export function ResetPasswordPage() {
  const navigate = useNavigate();
  const token = useLocation().hash.slice(1);
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(!token);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== again) {
      setError("The two passwords don't match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, password }),
      });
      await logout().catch(() => {}); // whoever was signed in here, start from the sign-in page
      navigate("/", { replace: true, state: { passwordChanged: true } });
    } catch (err) {
      if (err instanceof ApiError && err.status === 410) setExpired(true);
      else setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Choose a new password</h1>
      {expired ? (
        <>
          <p role="alert">This link has expired or was already used.</p>
          <p>
            <Link to="/forgot-password">Get a new link</Link>
          </p>
        </>
      ) : (
        <form onSubmit={submit}>
          <label>
            New password (at least 8 characters)
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
              minLength={8}
              maxLength={200}
              required
            />
          </label>
          <label>
            The same password again
            <input
              type="password"
              value={again}
              onChange={(e) => setAgain(e.target.value)}
              autoComplete="new-password"
              required
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy}>
            {busy ? "Saving…" : "Save new password"}
          </button>
          <p className="small muted">This signs the account out on every device.</p>
        </form>
      )}
    </main>
  );
}
