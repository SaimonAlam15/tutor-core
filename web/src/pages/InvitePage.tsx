import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api, logout } from "../api";
import { useAuth } from "../auth";
import { ConsentCheck } from "../components/ConsentCheck";
import { forgetInvite, rememberInvite } from "../invite";
import type { InviteAccepted, InvitePreview } from "../types";

const GONE: Record<number, string> = {
  404: "This invite link isn't valid. Ask for a new one.",
  410: "This invite link has expired or was already used. Ask for a new one.",
};

/** /invite/:token, for everyone. Shows who sent the invite (no sign-in needed). Signed out, it
 * remembers the token and offers sign-in or sign-up, which come back here afterwards. Signed in
 * with the right role, it accepts. */
export function InvitePage() {
  const { token = "" } = useParams();
  const { signedIn, role } = useAuth();
  const navigate = useNavigate();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [linked, setLinked] = useState<InviteAccepted | null>(null);
  const [busy, setBusy] = useState(false);
  const [agreed, setAgreed] = useState(false); // parents only: consent for the child

  useEffect(() => {
    api<InvitePreview>(`/invites/${encodeURIComponent(token)}`)
      .then((p) => {
        setPreview(p);
        if (!signedIn) rememberInvite(token);
      })
      .catch((err) => {
        forgetInvite();
        setError(err instanceof ApiError ? (GONE[err.status] ?? err.detail) : "Could not load.");
      });
  }, [token, signedIn]);

  const askConsent = role === "parent" && preview?.needs_consent === true;

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      const res = await api<InviteAccepted>(`/invites/${encodeURIComponent(token)}/accept`, {
        method: "POST",
        ...(askConsent ? { body: JSON.stringify({ consent: agreed }) } : {}),
      });
      forgetInvite();
      setLinked(res);
    } catch (err) {
      setError(err instanceof ApiError ? (GONE[err.status] ?? err.detail) : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  function notNow() {
    forgetInvite();
    navigate("/", { replace: true });
  }

  const body = (() => {
    if (linked) {
      return (
        <>
          {linked.status === "linked" ? (
            <p>You're now linked with {linked.linked_with}.</p>
          ) : role === "parent" ? (
            <p>
              Almost done. {linked.linked_with} already has a parent linked, so that parent needs to
              approve you first. They'll see your name and email when they open Tutor.
            </p>
          ) : (
            <p>
              Almost done. You already have a parent linked, so they need to approve{" "}
              {linked.linked_with} first. Ask them to open Tutor.
            </p>
          )}
          <Link to="/" className="button">
            Continue
          </Link>
        </>
      );
    }
    if (error && !preview) {
      return (
        <>
          <p className="error">{error}</p>
          <Link to="/">Go to the app</Link>
        </>
      );
    }
    if (!preview) return <p className="muted">Loading…</p>;

    const asWhat = preview.invitee_role === "parent" ? "their parent" : "their child";
    const intro = (
      <p>
        <strong>{preview.inviter_name}</strong> has invited you to link your account as {asWhat}.
        {preview.invitee_role === "parent"
          ? " You'll see their progress and their conversations with the tutor."
          : " They'll see your progress and your conversations with the tutor."}
      </p>
    );

    if (!signedIn) {
      const signupPath = preview.invitee_role === "parent" ? "/signup/parent" : "/signup";
      return (
        <>
          {intro}
          <div className="stack">
            <Link to={signupPath} className="button primary">
              Create a {preview.invitee_role} account
            </Link>
            <Link to="/" className="button">
              I already have an account
            </Link>
          </div>
        </>
      );
    }
    if (role !== preview.invitee_role) {
      return (
        <>
          {intro}
          <p className="notice">
            This invite is for a {preview.invitee_role} account, but you're signed in as a {role}.
          </p>
          <div className="stack">
            <button onClick={() => logout()}>Sign out and use another account</button>
            <button className="secondary" onClick={notNow}>
              Not now
            </button>
          </div>
        </>
      );
    }
    return (
      <>
        {intro}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {askConsent && preview && (
          <ConsentCheck name={preview.inviter_name} checked={agreed} onChange={setAgreed} />
        )}
        <div className="stack">
          <button onClick={accept} disabled={busy || (askConsent && !agreed)}>
            {busy ? "Linking…" : "Accept"}
          </button>
          <button className="secondary" onClick={notNow}>
            Not now
          </button>
        </div>
      </>
    );
  })();

  return (
    // a div, not <main>: signed in, this page sits inside the app shell's <main>
    <div className="login invite">
      <h1>Invite</h1>
      {body}
    </div>
  );
}
