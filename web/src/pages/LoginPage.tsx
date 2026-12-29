import { type FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError, login } from "../api";
import { pendingInvite } from "../invite";

export function LoginPage() {
  const navigate = useNavigate();
  const changed = (useLocation().state as { passwordChanged?: boolean } | null)?.passwordChanged;
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(name.trim(), password);
      // start on the home screen (questions for a student), not on whatever page the
      // previous user signed out from; an invite link opened before signing in comes first
      const invite = pendingInvite();
      navigate(invite ? `/invite/${invite}` : "/", { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Could not reach the server.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Sign in</h1>
      {changed && <p role="status">Your password is changed. Sign in with the new one.</p>}
      <form onSubmit={submit}>
        <label>
          Email or username
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoComplete="username"
            required
          />
        </label>
        <label>
          Password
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
        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      <p className="center-text">
        <Link to="/forgot-password">Forgot password?</Link>
      </p>
      <p className="muted center-text">
        Student? <Link to="/signup">Create a student account</Link>
        <br />
        Parent? <Link to="/signup/parent">Create a parent account</Link>
        <br />
        <Link to="/privacy">Privacy notice</Link>
      </p>
    </main>
  );
}
