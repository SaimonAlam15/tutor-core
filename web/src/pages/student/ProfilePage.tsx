import { type FormEvent, useEffect, useState } from "react";
import { ApiError, api, logout } from "../../api";
import { formatTime } from "../../format";
import {
  BOARDS,
  type Board,
  GRADES,
  type InviteCreated,
  type Language,
  LANGUAGES,
  type StudentProfile,
} from "../../types";

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.detail : "Could not reach the server.";
}

function InviteParent() {
  const [invite, setInvite] = useState<InviteCreated | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const link = invite ? `${window.location.origin}/app/invite/${invite.token}` : "";

  async function create() {
    setBusy(true);
    setError(null);
    try {
      setInvite(await api<InviteCreated>("/invites", { method: "POST" }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function share() {
    if (navigator.share) {
      await navigator.share({ title: "Join me on Tutor", url: link }).catch(() => {});
    } else {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    }
  }

  return (
    <section className="panel">
      <h2>Invite a parent</h2>
      <p className="muted small">
        A linked parent gets a report of what you've practised. They don't see anything until they
        accept your link.
      </p>
      {invite ? (
        <>
          <input readOnly value={link} aria-label="Invite link" onFocus={(e) => e.target.select()} />
          <p className="small muted">Works once, until {formatTime(invite.expires_at)}.</p>
          <button onClick={share}>{copied ? "Copied" : "Share link"}</button>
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

export function ProfilePage() {
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [draft, setDraft] = useState<StudentProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<StudentProfile>("/students/me")
      .then((p) => {
        setProfile(p);
        setDraft(p);
      })
      .catch((err) => setError(errorText(err)));
  }, []);

  function edit(changes: Partial<StudentProfile>) {
    setDraft((d) => (d ? { ...d, ...changes } : d));
    setSaved(false);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!draft || !profile) return;
    setBusy(true);
    setError(null);
    // PATCH only what changed
    const changes = Object.fromEntries(
      (["display_name", "grade", "board", "language", "interests"] as const)
        .filter((k) => draft[k] !== profile[k])
        .map((k) => [k, typeof draft[k] === "string" ? String(draft[k]).trim() : draft[k]]),
    );
    try {
      const updated = await api<StudentProfile>("/students/me", {
        method: "PATCH",
        body: JSON.stringify(changes),
      });
      setProfile(updated);
      setDraft(updated);
      setSaved(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!draft) return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>;

  return (
    <>
      <h1>Your profile</h1>
      <form className="panel" onSubmit={save}>
        <label>
          Name
          <input
            value={draft.display_name}
            onChange={(e) => edit({ display_name: e.target.value })}
            maxLength={80}
            required
          />
        </label>
        <div className="two-col">
          <label>
            Grade
            <select value={draft.grade} onChange={(e) => edit({ grade: Number(e.target.value) })}>
              {GRADES.map((g) => (
                <option key={g} value={g}>
                  Grade {g}
                </option>
              ))}
            </select>
          </label>
          <label>
            Board
            <select value={draft.board} onChange={(e) => edit({ board: e.target.value as Board })}>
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
          <select
            value={draft.language}
            onChange={(e) => edit({ language: e.target.value as Language })}
          >
            {LANGUAGES.map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
        <label>
          Things you like
          <input
            value={draft.interests}
            onChange={(e) => edit({ interests: e.target.value })}
            maxLength={200}
            placeholder="football, drawing, cricket"
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : saved ? "Saved" : "Save changes"}
        </button>
      </form>

      <InviteParent />

      <button className="secondary wide" onClick={() => logout()}>
        Sign out
      </button>
    </>
  );
}
