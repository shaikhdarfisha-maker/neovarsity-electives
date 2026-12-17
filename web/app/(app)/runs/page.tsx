import { PageHeader } from "@/components/PageHeader";
import { getRuns, type Run } from "@/lib/data/runs";

export const dynamic = "force-dynamic";

export default async function RunsPage() {
  const runs = await getRuns();

  return (
    <>
      <PageHeader
        title="Run history"
        subtitle="Every recorded eligibility run — engine, data freshness, and outcome."
      />

      {runs.length ? (
        <div className="overflow-x-auto rounded-card border border-border">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr>
                <th className="th">When</th>
                <th className="th">Engine</th>
                <th className="th">Power BI export</th>
                <th className="th">Total</th>
                <th className="th">Needs review</th>
                <th className="th">Breakdown</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.runId}>
                  <td className="td whitespace-nowrap">
                    {r.processedAt || "—"}
                    <span className="block text-[11px] text-muted">{r.runId}</span>
                  </td>
                  <td className="td whitespace-nowrap">{r.engine ? r.engine.toUpperCase() : "—"}</td>
                  <td className="td">
                    {r.exportFile || "—"}
                    {r.exportAt ? (
                      <span className="block text-[11px] text-muted">
                        {r.exportAt}
                        {ageLabel(r.exportAt) ? ` · ${ageLabel(r.exportAt)}` : ""}
                      </span>
                    ) : null}
                  </td>
                  <td className="td tabular-nums">{r.total.toLocaleString()}</td>
                  <td className="td tabular-nums">
                    {r.needsReview > 0 ? (
                      <span className="font-medium text-warning">{r.needsReview.toLocaleString()}</span>
                    ) : (
                      r.needsReview.toLocaleString()
                    )}
                  </td>
                  <td className="td">
                    <Breakdown run={r} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="card">
          <div className="label mb-1">No runs recorded yet</div>
          <p className="text-body text-secondary">
            Runs appear here once the daily job records one to Supabase. Run{" "}
            <code className="rounded bg-canvas px-1 py-0.5 text-[12px]">
              scripts/eligibility_log_run.py --write
            </code>{" "}
            to create one.
          </p>
        </div>
      )}
    </>
  );
}

function Breakdown({ run }: { run: Run }) {
  if (!run.statusCounts.length) return <span className="text-muted">—</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {run.statusCounts.map((s) => (
        <span
          key={s.status}
          className="whitespace-nowrap rounded-full border border-border bg-canvas px-2 py-0.5 text-[11px] text-secondary"
        >
          {s.status} {s.count.toLocaleString()}
        </span>
      ))}
    </div>
  );
}

/** Human "N days/hours ago" from a "YYYY-MM-DD HH:MM:SS" local timestamp. */
function ageLabel(ts: string): string | undefined {
  const parsed = new Date(ts.replace(" ", "T"));
  const ms = parsed.getTime();
  if (!Number.isFinite(ms)) return undefined;
  const mins = Math.max(0, Math.round((Date.now() - ms) / 60000));
  if (mins < 60) return mins <= 1 ? "just now" : `${mins} minutes ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? "" : "s"} ago`;
}
