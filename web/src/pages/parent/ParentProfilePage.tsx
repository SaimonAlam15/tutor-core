import { type FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api, logout } from "../../api";
import { DeleteAccountPanel } from "../../components/DeleteAccountPanel";
import { type ParentProfile, REPORT_FREQUENCIES, type ReportFrequency } from "../../types";

export function ParentProfilePage() {
  const [profile, setProfile] = useState<ParentProfile | null>(null);
  const [name, setName] = useState("");
  const [frequency, setFrequency] = useState<ReportFrequency>("weekly");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<ParentProfile>("/parents/me")
      .then((p) => {
        setProfile(p);
        setName(p.display_name);
        setFrequency(p.report_frequency);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
  }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!profile) return;
    setBusy(true);
    setError(null);
    const changes: Partial<ParentProfile> = {};
    if (name.trim() !== profile.display_name) changes.display_name = name.trim();
    if (frequency !== profile.report_frequency) changes.report_frequency = frequency;
    try {
      const updated = await api<ParentProfile>("/parents/me", {
        method: "PATCH",
        body: JSON.stringify(changes),
      });
      setProfile(updated);
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  if (!profile) return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>;

  return (
    <>
      <h1>Your profile</h1>
      <form className="panel" onSubmit={save}>
        <label>
          Name
          <input
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setSaved(false);
            }}
            maxLength={80}
            required
          />
        </label>
        <label>
          Progress reports
          <select
            value={frequency}
            onChange={(e) => {
              setFrequency(e.target.value as ReportFrequency);
              setSaved(false);
            }}
          >
            {REPORT_FREQUENCIES.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        <p className="small muted">
          This also sets the default period on your children's reports. Reports by email come
          later.
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : saved ? "Saved" : "Save changes"}
        </button>
      </form>
      <DeleteAccountPanel
        title="Delete my account"
        path="/parents/me/deletion"
        onDeleted={() => logout()}
      >
        You're signed out straight away, and your details are erased for good after 7 days. Your
        children's accounts stay, but they can't use the tutor if you're the parent who agreed to
        it. To delete a child's account too, do that first from their page.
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
