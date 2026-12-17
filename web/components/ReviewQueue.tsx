"use client";

import { useState } from "react";
import type { ReviewRow } from "@/lib/data/review";

const PROGRAM_LABELS: Record<string, string> = {
  academy: "Academy",
  dsml: "DSML",
};

export default function ReviewQueue({ rows }: { rows: ReviewRow[] }) {
  const [open, setOpen] = useState<string | null>(null);

  if (rows.length === 0) {
    return (
      <div className="card text-body text-secondary">
        Nobody needs review in the latest run. 🎉
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-card border border-border">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr>
            <th className="th w-8" aria-label="expand" />
            <th className="th">Learner email</th>
            <th className="th">Program</th>
            <th className="th">Curriculum</th>
            <th className="th">Why it needs review</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const isOpen = open === r.email;
            return (
              <FragmentRow
                key={r.email}
                row={r}
                isOpen={isOpen}
                onToggle={() => setOpen(isOpen ? null : r.email)}
              />
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function FragmentRow({
  row,
  isOpen,
  onToggle,
}: {
  row: ReviewRow;
  isOpen: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr
        className="cursor-pointer hover:bg-canvas"
        onClick={onToggle}
        aria-expanded={isOpen}
      >
        <td className="td text-muted">{isOpen ? "▾" : "▸"}</td>
        <td className="td">{row.email}</td>
        <td className="td">{PROGRAM_LABELS[row.program] ?? row.program ?? "—"}</td>
        <td className="td">{row.curriculumVersion || "—"}</td>
        <td className="td text-secondary">{row.reason || "—"}</td>
      </tr>
      {isOpen ? (
        <tr>
          <td className="td" />
          <td className="td" colSpan={4}>
            <dl className="mb-3 grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-[12px]">
              <Meta label="Track" value={row.track} />
              <Meta label="Allowed buckets" value={row.allowedBuckets} />
              <Meta label="Form trigger" value={row.formTrigger} />
            </dl>
            <div className="label mb-1">Evidence</div>
            <pre className="max-h-[360px] overflow-auto rounded-md border border-border bg-canvas p-3 text-[12px] leading-relaxed text-ink">
              {formatEvidence(row.evidence)}
            </pre>
          </td>
        </tr>
      ) : null}
    </>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className="text-ink">{value || "—"}</dd>
    </>
  );
}

function formatEvidence(evidence: unknown): string {
  if (evidence == null) return "No evidence recorded.";
  if (typeof evidence === "string") return evidence;
  try {
    return JSON.stringify(evidence, null, 2);
  } catch {
    return String(evidence);
  }
}
