import { PageHeader } from "@/components/PageHeader";
import { StatCard, StatGrid } from "@/components/Stat";
import { getOperationsData, type ShiftRow } from "@/lib/data/operations";

export const dynamic = "force-dynamic";

const PROGRAM_LABELS: Record<string, string> = {
  academy: "Academy",
  dsml: "DSML",
};

const URGENCY: Record<ShiftRow["urgency"], { dot: string; label: string }> = {
  overdue: { dot: "🔴", label: "due ≤7 days" },
  soon: { dot: "🟠", label: "due ≤14 days" },
  later: { dot: "🟢", label: "later" },
  tba: { dot: "⚪", label: "to be announced" },
};

export default async function OperationsPage() {
  const { toShift, needsAttention, summary } = await getOperationsData();

  return (
    <>
      <PageHeader
        title="Operations"
        subtitle="Responders awaiting a manual move, from the latest Form Tracking state."
      />

      <div className="space-y-5">
        <StatGrid>
          <StatCard label="Learners tracked" value={summary.tracked} />
          <StatCard
            label="To shift"
            value={summary.pendingShift}
            help="Responded and awaiting a manual move"
          />
          <StatCard label="Shift done" value={summary.shiftedDone} />
          <StatCard
            label="Flagged with a reason"
            value={summary.withReason}
            help="Not yet shifted, with a note why"
          />
        </StatGrid>

        <section>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="section-heading">Responders to move — who → which batch → by when</h2>
            {toShift.length > 0 ? (
              <a href="/operations/export" className="btn btn-primary" download>
                ⬇️ Download TO SHIFT CSV
              </a>
            ) : null}
          </div>
          <p className="mb-2 text-[12px] text-muted">
            Each learner responded; move them to the batch shown, before the
            move-before date (that batch&apos;s first class). Urgency: 🔴 ≤7 days ·
            🟠 ≤14 days · 🟢 later · ⚪ to be announced.
          </p>
          <ShiftTable rows={toShift} emptyNote="Nothing to move right now. 🎉" />
        </section>

        <section>
          <h2 className="section-heading mb-2">Needs attention — couldn&apos;t be placed</h2>
          <p className="mb-2 text-[12px] text-muted">
            Responded and awaiting a move, but no target batch is resolved yet —
            these need a human to pick a batch.
          </p>
          <ShiftTable
            rows={needsAttention}
            emptyNote="Nothing needs attention right now. 🎉"
            hideBatch
          />
        </section>

        <p className="text-[12px] text-muted">
          This screen is read-only. Sending invites/reminders and marking shifts
          stay in the Python daily job — this app never sends email.
        </p>
      </div>
    </>
  );
}

function ShiftTable({
  rows,
  emptyNote,
  hideBatch,
}: {
  rows: ShiftRow[];
  emptyNote: string;
  hideBatch?: boolean;
}) {
  if (rows.length === 0) {
    return <div className="card text-body text-secondary">{emptyNote}</div>;
  }
  return (
    <div className="overflow-x-auto rounded-card border border-border">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr>
            <th className="th">Learner email</th>
            <th className="th">Program</th>
            <th className="th">Chose bucket</th>
            {hideBatch ? null : <th className="th">Move to batch</th>}
            {hideBatch ? null : <th className="th">Move before</th>}
            <th className="th">Reason</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.email}>
              <td className="td">{r.email}</td>
              <td className="td">{PROGRAM_LABELS[r.program] ?? r.program ?? "—"}</td>
              <td className="td">{r.chosenBucket || "—"}</td>
              {hideBatch ? null : <td className="td">{r.resolvedBatch || "—"}</td>}
              {hideBatch ? null : (
                <td className="td whitespace-nowrap">
                  <span title={URGENCY[r.urgency].label}>{URGENCY[r.urgency].dot}</span>{" "}
                  {r.moveBefore || "TBA"}
                </td>
              )}
              <td className="td text-muted">{r.reason || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
