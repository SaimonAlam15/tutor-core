import { useState } from "react";
import { ApiError, api } from "../api";
import { formatTime } from "../format";
import { inviteLink } from "../invite";
import type { InviteCreated } from "../types";

/** Creates a one-time invite link (POST /invites). A student's link invites a parent and a
 * parent's link invites a child: the server picks the direction from the signed-in role. */
export function InviteLinkPanel({ title, description }: { title: string; description: string }) {
  const [invite, setInvite] = useState<InviteCreated | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const link = invite ? inviteLink(invite.token) : "";

  async function create() {
    setBusy(true);
    setError(null);
    try {
      setInvite(await api<InviteCreated>("/invites", { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setError("Couldn't copy. Select the link and copy it yourself.");
    }
  }

  async function share() {
    await navigator.share({ title: "Join me on Tutor", url: link }).catch(() => {});
  }

  return (
    <section className="panel">
      <h2>{title}</h2>
      <p className="muted small">{description}</p>
      {invite ? (
        <>
          <div className="answer-row">
            <input
              readOnly
              value={link}
              aria-label="Invite link"
              onFocus={(e) => e.target.select()}
            />
            <button onClick={copy}>{copied ? "Copied" : "Copy"}</button>
          </div>
          <p className="small muted">Works once, until {formatTime(invite.expires_at)}.</p>
          {/* the phone's share sheet (WhatsApp etc.), where the browser has one */}
          {"share" in navigator && (
            <button className="secondary" onClick={share}>
              Share link
            </button>
          )}
        </>
      ) : (
        <button onClick={create} disabled={busy}>
          {busy ? "Creating…" : "Create invite link"}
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
