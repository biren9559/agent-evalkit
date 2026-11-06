import type { ReactNode } from "react";
import type { ApiError } from "../api";
import { pts } from "../format";

export function Delta({ before, after }: { before: number | null | undefined; after: number | null | undefined }) {
  const d = pts(before, after);
  if (!d) return <span className="muted">–</span>;
  if (d.dir === "flat") return <span className="delta muted">no change</span>;
  return (
    <span className={`delta ${d.dir}`} title={`was ${Math.round((before as number) * 100)}%`}>
      <svg width="9" height="9" viewBox="0 0 10 10" aria-hidden="true">
        {d.dir === "up" ? <path d="M5 1.5l4 6H1z" fill="currentColor" /> : <path d="M5 8.5l4-6H1z" fill="currentColor" />}
      </svg>
      {d.text}
    </span>
  );
}

export function Problem({ error }: { error: ApiError }) {
  if (error.status === 404 && /no results yet/.test(error.message)) {
    return (
      <div className="empty">
        <h2>No eval results yet</h2>
        <p className="secondary">Run a suite, or load an existing Harbor job folder, then refresh this page.</p>
        <p><code>evalkit run smoke</code> or <code>evalkit ingest jobs/&lt;job-name&gt;</code></p>
      </div>
    );
  }
  return (
    <div className="empty">
      <h2>Couldn't load this view</h2>
      <p className="error">{error.message}</p>
      <p className="muted">Check that <code>evalkit dashboard</code> is still running, then refresh.</p>
    </div>
  );
}

export function Loading() {
  return <p className="muted" style={{ padding: "40px 0" }} aria-live="polite">Loading results…</p>;
}

export function Section({ title, note, children, id }: { title: string; note?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section className="section" aria-labelledby={id}>
      <div className="section-head">
        <h2 id={id}>{title}</h2>
        {note && <p>{note}</p>}
      </div>
      {children}
    </section>
  );
}
