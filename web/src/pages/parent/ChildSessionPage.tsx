import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { Transcript } from "../../components/Transcript";
import { formatTime } from "../../format";
import { MathText } from "../../MathText";
import type { SessionDetail } from "../../types";
import { STATUS_LABEL } from "../student/HomePage";

/** Read-only view of a child's session. The API leaves out turns flagged as safety concerns. */
export function ChildSessionPage() {
  const { childId, sessionId } = useParams();
  const [session, setSession] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<SessionDetail>(`/parents/me/children/${childId}/sessions/${sessionId}`)
      .then(setSession)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load."));
  }, [childId, sessionId]);

  if (error) return <p className="error">{error}</p>;
  if (!session) return <p className="muted">Loading…</p>;

  return (
    <div className="chat">
      <Link to={`/child/${childId}`} className="back">
        ← Back to report
      </Link>
      <section className="panel question">
        <span className="who">Question</span>
        <MathText text={session.question} />
        <p className="row small muted">
          <span className={`pill ${session.status}`}>{STATUS_LABEL[session.status]}</span>
          <span>{formatTime(session.created_at)}</span>
        </p>
      </section>
      <Transcript turns={session.turns} />
    </div>
  );
}
