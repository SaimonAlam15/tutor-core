import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, register } from "../api";
import { REPORT_FREQUENCIES, type ReportFrequency } from "../types";

/** Parent self-registration (POST /parents/register signs the parent in). Parents always use
 * an email: reports go there. */
export function ParentSignupPage() {
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [frequency, setFrequency] = useState<ReportFrequency>("weekly");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register("/parents/register", {
        display_name: displayName.trim(),
        email: email.trim(),
        password,
        report_frequency: frequency,
      });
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
        <label>
          Progress reports
          <select
            value={frequency}
            onChange={(e) => setFrequency(e.target.value as ReportFrequency)}
          >
            {REPORT_FREQUENCIES.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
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
