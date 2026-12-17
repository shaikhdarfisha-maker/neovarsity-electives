"use client";

import { useMemo, useState } from "react";
import type { FormTrackingRow } from "@/lib/data/formTracking";

const SHIFTED_TRUE = new Set([
  "1",
  "true",
  "yes",
  "y",
  "done",
  "shifted",
  "complete",
  "completed",
]);

function shiftedLabel(v: string): string {
  if (!v) return "—";
  return SHIFTED_TRUE.has(v.toLowerCase()) ? "Yes" : v;
}

export default function FormTrackingTable({
  rows,
  statuses,
}: {
  rows: FormTrackingRow[];
  statuses: string[];
}) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (status !== "all" && r.status !== status) return false;
      if (q && !r.email.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rows, search, status]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <label className="block flex-1 min-w-[200px]">
          <span className="label">Search by email</span>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="type to filter…"
            className="input"
          />
        </label>
        <label className="block">
          <span className="label">Status</span>
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="input">
            <option value="all">all</option>
            {statuses.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
      </div>

      <p className="text-[12px] text-muted">{filtered.length.toLocaleString()} learner(s)</p>

      {filtered.length ? (
        <div className="overflow-x-auto rounded-card border border-border">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr>
                <th className="th">Email</th>
                <th className="th">Status</th>
                <th className="th">Sent</th>
                <th className="th">Reminders</th>
                <th className="th">Chose</th>
                <th className="th">Resolved batch</th>
                <th className="th">Shifted</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r) => (
                <tr key={r.email}>
                  <td className="td">
                    {r.email}
                    {r.reason ? (
                      <span className="block text-[11px] text-warning">⚠️ {r.reason}</span>
                    ) : null}
                  </td>
                  <td className="td whitespace-nowrap">{r.status}</td>
                  <td className="td whitespace-nowrap text-muted">{r.formSentDate || "—"}</td>
                  <td className="td whitespace-nowrap text-muted">
                    {r.reminderCount || "0"}
                    {r.lastReminderDate ? (
                      <span className="block text-[11px]">last {r.lastReminderDate}</span>
                    ) : null}
                  </td>
                  <td className="td">{r.chosenBucket || "—"}</td>
                  <td className="td">{r.resolvedBatch || "—"}</td>
                  <td className="td whitespace-nowrap">{shiftedLabel(r.shifted)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="card text-body text-secondary">No matching learners.</div>
      )}
    </div>
  );
}
