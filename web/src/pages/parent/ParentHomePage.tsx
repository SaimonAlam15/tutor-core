import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../../api";
import { InviteLinkPanel } from "../../components/InviteLinkPanel";
import { BOARDS, canUseTutor, type ChildProfile } from "../../types";

export function boardLabel(board: string): string {
  return BOARDS.find((b) => b.value === board)?.label ?? board;
}

export function ParentHomePage() {
  const [children, setChildren] = useState<ChildProfile[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ChildProfile[]>("/parents/me/children")
      .then(setChildren)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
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
              <Link to={c.deletion_due || !canUseTutor(c) ? `/child/${c.id}/account` : `/child/${c.id}`} className="flag-card">
                <p className="quote">{c.display_name}</p>
                <p className="small muted">
                  Grade {c.grade} · {boardLabel(c.board)}
                </p>
                {c.deletion_due ? (
                  <span className="pill escalate">Being deleted</span>
                ) : (
                  !canUseTutor(c) && <span className="pill contact_parent">Needs your approval</span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}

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
