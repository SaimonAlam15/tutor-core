import { type FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { BirthDateField } from "../components/BirthDateField";
import { ConsentCheck } from "../components/ConsentCheck";
import { CopyLink } from "../components/CopyLink";
import { managePermissionLink } from "../invite";
import type { ConsentAnswered, ConsentLinkPreview } from "../types";

export const LINK_ERRORS: Record<number, string> = {
  404: "This link isn't valid. Check that you copied all of it.",
  410: "This link has expired or was already used. Ask for a new one.",
};

/** /permission/:token: a parent agrees or disagrees to the tutor, without an account. */
export function PermissionPage() {
  const { token = "" } = useParams();
  const url = `/consents/links/${encodeURIComponent(token)}`;
  const [preview, setPreview] = useState<ConsentLinkPreview | null>(null);
  const [answered, setAnswered] = useState<ConsentAnswered | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusing, setRefusing] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [name, setName] = useState("");
  const [contact, setContact] = useState("");
  const [wrongAge, setWrongAge] = useState(false);
  const [born, setBorn] = useState("");

  useEffect(() => {
    api<ConsentLinkPreview>(url)
      .then(setPreview)
      .catch((err) =>
        setError(err instanceof ApiError ? (LINK_ERRORS[err.status] ?? err.detail) : "Could not load."),
      );
  }, [url]);

  async function answer(body: object) {
    setBusy(true);
    setError(null);
    try {
      setAnswered(await api<ConsentAnswered>(url, { method: "POST", body: JSON.stringify(body) }));
    } catch (err) {
      setError(
        err instanceof ApiError
          ? (LINK_ERRORS[err.status] ?? err.detail)
          : "Could not reach the server.",
      );
    } finally {
      setBusy(false);
    }
  }

  const alert = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  if (answered?.manage_token) {
    return (
      <div className="login invite">
        <h1>Thank you</h1>
        <p>{answered.student_name} can use the tutor now.</p>
        <section className="notice">
          <p>
            <strong>Keep this private link.</strong> It's the only way to change your mind or delete{" "}
            {answered.student_name}'s account yourself, and we can't show it again.
          </p>
          <CopyLink
            link={managePermissionLink(answered.manage_token)}
            label="Your private link"
            shareTitle="My Tutor permission"
          />
        </section>
      </div>
    );
  }
  if (answered) {
    return (
      <div className="login invite">
        <h1>Thank you</h1>
        <p>
          {answered.student_name} can't use the tutor. If you change your mind, ask them to send you
          a new link.
        </p>
      </div>
    );
  }
  if (!preview) {
    return (
      <div className="login invite">
        <h1>Permission</h1>
        {alert ?? <p className="muted">Loading…</p>}
      </div>
    );
  }

  const child = preview.student_name;
  return (
    <div className="login invite">
      <h1>Can {child} use Tutor?</h1>
      <p>
        Tutor is an AI maths tutor for school students. {child} has signed up and needs a parent or
        guardian to agree.
      </p>
      <ul>
        <li>You don't need an account.</li>
        <li>
          Agreeing doesn't show you {child}'s questions or progress. For that, {child} can invite you
          to link your own account later.
        </li>
      </ul>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          answer({
            agree: true,
            name: name.trim(),
            contact: contact.trim(),
            ...(wrongAge ? { date_of_birth: born } : {}),
          });
        }}
      >
        <p>
          {child} told us they're <strong>{preview.age} years old</strong>.{" "}
          <button type="button" className="link" onClick={() => setWrongAge(!wrongAge)}>
            {wrongAge ? "That's right after all" : "That's wrong"}
          </button>
        </p>
        {wrongAge && (
          <BirthDateField label={`${child}'s date of birth`} value={born} onChange={setBorn} />
        )}
        <label>
          Your name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            autoComplete="name"
            required
          />
        </label>
        <label>
          Your phone number or email
          <input
            value={contact}
            onChange={(e) => setContact(e.target.value)}
            maxLength={254}
            autoCapitalize="none"
            required
          />
        </label>
        <p className="small muted">
          We only contact you if we're worried about {child}'s safety or about this permission.
        </p>
        <ConsentCheck name={child} checked={agreed} onChange={setAgreed} />
        {alert}
        <button type="submit" className="wide" disabled={busy || !agreed}>
          I agree
        </button>
      </form>
      {refusing ? (
        <div className="notice top-gap">
          <p>{child} won't be able to use the tutor, and will see that you said no.</p>
          <div className="action-buttons">
            <button onClick={() => answer({ agree: false })} disabled={busy}>
              Yes, I don't agree
            </button>
            <button className="secondary" onClick={() => setRefusing(false)}>
              Go back
            </button>
          </div>
        </div>
      ) : (
        <button className="secondary wide top-gap" onClick={() => setRefusing(true)}>
          I don't agree
        </button>
      )}
    </div>
  );
}
