import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../../api";
import { formatDate, formatTime, outcomeLabel } from "../../format";
import type { FlagPage } from "../../types";

const PAGE_SIZE = 50;

export function FlagQueuePage() {
  const [params, setParams] = useSearchParams();
  const reviewed = params.get("reviewed") === "true";
  const page = Math.max(0, Number(params.get("page") ?? 0) || 0);
  const [data, setData] = useState<FlagPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    api<FlagPage>(`/admin/safety-flags?reviewed=${reviewed}&limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e instanceof ApiError ? e.detail : "Could not load flags."));
    return () => {
      live = false;
    };
  }, [reviewed, page]);

  const show = (r: boolean) => setParams(r ? { reviewed: "true" } : {});
  const pages = data ? Math.ceil(data.total / PAGE_SIZE) : 0;

  return (
    <section>
      <h1>Safety flags</h1>
      <nav className="tabs" aria-label="Filter">
        <button className={reviewed ? "" : "active"} onClick={() => show(false)}>
          To review{!reviewed && data ? <span className="badge">{data.total}</span> : null}
        </button>
        <button className={reviewed ? "active" : ""} onClick={() => show(true)}>
          Reviewed
        </button>
      </nav>

      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.items.length === 0 && (
        <p className="muted">{reviewed ? "No reviewed flags yet." : "Nothing to review. 🎉"}</p>
      )}

      <ul className="flag-list">
        {data?.items.map((f) => (
          <li key={f.id}>
            <Link to={`/admin/safety/${f.id}`} className="flag-card">
              <div className="row">
                <strong>{f.student ? `${f.student.display_name} · grade ${f.student.grade}` : "Unknown student"}</strong>
                <span className="muted">{formatTime(f.created_at)}</span>
              </div>
              <p className="quote">“{f.student_input ?? f.question}”</p>
              <p className="muted small">Tutor: {f.tutor_message}</p>
              {f.erased_on && (
                <span className="pill escalate">Erased after {formatDate(f.erased_on)}</span>
              )}
              {f.reviewed_at && <span className={`pill ${f.outcome}`}>{outcomeLabel(f.outcome)}</span>}
            </Link>
          </li>
        ))}
      </ul>

      {pages > 1 && (
        <div className="pager">
          <button disabled={page === 0} onClick={() => setParams({ ...(reviewed ? { reviewed: "true" } : {}), page: String(page - 1) })}>
            Previous
          </button>
          <span className="muted">
            Page {page + 1} of {pages}
          </span>
          <button disabled={page + 1 >= pages} onClick={() => setParams({ ...(reviewed ? { reviewed: "true" } : {}), page: String(page + 1) })}>
            Next
          </button>
        </div>
      )}
    </section>
  );
}
