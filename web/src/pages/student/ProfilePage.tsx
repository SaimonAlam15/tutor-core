import { type FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api, logout } from "../../api";
import { DeleteAccountPanel } from "../../components/DeleteAccountPanel";
import { InviteLinkPanel } from "../../components/InviteLinkPanel";
import { formatDate } from "../../format";
import {
  BOARDS,
  type Board,
  GRADES,
  type Language,
  LANGUAGES,
  type StudentProfile,
} from "../../types";

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.detail : "Could not reach the server.";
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
        {draft.date_of_birth && (
          <p className="small muted">Date of birth: {formatDate(draft.date_of_birth)}</p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : saved ? "Saved" : "Save changes"}
        </button>
      </form>

      <InviteLinkPanel
        title="Invite a parent"
        description="This is up to you. A linked parent sees your progress and your conversations with the tutor. They don't see anything until they accept your link."
      />

      <DeleteAccountPanel
        title="Delete my account"
        path="/students/me/deletion"
        onDeleted={() => logout()}
      >
        You're signed out straight away, and your profile, questions and progress are erased
        for good after 7 days. It's a good idea to talk to your parent first.
      </DeleteAccountPanel>
      <p className="small">
        <Link to="/privacy">Privacy notice</Link>
      </p>

      <button className="secondary wide" onClick={() => logout()}>
        Sign out
      </button>
    </>
  );
}
