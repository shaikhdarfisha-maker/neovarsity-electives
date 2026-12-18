import Link from "next/link";
import { PageHeader } from "@/components/PageHeader";
import { StatCard, StatGrid } from "@/components/Stat";
import { getOverviewData } from "@/lib/data/overview";

// Always read fresh from Supabase; never serve a stale cached render.
export const dynamic = "force-dynamic";

const PROGRAM_LABELS: Record<string, string> = {
  academy: "Academy",
  dsml: "DSML",
};

export default async function OverviewPage() {
  const {
    run,
    eligible,
    eligibleTotal,
    notReceived,
    notReceivedTotal,
    statusCounts,
    tracking,
  } = await getOverviewData();

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Pipeline health from the latest recorded eligibility run."
      />

      {run ? (
        <div className="space-y-5">
          {run.needs_review > 0 ? (
            <Link
              href="/review"
              className="block rounded-card border border-warning/40 bg-warning/5 p-4 hover:bg-warning/10"
            >
              <span className="font-semibold text-warning">
                {run.needs_review.toLocaleString()} learner
                {run.needs_review === 1 ? "" : "s"} need a manual look
              </span>
              <span className="ml-1 text-body text-secondary">
                in the latest run — open the review queue →
              </span>
            </Link>
          ) : null}

          <section>
            <h2 className="section-heading mb-2">✅ Eligible to get the form</h2>
            <StatGrid>
              <StatCard label="Total eligible" value={eligibleTotal} />
              {eligible.map((r) => (
                <StatCard
                  key={r.program}
                  label={PROGRAM_LABELS[r.program] ?? r.program}
                  value={r.count}
                />
              ))}
            </StatGrid>
            <p className="mt-1.5 text-[12px] text-muted">
              Learners the latest run marks eligible for the elective form.
            </p>
          </section>

          <section>
            <h2 className="section-heading mb-2">📨 Not received yet</h2>
            {eligibleTotal > 0 && notReceivedTotal === 0 ? (
              <div className="card text-body text-secondary">
                Everyone eligible has already been sent the form. 🎉
              </div>
            ) : (
              <StatGrid>
                <StatCard label="Total yet to receive" value={notReceivedTotal} />
                {notReceived.map((r) => (
                  <StatCard
                    key={r.program}
                    label={PROGRAM_LABELS[r.program] ?? r.program}
                    value={r.count}
                  />
                ))}
              </StatGrid>
            )}
            <p className="mt-1.5 text-[12px] text-muted">
              Eligible learners who haven&apos;t been sent the form yet (no form-sent
              date in Form Tracking).
            </p>
          </section>

          <section>
            <h2 className="section-heading mb-2">Latest run</h2>
            <StatGrid>
              {statusCounts.map((s) => (
                <StatCard key={s.status} label={s.status} value={s.count} />
              ))}
            </StatGrid>
          </section>

          <section>
            <h2 className="section-heading mb-2">Form tracking</h2>
            <StatGrid>
              <StatCard label="Learners tracked" value={tracking.tracked} />
              <StatCard
                label="Open"
                value={tracking.open}
                help="Still inside the invite / reminder window"
              />
              <StatCard
                label="Reminded at least once"
                value={tracking.remindedOnce}
              />
            </StatGrid>
          </section>

          <EngineStrip run={run} />
        </div>
      ) : (
        <div className="card">
          <div className="label mb-1">No run recorded yet</div>
          <p className="text-body text-secondary">
            Nothing to show until the daily job records an eligibility run to
            Supabase. Run{" "}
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

function EngineStrip({ run }: { run: { engine: string; export_file: string | null; export_at: string | null; processed_at: string } }) {
  return (
    <section>
      <h2 className="section-heading mb-2">Engine &amp; data freshness</h2>
      <div className="card grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StripItem
          label="Eligibility engine"
          value={run.engine ? run.engine.toUpperCase() : "—"}
          sub={run.engine === "v2" ? "Power BI dual-module-mapping" : undefined}
        />
        <StripItem
          label="Power BI export"
          value={run.export_file || "—"}
          sub={ageLabel(run.export_at)}
        />
        <StripItem
          label="Run recorded"
          value={run.processed_at || "—"}
          sub={ageLabel(run.processed_at)}
        />
      </div>
    </section>
  );
}

function StripItem({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div>
      <div className="label mb-0.5">{label}</div>
      <div className="text-body font-medium text-ink break-words">{value}</div>
      {sub ? <div className="text-[12px] text-muted">{sub}</div> : null}
    </div>
  );
}

/** Human "N days/hours ago" from a "YYYY-MM-DD HH:MM:SS" local timestamp. */
function ageLabel(ts: string | null | undefined): string | undefined {
  if (!ts) return undefined;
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
