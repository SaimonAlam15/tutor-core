import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { formatDate } from "../format";
import type { ChildAdults as Adults } from "../types";

/** Who can see a child, and the adults waiting for this parent to approve them. Removing
 * someone is for admins only, so one parent can't cut off the other. */
export function ChildAdults({ childId, name }: { childId: string; name: string }) {
  const url = `/parents/me/children/${childId}`;
  const [data, setData] = useState<Adults | null>(null);
  const [contact, setContact] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Adults>(`${url}/adults`)
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
    api<{ privacy_contact: string | null }>("/auth/signup-options")
      .then((o) => setContact(o.privacy_contact))
      .catch(() => {});
  }, [url]);

  async function answer(requestId: number, how: "approve" | "decline") {
    setBusy(true);
    setError(null);
    try {
      setData(await api<Adults>(`${url}/requests/${requestId}/${how}`, { method: "POST" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>Who can see {name}'s progress</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <ul className="plain topics">
            {data.adults.map((a) => (
              <li key={a.parent_id} className="row">
                <span>
                  {a.display_name}
                  {a.is_you && " (you)"}
                </span>
                <span className="muted small">linked {formatDate(a.linked_at)}</span>
              </li>
            ))}
          </ul>
          {data.requests.map((r) => (
            <div key={r.id} className="notice top-gap">
              <p>
                <strong>{r.display_name}</strong>
                {r.email && ` (${r.email})`} wants to be linked to {name}. They would see {name}'s
                progress and conversations with the tutor. Only approve someone you know.
              </p>
              <div className="action-buttons">
                <button onClick={() => answer(r.id, "approve")} disabled={busy}>
                  Approve
                </button>
                <button
                  className="secondary"
                  onClick={() => answer(r.id, "decline")}
                  disabled={busy}
                >
                  Decline
                </button>
              </div>
            </div>
          ))}
          <p className="small muted">
            Up to {data.limit} adults. To remove someone, contact{" "}
            {contact ?? "the person who invited you"}.
          </p>
        </>
      )}
    </section>
  );
}
