import { type FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { ChildAdults } from "../../components/ChildAdults";
import { ChildPasswordPanel } from "../../components/ChildPasswordPanel";
import { ConsentCheck } from "../../components/ConsentCheck";
import { DeleteAccountPanel } from "../../components/DeleteAccountPanel";
import { formatDate } from "../../format";
import { canUseTutor, type ChildProfile } from "../../types";

/** /child/:childId/account: consent, who can see the child, and deleting the child's account. */
export function ChildAccountPage() {
  const { childId } = useParams();
  const url = `/parents/me/children/${childId}`;
  const [child, setChild] = useState<ChildProfile | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ChildProfile>(url)
      .then(setChild)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
  }, [url]);

  async function change(path: string, method: string) {
    setBusy(true);
    setError(null);
    try {
      setChild(await api<ChildProfile>(`${url}/${path}`, { method }));
      setAgreed(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  if (!child) return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>;
  const name = child.display_name;
  const adult = child.permission === "not_needed"; // then only they decide about their account

  return (
    <>
      <Link to={`/child/${childId}`} className="back">
        ← {name}'s progress
      </Link>
      <h1>{name}'s account and privacy</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {child.deletion_due ? (
        <section className="notice">
          <p>
            <strong>This account is being deleted.</strong> {name} can't sign in, and everything in
            the account will be deleted for good after {formatDate(child.deletion_due)}.
          </p>
          {!adult && (
            <button onClick={() => change("deletion", "DELETE")} disabled={busy}>
              Keep the account
            </button>
          )}
        </section>
      ) : (
        <>
          {!adult && <section className="panel">
            <h2>Your agreement</h2>
            {canUseTutor(child) ? (
              <>
                <p>
                  A parent has agreed to {name} using the AI tutor. You can read the{" "}
                  <Link to="/privacy">privacy notice</Link> again at any time.
                </p>
                <p className="small muted">
                  If you withdraw, {name} can't ask the tutor anything until a parent agrees again.
                  Past work stays.
                </p>
                <button
                  className="secondary"
                  onClick={() => change("consent", "DELETE")}
                  disabled={busy}
                >
                  Withdraw agreement
                </button>
              </>
            ) : (
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  change("consent", "PUT");
                }}
              >
                <p>{name} can't use the tutor until you agree.</p>
                <ConsentCheck name={name} checked={agreed} onChange={setAgreed} />
                <button type="submit" disabled={busy || !agreed}>
                  Let {name} use the tutor
                </button>
              </form>
            )}
          </section>}

          <ChildAdults childId={child.id} name={name} />

          {!adult && <ChildPasswordPanel child={child} />}

          {!adult && <DeleteAccountPanel<ChildProfile>
            title={`Delete ${name}'s account`}
            path={`${url}/deletion`}
            onDeleted={setChild}
          >
            {name} is signed out straight away. You then have 7 days to change your mind before
            their profile, questions and progress are erased for good.
          </DeleteAccountPanel>}
        </>
      )}
    </>
  );
}
