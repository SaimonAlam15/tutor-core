import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import type { StudentProfile } from "../types";
import { BirthDateField } from "./BirthDateField";
import { InviteLinkPanel } from "./InviteLinkPanel";
import { PermissionWhy } from "./PermissionWhy";

/** Takes the place of the question box while the student may not use the tutor yet, and gets
 * them what's missing. */
export function PermissionPanel({
  student,
  onChange,
}: {
  student: StudentProfile;
  onChange: (student: StudentProfile) => void;
}) {
  if (student.permission === "needs_birth_date") return <BirthDatePanel onChange={onChange} />;
  if (student.permission === "needs_tick") return <TickPanel onChange={onChange} />;
  return (
    <>
      {student.parent_refused && (
        <p className="notice">
          A parent or guardian said no to the tutor for now. Talk to them about it. If they change
          their mind, send them a new link.
        </p>
      )}
      <InviteLinkPanel
        kind="permission"
        title="Ask a parent for permission"
        description={
          <>
            <p>
              A parent or guardian needs to agree before you can use the tutor. Send them this link.
              They don't need an account, and saying yes doesn't let them see your questions or
              progress.
            </p>
            <PermissionWhy />
            <p>
              They'll leave a phone number or email. We only use it if we're worried about your
              safety, or to check this permission.
            </p>
            <p>
              Is a parent already linked to your account? They can agree from their own app instead.
            </p>
          </>
        }
      />
    </>
  );
}

function usePut(path: string, onChange: (student: StudentProfile) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function put(body: object) {
    setBusy(true);
    setError(null);
    try {
      onChange(await api<StudentProfile>(path, { method: "PUT", body: JSON.stringify(body) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
      setBusy(false);
    }
  }
  return { busy, error, put };
}

function BirthDatePanel({ onChange }: { onChange: (student: StudentProfile) => void }) {
  const [born, setBorn] = useState("");
  const { busy, error, put } = usePut("/students/me/birth-date", onChange);
  return (
    <form
      className="panel"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        put({ date_of_birth: born });
      }}
    >
      <h2>One more thing about you</h2>
      <BirthDateField value={born} onChange={setBorn} />
      <p className="small muted">Check it before you save: you can't change it later.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={busy}>
        Save
      </button>
    </form>
  );
}

function TickPanel({ onChange }: { onChange: (student: StudentProfile) => void }) {
  const [ticked, setTicked] = useState(false);
  const { busy, error, put } = usePut("/students/me/consent", onChange);
  return (
    <form
      className="panel"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        put({ has_permission: true });
      }}
    >
      <h2>Check with a parent first</h2>
      <label className="choice">
        <input
          type="checkbox"
          checked={ticked}
          onChange={(e) => setTicked(e.target.checked)}
          required
        />
        <span>
          A parent or guardian knows about the{" "}
          <Link to="/privacy" target="_blank">
            privacy notice
          </Link>{" "}
          and agrees to me using the AI tutor.
        </span>
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={busy || !ticked}>
        Continue
      </button>
    </form>
  );
}
