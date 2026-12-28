import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { formatDate } from "../format";
import type { GivenConsent } from "../types";

const ERRORS: Record<number, string> = {
  404: "This link isn't valid. Check that you copied all of it.",
  410: "This page is no longer in use, because someone has answered again since.",
};

/** /permission/manage/:token: the private page of a parent who agreed without an account. It
 * shows nothing of the student's work. */
export function ManagePermissionPage() {
  const { token = "" } = useParams();
  const url = `/consents/given/${encodeURIComponent(token)}`;
  const [given, setGiven] = useState<GivenConsent | null>(null);
  const [confirming, setConfirming] = useState<"withdraw" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<GivenConsent>(url)
      .then(setGiven)
      .catch((err) =>
        setError(err instanceof ApiError ? (ERRORS[err.status] ?? err.detail) : "Could not load."),
      );
  }, [url]);

  async function send(path: string, method: string) {
    setBusy(true);
    setError(null);
    try {
      setGiven(await api<GivenConsent>(url + path, { method }));
      setConfirming(null);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? (ERRORS[err.status] ?? err.detail)
          : "Could not reach the server.",
      );
    } finally {
      setBusy(false);
    }
  }

  const child = given?.student_name;
  return (
    <div className="login invite">
      <h1>{child ? `Your permission for ${child}` : "Your permission"}</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!given && !error && <p className="muted">Loading…</p>}
      {given?.deletion_due && (
        <section className="notice">
          <p>
            <strong>{child}'s account is being deleted.</strong> Everything in it is erased for good
            after {formatDate(given.deletion_due)}.
          </p>
          <button onClick={() => send("/deletion", "DELETE")} disabled={busy}>
            Keep the account
          </button>
        </section>
      )}
      {given && !given.deletion_due && (
        <>
          <section className="panel">
            {given.active ? (
              <p>
                You agreed to {child} using the AI tutor on {formatDate(given.given_at)}. You can
                read the <Link to="/privacy">privacy notice</Link> at any time.
              </p>
            ) : (
              <p>
                You took back your permission, so {child} can't use the tutor. To agree again, ask{" "}
                {child} for a new link.
              </p>
            )}
            {given.active && confirming !== "withdraw" && (
              <button className="secondary" onClick={() => setConfirming("withdraw")}>
                Take back my permission
              </button>
            )}
            {confirming === "withdraw" && (
              <Confirm
                text={`${child} can't ask the tutor anything until a parent agrees again. Past work stays.`}
                yes="Yes, take it back"
                busy={busy}
                onYes={() => send("", "DELETE")}
                onNo={() => setConfirming(null)}
              />
            )}
          </section>
          <section className="panel">
            <h2>Delete {child}'s account</h2>
            {confirming === "delete" ? (
              <Confirm
                text={`${child} is signed out straight away. Their profile, questions and progress are erased for good after 7 days. Until then you can undo it here.`}
                yes="Yes, delete the account"
                busy={busy}
                onYes={() => send("/deletion", "POST")}
                onNo={() => setConfirming(null)}
              />
            ) : (
              <button className="secondary danger" onClick={() => setConfirming("delete")}>
                Delete {child}'s account
              </button>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function Confirm({
  text,
  yes,
  busy,
  onYes,
  onNo,
}: {
  text: string;
  yes: string;
  busy: boolean;
  onYes: () => void;
  onNo: () => void;
}) {
  return (
    <div className="notice">
      <p>{text}</p>
      <div className="action-buttons">
        <button className="danger" onClick={onYes} disabled={busy}>
          {yes}
        </button>
        <button className="secondary" onClick={onNo}>
          Cancel
        </button>
      </div>
    </div>
  );
}
