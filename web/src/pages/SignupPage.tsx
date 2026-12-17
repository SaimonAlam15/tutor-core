import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, register } from "../api";
import { BOARDS, type Board, GRADES, type Language, LANGUAGES } from "../types";

type LoginKind = "username" | "email";

/** Student self-registration. POST /students/register signs the new account in, so the app
 * switches to the student home as soon as it returns. */
export function SignupPage() {
  const [displayName, setDisplayName] = useState("");
  const [grade, setGrade] = useState(8);
  const [board, setBoard] = useState<Board>("cambridge");
  const [language, setLanguage] = useState<Language>("English");
  const [interests, setInterests] = useState("");
  const [loginKind, setLoginKind] = useState<LoginKind>("username");
  const [loginName, setLoginName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register("/students/register", {
        display_name: displayName.trim(),
        grade,
        board,
        language,
        interests: interests.trim(),
        [loginKind]: loginName.trim(),
        password,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Create your account</h1>
      <form onSubmit={submit}>
        <label>
          Your name
          <input
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            maxLength={80}
            autoComplete="given-name"
            required
          />
        </label>
        <div className="two-col">
          <label>
            Grade
            <select value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
              {GRADES.map((g) => (
                <option key={g} value={g}>
                  Grade {g}
                </option>
              ))}
            </select>
          </label>
          <label>
            Board
            <select value={board} onChange={(e) => setBoard(e.target.value as Board)}>
              {BOARDS.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label>
          Language
          <select value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            {LANGUAGES.map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
        <label>
          Things you like <span className="muted small">(the tutor uses them in examples)</span>
          <input
            value={interests}
            onChange={(e) => setInterests(e.target.value)}
            maxLength={200}
            placeholder="football, drawing, cricket"
          />
        </label>
        <fieldset>
          <legend>Sign in with</legend>
          <div className="segmented">
            {(["username", "email"] as LoginKind[]).map((kind) => (
              <button
                key={kind}
                type="button"
                className={loginKind === kind ? "active" : ""}
                aria-pressed={loginKind === kind}
                onClick={() => setLoginKind(kind)}
              >
                {kind === "username" ? "Username" : "Email"}
              </button>
            ))}
          </div>
        </fieldset>
        <label>
          {loginKind === "username" ? "Username" : "Email"}
          {loginKind === "username" ? (
            <input
              value={loginName}
              onChange={(e) => setLoginName(e.target.value)}
              pattern="[A-Za-z0-9_.]{3,40}"
              title="3 to 40 letters, numbers, dots or underscores"
              autoComplete="username"
              autoCapitalize="none"
              required
            />
          ) : (
            <input
              type="email"
              value={loginName}
              onChange={(e) => setLoginName(e.target.value)}
              autoComplete="email"
              required
            />
          )}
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
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "Creating your account…" : "Create account"}
        </button>
      </form>
      <p className="muted center-text">
        Already have an account? <Link to="/">Sign in</Link>
      </p>
    </main>
  );
}
