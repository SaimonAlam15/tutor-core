import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../../api";
import { InviteLinkPanel } from "../../components/InviteLinkPanel";
import { BOARDS, canUseTutor, type ChildProfile, type MyLinkRequest } from "../../types";

export function boardLabel(board: string): string {
  return BOARDS.find((b) => b.value === board)?.label ?? board;
}

/** Something only the child's account page can settle, so the list links there. */
function needsAttention(c: ChildProfile): boolean {
  return c.deletion_due !== null || !canUseTutor(c) || c.link_requests > 0;
}

export function ParentHomePage() {
  const [children, setChildren] = useState<ChildProfile[] | null>(null);
  const [waiting, setWaiting] = useState<MyLinkRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ChildProfile[]>("/parents/me/children")
      .then(setChildren)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
    api<MyLinkRequest[]>("/parents/me/link-requests")
      .then(setWaiting)
      .catch(() => {}); // the list of children matters more
  }, []);

  return (
    <>
      <h1>Your children</h1>
      {error && <p className="error">{error}</p>}
      {children === null && !error && <p className="muted">Loading…</p>}
      {children?.length === 0 && (
        <p className="muted">
          No children linked yet. Add your child's account below, or invite a child who already
          has one.
        </p>
      )}
      {children && children.length > 0 && (
        <ul className="flag-list">
          {children.map((c) => (
            <li key={c.id}>
              <Link to={needsAttention(c) ? `/child/${c.id}/account` : `/child/${c.id}`} className="flag-card">
                <p className="quote">{c.display_name}</p>
                <p className="small muted">
                  Grade {c.grade} · {boardLabel(c.board)}
                </p>
                {c.deletion_due ? (
                  <span className="pill escalate">Being deleted</span>
                ) : (
                  !canUseTutor(c) && <span className="pill contact_parent">Needs your approval</span>
                )}
                {!c.deletion_due && c.link_requests > 0 && (
                  <span className="pill contact_parent">Someone asked to be linked</span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}

      {waiting.map((w, i) => (
        <p key={i} className="notice top-gap">
          Waiting for {w.child_name}'s other parent to approve you.
        </p>
      ))}

      <div className="stack top-gap bottom-gap">
        <Link to="/children/new" className="button primary">
          Add a child account
        </Link>
      </div>

      <InviteLinkPanel
        title="Child already has an account?"
        description="Send them this link. Once they accept, you'll see their progress here."
      />
    </>
  );
}
