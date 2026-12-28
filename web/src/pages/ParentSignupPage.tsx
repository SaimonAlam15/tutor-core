import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, register } from "../api";
import { PilotCodeField, useSignupCode } from "../components/PilotCodeField";

/** Parent self-registration (POST /parents/register signs the parent in). Parents always use
 * an email: reports go there. Report frequency is left to the server default (weekly); parents
 * change it on their profile. */
export function ParentSignupPage() {
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const pilot = useSignupCode();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(
        "/parents/register",
        pilot.withCode({ display_name: displayName.trim(), email: email.trim(), password }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Create a parent account</h1>
      <form onSubmit={submit}>
        <label>
          Your name
          <input
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            maxLength={80}
            autoComplete="name"
            required
          />
        </label>
        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            required
          />
        </label>
        <label>
          Password <span className="muted small">(at least 8 characters)</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={8}
            autoComplete="new-password"
            required
          />
        </label>
        {pilot.required && <PilotCodeField code={pilot.code} setCode={pilot.setCode} />}
        <p className="small muted">
          Our{" "}
          <Link to="/privacy" target="_blank">
            privacy notice
          </Link>{" "}
          says what we collect and who sees it.
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="wide" disabled={busy}>
          {busy ? "Creating your account…" : "Create account"}
        </button>
      </form>
      <p className="muted center-text">
        Already have an account? <Link to="/">Sign in</Link>
      </p>
    </main>
  );
}
