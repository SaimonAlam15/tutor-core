import { type FormEvent, type ReactNode, useState } from "react";
import { ApiError } from "../api";
import { BOARDS, type Board, GRADES, type Language, LANGUAGES } from "../types";
import { BirthDateField } from "./BirthDateField";

type LoginKind = "username" | "email";

/** The body of StudentAccountCreate (app/students/schemas.py). */
export interface StudentAccountBody {
  display_name: string;
  grade: number;
  date_of_birth: string;
  board: Board;
  language: Language;
  interests: string;
  username?: string;
  email?: string;
  password: string;
}

/** A new student account. Used by student sign-up and by a parent adding their child. */
export function StudentAccountForm({
  forChild = false,
  submitLabel,
  busyLabel,
  onSubmit,
  extraFields,
}: {
  forChild?: boolean;
  submitLabel: string;
  busyLabel: string;
  onSubmit: (body: StudentAccountBody) => Promise<void>;
  /** Shown just above the error and the submit button, e.g. the pilot code box. */
  extraFields?: ReactNode;
}) {
  const [displayName, setDisplayName] = useState("");
  const [grade, setGrade] = useState(8);
  const [born, setBorn] = useState("");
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
      await onSubmit({
        display_name: displayName.trim(),
        grade,
        date_of_birth: born,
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
    <form onSubmit={submit}>
      <label>
        {forChild ? "Child's name" : "Your name"}
        <input
          value={displayName}
          onChange={(e) => setDisplayName(e.target.value)}
          maxLength={80}
          autoComplete={forChild ? "off" : "given-name"}
          required
        />
      </label>
      <BirthDateField value={born} onChange={setBorn} />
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
        {forChild ? "Things they like" : "Things you like"}{" "}
        <span className="muted small">(the tutor uses them in examples)</span>
        <input
          value={interests}
          onChange={(e) => setInterests(e.target.value)}
          maxLength={200}
          placeholder="football, drawing, cricket"
        />
      </label>
      <fieldset>
        <legend>{forChild ? "They sign in with" : "Sign in with"}</legend>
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
            autoComplete={forChild ? "off" : "username"}
            autoCapitalize="none"
            required
          />
        ) : (
          <input
            type="email"
            value={loginName}
            onChange={(e) => setLoginName(e.target.value)}
            autoComplete={forChild ? "off" : "email"}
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
      {extraFields}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="wide" disabled={busy}>
        {busy ? busyLabel : submitLabel}
      </button>
    </form>
  );
}
