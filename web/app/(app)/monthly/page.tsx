import { PageHeader } from "@/components/PageHeader";
import { StatCard, StatGrid } from "@/components/Stat";
import MonthPicker from "@/components/MonthPicker";
import { getMonthlyData, listAvailableMonths } from "@/lib/data/monthly";
import { monthLabel } from "@/lib/monthly/format";

export const dynamic = "force-dynamic";

const PROGRAM_LABELS: Record<string, string> = {
  academy: "Academy",
  dsml: "DSML",
};

export default async function MonthlyPage({
  searchParams,
}: {
  searchParams: Promise<{ month?: string }>;
}) {
  const months = await listAvailableMonths();
  const { month: requested } = await searchParams;
  const month = requested && months.includes(requested) ? requested : months[0];

  if (!month) {
    return (
      <>
        <PageHeader title="Monthly" subtitle="Month-by-month history of the elective pipeline." />
        <div className="card text-body text-secondary">
          No dated activity recorded yet — nothing to show by month.
        </div>
      </>
    );
  }

  const data = await getMonthlyData(month);

  return (
    <>
      <PageHeader
        title="Monthly"
        subtitle="Month-by-month history: forms sent, reminders sent, batches that went live, and the eligibility snapshot for that month."
      />

      <div className="space-y-5">
        <MonthPicker months={months} selected={month} />

        <StatGrid>
          <StatCard
            label="Forms sent"
            value={data.formsSent}
            help={`Invites sent in ${monthLabel(month)}`}
          />
          <StatCard
            label="Reminders sent"
            value={data.remindersSent}
            help={`Reminder emails sent in ${monthLabel(month)}`}
          />
          <StatCard
            label="Batches went live"
            value={data.batchesLive.length}
            help="By first class date, this month"
          />
          <StatCard
            label="Eligible"
            value={data.eligible ? data.eligible.count : "—"}
            help={
              data.eligible
                ? `Snapshot from run recorded ${data.eligible.processedAt}`
                : "No snapshot recorded this month"
            }
          />
        </StatGrid>

        {data.eligibleNote ? (
          <div className="rounded-card border border-warning/40 bg-warning/5 p-3 text-[12.5px] text-secondary">
            {data.eligibleNote}
          </div>
        ) : null}

        <section>
          <h2 className="section-heading mb-2">
            Batches that went live in {monthLabel(month)} ({data.batchesLive.length})
          </h2>
          {data.batchesLive.length ? (
            <div className="overflow-x-auto rounded-card border border-border">
              <table className="w-full border-collapse">
                <thead>
                  <tr>
                    <th className="th">Batch name</th>
                    <th className="th">Program</th>
                    <th className="th">First class</th>
                  </tr>
                </thead>
                <tbody>
                  {data.batchesLive.map((b, i) => (
                    <tr key={i}>
                      <td className="td font-medium">{b.batch_name || "(no name)"}</td>
                      <td className="td">{PROGRAM_LABELS[b.program] ?? b.program}</td>
                      <td className="td">{b.first_class}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="card text-body text-secondary">
              No batch's first class falls in {monthLabel(month)}.
            </div>
          )}
        </section>
      </div>
    </>
  );
}
