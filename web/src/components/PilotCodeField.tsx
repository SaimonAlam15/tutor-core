import { useEffect, useState } from "react";

/** Whether sign-up needs the pilot code (GET /auth/signup-options, see SIGNUP_CODE on the
 * server). Until the answer arrives, or if it fails, the box stays hidden: the server still
 * refuses a missing code, and its message says so. */
export function useSignupCode() {
  const [required, setRequired] = useState(false);
  const [code, setCode] = useState("");
  useEffect(() => {
    let live = true;
    fetch("/auth/signup-options")
      .then((res) => (res.ok ? res.json() : { code_required: false }))
      .then((body) => live && setRequired(Boolean(body.code_required)))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  /** Adds signup_code to a registration body when the code is needed. */
  const withCode = <T extends object>(body: T): T =>
    required ? { ...body, signup_code: code.trim() } : body;
  return { required, code, setCode, withCode };
}

export function PilotCodeField({ code, setCode }: { code: string; setCode: (v: string) => void }) {
  return (
    <label>
      Pilot code <span className="muted small">(from the person who invited you)</span>
      <input
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete="off"
        autoCapitalize="none"
        required
      />
    </label>
  );
}
