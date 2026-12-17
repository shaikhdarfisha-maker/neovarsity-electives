import { PageHeader } from "@/components/PageHeader";
import { StatCard, StatGrid } from "@/components/Stat";
import ReviewQueue from "@/components/ReviewQueue";
import { getReviewData } from "@/lib/data/review";

export const dynamic = "force-dynamic";

export default async function ReviewPage() {
  const { run, statusCounts, queue } = await getReviewData();

  return (
    <>
      <PageHeader
        title="Eligibility review"
        subtitle="Learners the latest eligibility run flagged for a manual look. Nothing here is acted on automatically."
      />

      {run ? (
        <div className="space-y-5">
          <p className="text-[12px] text-muted">
            Run <span className="font-medium text-secondary">{run.runId}</span>
            {run.processedAt ? ` · ${run.processedAt}` : ""}
          </p>

          <StatGrid>
            {statusCounts.map((s) => (
              <StatCard key={s.status} label={s.status} value={s.count} />
            ))}
          </StatGrid>

          <section>
            <h2 className="section-heading mb-2">
              Review queue{queue.length ? ` · ${queue.length}` : ""}
            </h2>
            <p className="mb-2 text-[12px] text-muted">
              Click a learner to see the evidence behind the decision.
            </p>
            <ReviewQueue rows={queue} />
          </section>
        </div>
      ) : (
        <div className="card">
          <div className="label mb-1">No eligibility log yet</div>
          <p className="text-body text-secondary">
            Nothing to review until the daily job records a run to Supabase. Run{" "}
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
