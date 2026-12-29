import { type ReactNode, useState } from "react";
import { ApiError, api } from "../api";
import { formatTime } from "../format";
import { inviteLink, permissionLink } from "../invite";
import { CopyLink } from "./CopyLink";

const KINDS = {
  // a student's link invites a parent and a parent's link invites a child: the server picks
  // the direction from the signed-in role
  invite: {
    path: "/invites",
    toLink: inviteLink,
    button: "Create invite link",
    label: "Invite link",
    shareTitle: "Join me on Tutor",
  },
  // a student asks a parent, who needs no account to answer
  permission: {
    path: "/students/me/consent-link",
    toLink: permissionLink,
    button: "Create permission link",
    label: "Permission link",
    shareTitle: "Can I use Tutor?",
  },
};

/** Creates a one-use link and shows it to copy or share. */
export function InviteLinkPanel({
  kind = "invite",
  title,
  description,
}: {
  kind?: keyof typeof KINDS;
  title: string;
  description: ReactNode;
}) {
  const { path, toLink, button, label, shareTitle } = KINDS[kind];
  const [created, setCreated] = useState<{ token: string; expires_at: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      setCreated(await api(path, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>{title}</h2>
      <div className="muted small bottom-gap">{description}</div>
      {created ? (
        <>
          <CopyLink link={toLink(created.token)} label={label} shareTitle={shareTitle} />
          <p className="small muted">Works once, until {formatTime(created.expires_at)}.</p>
        </>
      ) : (
        <button onClick={create} disabled={busy}>
          {busy ? "Creating…" : button}
        </button>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
