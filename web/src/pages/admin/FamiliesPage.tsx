import { type FormEvent, useState } from "react";
import { ApiError, api } from "../../api";
import { formatDate } from "../../format";
import type { AdminFamily } from "../../types";

/** Find a child, see the linked adults, and remove a wrong link or answer a waiting request. */
export function FamiliesPage() {
  const [query, setQuery] = useState("");
  const [families, setFamilies] = useState<AdminFamily[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function search(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      setFamilies(
        await api<AdminFamily[]>(`/admin/families?q=${encodeURIComponent(query.trim())}`),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    }
  }

  return (
    <section>
      <h1>Families</h1>
      <form onSubmit={search}>
        <label>
          Child's name, username or email
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            minLength={2}
            autoCapitalize="none"
            required
          />
        </label>
        <button type="submit">Search</button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {families?.length === 0 && <p className="muted">No child found.</p>}
      <div className="top-gap">
        {families?.map((f) => (
          <FamilyCard
            key={f.student_id}
            family={f}
            onChange={(updated) =>
              setFamilies(
                (all) =>
                  all?.map((x) => (x.student_id === updated.student_id ? updated : x)) ?? null,
              )
            }
          />
        ))}
      </div>
    </section>
  );
}

function FamilyCard({
  family,
  onChange,
}: {
  family: AdminFamily;
  onChange: (f: AdminFamily) => void;
}) {
  const [confirming, setConfirming] = useState<string | null>(null); // a parent_id
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(path: string, method: string) {
    setBusy(true);
    setError(null);
    try {
      onChange(
        await api<AdminFamily>(`/admin/families/${family.student_id}/${path}`, { method }),
      );
      setConfirming(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <h2>{family.display_name}</h2>
      <p className="small muted">
        Grade {family.grade} · signs in as {family.login} ·{" "}
        {family.has_consent ? "a parent has agreed" : "no parent has agreed yet"}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {family.adults.length === 0 && <p className="muted">No linked adults.</p>}
      <ul className="plain topics">
        {family.adults.map((a) => (
          <li key={a.parent_id}>
            <div className="row">
              <span>
                {a.display_name}
                <span className="muted small">
                  {" "}
                  {a.email} · linked {formatDate(a.linked_at)}
                </span>
              </span>
              {confirming !== a.parent_id && (
                <button className="secondary danger" onClick={() => setConfirming(a.parent_id)}>
                  Remove {a.display_name}
                </button>
              )}
            </div>
            {confirming === a.parent_id && (
              <div className="notice">
                <p>
                  {a.display_name} will stop seeing {family.display_name} straight away. If{" "}
                  {a.display_name} is the parent who agreed to the tutor, {family.display_name}{" "}
                  can't use it until another parent agrees.
                </p>
                <div className="action-buttons">
                  <button
                    className="danger"
                    onClick={() => send(`adults/${a.parent_id}`, "DELETE")}
                    disabled={busy}
                  >
                    Yes, remove
                  </button>
                  <button className="secondary" onClick={() => setConfirming(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
      {family.requests.map((r) => (
        <div key={r.id} className="notice top-gap">
          <p>
            <strong>{r.display_name}</strong> ({r.email}) is waiting for a linked parent's approval
            since {formatDate(r.asked_at)}. Answer for them only if they can't be reached.
          </p>
          <div className="action-buttons">
            <button onClick={() => send(`requests/${r.id}/approve`, "POST")} disabled={busy}>
              Approve
            </button>
            <button
              className="secondary"
              onClick={() => send(`requests/${r.id}/decline`, "POST")}
              disabled={busy}
            >
              Decline
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
