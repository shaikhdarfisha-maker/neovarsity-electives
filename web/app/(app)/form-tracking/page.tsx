import { PageHeader } from "@/components/PageHeader";
import { StatCard, StatGrid } from "@/components/Stat";
import FormTrackingTable from "@/components/FormTrackingTable";
import { getFormTracking } from "@/lib/data/formTracking";

export const dynamic = "force-dynamic";

export default async function FormTrackingPage() {
  const { rows, statusCounts } = await getFormTracking();

  return (
    <>
      <PageHeader
        title="Form tracking"
        subtitle="Per-learner invite / reminder / shift state, from Form Tracking."
      />

      {rows.length ? (
        <div className="space-y-5">
          <StatGrid>
            <StatCard label="Learners tracked" value={rows.length} />
            {statusCounts.map((s) => (
              <StatCard key={s.status} label={s.status} value={s.count} />
            ))}
          </StatGrid>

          <FormTrackingTable rows={rows} statuses={statusCounts.map((s) => s.status)} />
        </div>
      ) : (
        <div className="card">
          <div className="label mb-1">Nothing tracked yet</div>
          <p className="text-body text-secondary">
            No rows in Form Tracking — either Supabase isn&apos;t configured yet, or
            the daily job hasn&apos;t sent any forms. This screen is read-only.
          </p>
        </div>
      )}
    </>
  );
}
