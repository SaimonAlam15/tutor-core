import { type FormEvent, useEffect, useState } from "react";
import { ApiError, api } from "../../api";
import { BirthDateField } from "../../components/BirthDateField";
import { formatDate } from "../../format";
import type { AdminFamily, Permission, PermissionCounts } from "../../types";

const PERMISSION: Record<Permission, string> = {
  given: "a parent has agreed",
  not_needed: "18 or over, so no permission needed",
  needs_birth_date: "hasn't given a date of birth yet",
  needs_parent: "waiting for a parent's permission",
  needs_tick: "hasn't confirmed a parent's permission yet",
};

/** Students who signed up and still can't use the tutor, to see if the step puts them off. */
function Waiting() {
  const [counts, setCounts] = useState<PermissionCounts | null>(null);
  useEffect(() => {
    api<PermissionCounts>("/admin/families/permissions")
      .then(setCounts)
      .catch(() => {}); // the search matters more
  }, []);
  if (!counts) return null;
  return (
    <section className="panel">
      <h2>Permission so far</h2>
      <p>
        <strong>
          {counts.allowed} of {counts.students}
        </strong>{" "}
        students can use the tutor. The others:
      </p>
      <ul>
        <li>{counts.no_link} haven't asked a parent yet</li>
        <li>{counts.no_answer} made a link, but no parent has answered</li>
        <li>{counts.refused} have a parent who said no or took permission back</li>
        {counts.ended > 0 && <li>{counts.ended} lost it when the parent who agreed left</li>}
      </ul>
    </section>
  );
}

/** Find a child, see the linked adults, remove a wrong link, answer a waiting request, and act
 * for a parent who has no account. */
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
      <Waiting />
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

  async function send(path: string, method: string, body?: object) {
    setBusy(true);
    setError(null);
    try {
      onChange(
        await api<AdminFamily>(`/admin/families/${family.student_id}/${path}`, {
          method,
          ...(body ? { body: JSON.stringify(body) } : {}),
        }),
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
        {family.date_of_birth && `born ${formatDate(family.date_of_birth)} · `}
        {PERMISSION[family.permission]}
      </p>
      {family.permission_from && (
        <p className="small">
          Agreed through a link: {family.permission_from.name} · {family.permission_from.contact}
        </p>
      )}
      {family.deletion_due && (
        <p className="notice">
          This account is being deleted. It's erased after {formatDate(family.deletion_due)}.
        </p>
      )}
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
      <OnRequest family={family} busy={busy} send={send} />
    </div>
  );
}

/** For parents and students who can't do it themselves, e.g. a parent who lost their link. */
function OnRequest({
  family,
  busy,
  send,
}: {
  family: AdminFamily;
  busy: boolean;
  send: (path: string, method: string, body?: object) => Promise<void>;
}) {
  const [born, setBorn] = useState("");
  return (
    <details className="top-gap">
      <summary>Do something they asked for</summary>
      <p className="small muted">
        Check first that the request really comes from the student's parent, or from the student.
      </p>
      <div className="action-buttons">
        {family.permission === "given" && (
          <button
            className="secondary"
            onClick={() => send("permission", "DELETE")}
            disabled={busy}
          >
            Take back permission
          </button>
        )}
        {family.deletion_due ? (
          <button className="secondary" onClick={() => send("deletion", "DELETE")} disabled={busy}>
            Keep the account
          </button>
        ) : (
          <button
            className="secondary danger"
            onClick={() => send("deletion", "POST")}
            disabled={busy}
          >
            Delete the account in 7 days
          </button>
        )}
      </div>
      <form
        className="top-gap"
        onSubmit={(e) => {
          e.preventDefault();
          send("birth-date", "PUT", { date_of_birth: born });
        }}
      >
        <BirthDateField label="Correct the date of birth" value={born} onChange={setBorn} />
        <button type="submit" className="secondary" disabled={busy}>
          Save date of birth
        </button>
      </form>
    </details>
  );
}
