import "server-only";

import { createClient } from "@/lib/supabase/server";

/**
 * Month-wise history — read-only, Supabase only. Aggregates events that
 * already carry a date, grouped by calendar month ("YYYY-MM"):
 *
 *   - Forms sent      <- form_tracking.form_sent_date      (clean ISO dates)
 *   - Reminders sent  <- form_tracking.reminder_dates       (comma-joined ISO
 *                        history — every reminder ever sent to that learner,
 *                        not just the latest one)
 *   - Batches live    <- batch_modules.start_date           (free text, e.g.
 *                        "23 Sep 2026, Wed, 9:00 pm"; a batch's EARLIEST
 *                        parseable module start = its first class date)
 *   - Eligible        <- eligibility_runs + eligibility_log  (a SNAPSHOT, not
 *                        a continuous history — only months where a run was
 *                        actually recorded have a number; see eligibleNote)
 *
 * This is deliberately a separate page from Overview: Overview is a live "right
 * now" snapshot; this is historical, month-by-month. Nothing here is written —
 * sending, reminders, and batch scheduling all stay in the Python daily job.
 */

const PAGE = 1000;
type SupabaseClient = Awaited<ReturnType<typeof createClient>>;

async function fetchAll<T>(
  build: (c: SupabaseClient) => any,
  client: SupabaseClient,
): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; ; from += PAGE) {
    const { data, error } = await build(client).range(from, from + PAGE - 1);
    if (error) throw error;
    const batch = (data as T[]) ?? [];
    out.push(...batch);
    if (batch.length < PAGE) break;
  }
  return out;
}

/** "2026-09-02" -> "2026-09". Returns null if unparseable. */
function isoMonth(raw: string | null | undefined): string | null {
  const s = (raw ?? "").trim();
  if (!/^\d{4}-\d{2}-\d{2}/.test(s)) return null;
  return s.slice(0, 7);
}

/** Best-effort free-text date parse (e.g. "23 Sep 2026, Wed, 9:00 pm").
 * Mirrors lib/data/operations.ts's parseDate — same format, kept local since
 * it's a one-liner and that module isn't a shared export surface. */
function parseFreeDate(raw: string | null | undefined): Date | null {
  const s = (raw ?? "").trim();
  if (!s) return null;
  const head = s.split(",")[0].trim();
  const d = new Date(head);
  return Number.isFinite(d.getTime()) ? d : null;
}

function monthKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export type BatchLive = { batch_name: string; program: string; first_class: string };

export type MonthlyData = {
  month: string; // "YYYY-MM"
  formsSent: number;
  remindersSent: number;
  batchesLive: BatchLive[];
  eligible: { count: number; runId: string; processedAt: string } | null;
  eligibleNote: string | null; // set when no run was recorded in this month
};

/** Every month ("YYYY-MM") that has at least one dated event, newest first.
 * Drives the picker so it never offers an empty month. */
export async function listAvailableMonths(): Promise<string[]> {
  const supabase = await createClient();
  const months = new Set<string>();

  const tracking = await fetchAll<{ form_sent_date: string | null; reminder_dates: string | null }>(
    (c) => c.from("form_tracking").select("form_sent_date, reminder_dates"),
    supabase,
  );
  for (const r of tracking) {
    const m = isoMonth(r.form_sent_date);
    if (m) months.add(m);
    for (const d of (r.reminder_dates ?? "").split(",")) {
      const rm = isoMonth(d.trim());
      if (rm) months.add(rm);
    }
  }

  const mods = await fetchAll<{ start_date: string | null }>(
    (c) => c.from("batch_modules").select("start_date"),
    supabase,
  );
  for (const m of mods) {
    const d = parseFreeDate(m.start_date);
    if (d) months.add(monthKey(d));
  }

  const runs = await fetchAll<{ processed_at: string }>(
    (c) => c.from("eligibility_runs").select("processed_at"),
    supabase,
  );
  for (const r of runs) {
    const m = isoMonth(r.processed_at);
    if (m) months.add(m);
  }

  return [...months].sort().reverse();
}

export async function getMonthlyData(month: string): Promise<MonthlyData> {
  const supabase = await createClient();

  // --- Forms sent + reminders sent (form_tracking) ---
  const tracking = await fetchAll<{ form_sent_date: string | null; reminder_dates: string | null }>(
    (c) => c.from("form_tracking").select("form_sent_date, reminder_dates"),
    supabase,
  );
  let formsSent = 0;
  let remindersSent = 0;
  for (const r of tracking) {
    if (isoMonth(r.form_sent_date) === month) formsSent++;
    for (const d of (r.reminder_dates ?? "").split(",")) {
      if (isoMonth(d.trim()) === month) remindersSent++;
    }
  }

  // --- Batches whose first class falls in this month ---
  const [batches, mods] = await Promise.all([
    fetchAll<{ id: number; program: string; batch_name: string }>(
      (c) => c.from("batches").select("id, program, batch_name"),
      supabase,
    ),
    fetchAll<{ batch_id: number; start_date: string | null; sort_order: number | null }>(
      (c) => c.from("batch_modules").select("batch_id, start_date, sort_order"),
      supabase,
    ),
  ]);
  const firstClassByBatch = new Map<number, Date>();
  for (const m of mods) {
    const d = parseFreeDate(m.start_date);
    if (!d) continue;
    const seen = firstClassByBatch.get(m.batch_id);
    if (!seen || d.getTime() < seen.getTime()) firstClassByBatch.set(m.batch_id, d);
  }
  const batchesLive: BatchLive[] = [];
  for (const b of batches) {
    const d = firstClassByBatch.get(b.id);
    if (d && monthKey(d) === month) {
      batchesLive.push({
        batch_name: b.batch_name ?? "",
        program: b.program ?? "",
        first_class: d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }),
      });
    }
  }
  batchesLive.sort((a, b) => a.batch_name.localeCompare(b.batch_name));

  // --- Eligible: the eligibility snapshot recorded for this month, if any ---
  const runs = await fetchAll<{ run_id: string; processed_at: string; status_counts: string | null }>(
    (c) => c.from("eligibility_runs").select("run_id, processed_at, status_counts").order("processed_at", { ascending: false }),
    supabase,
  );
  const runInMonth = runs.find((r) => isoMonth(r.processed_at) === month);

  let eligible: MonthlyData["eligible"] = null;
  let eligibleNote: string | null = null;
  if (!runInMonth) {
    eligibleNote =
      "No eligibility snapshot was recorded in this month — the count below only exists for months where the daily job's eligibility run was logged.";
  } else {
    let count = 0;
    try {
      const counts = JSON.parse(runInMonth.status_counts ?? "{}") as Record<string, number>;
      count = Number(counts.ELIGIBLE ?? 0);
    } catch {
      count = 0;
    }
    eligible = { count, runId: runInMonth.run_id, processedAt: runInMonth.processed_at };
  }

  return { month, formsSent, remindersSent, batchesLive, eligible, eligibleNote };
}
