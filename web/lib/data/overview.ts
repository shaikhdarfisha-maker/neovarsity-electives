import { createClient } from "@/lib/supabase/server";

/**
 * Overview data — read-only, Supabase only, sourced entirely from what the
 * Python daily job persists. This reflects the LAST RECORDED RUN (a snapshot),
 * not a live recompute; the Streamlit dashboard recomputes live, the web app
 * deliberately does not (it never runs Python). The UI labels the snapshot time
 * so it is never mistaken for live.
 *
 * Sources:
 *   - eligibility_runs  — one row per run: engine, Power BI export age, status
 *                         counts (written by modules/eligibility_log.record_run)
 *   - eligibility_log   — one row per learner per run (program-wise rollout)
 *   - form_tracking     — who has already been invited / reminded
 */

export type RunMeta = {
  run_id: string;
  processed_at: string;
  engine: string;
  export_file: string | null;
  export_at: string | null;
  total: number;
  needs_review: number;
  status_counts: Record<string, number>;
};

export type ProgramCount = { program: string; count: number };

export type OverviewData = {
  run: RunMeta | null;
  eligibleTotal: number;
  // Of the eligible, who still needs the form sent (not sent AND not marked
  // done/no-form in Form Tracking).
  formNeeded: ProgramCount[];
  formNeededTotal: number;
  // Eligible but already sent a form, or marked done/no_change by the operators.
  noFormNeeded: ProgramCount[];
  noFormNeededTotal: number;
  statusCounts: { status: string; count: number }[];
  tracking: { tracked: number; open: number; remindedOnce: number };
};

type SupabaseClient = Awaited<ReturnType<typeof createClient>>;

const PAGE = 1000;

/** Fetch every row of a select, paging past Supabase's per-request row cap. */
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

/** The most recent run's metadata row, or null if nothing has been recorded. */
export async function getLatestRunMeta(): Promise<RunMeta | null> {
  try {
    const supabase = await createClient();
    const { data, error } = await supabase
      .from("eligibility_runs")
      .select("*")
      .order("processed_at", { ascending: false })
      .limit(1)
      .maybeSingle();
    if (error || !data) return null;
    return normaliseRun(data);
  } catch {
    return null;
  }
}

function normaliseRun(row: any): RunMeta {
  let counts: Record<string, number> = {};
  try {
    counts = row.status_counts ? JSON.parse(row.status_counts) : {};
  } catch {
    counts = {};
  }
  return {
    run_id: String(row.run_id ?? ""),
    processed_at: String(row.processed_at ?? ""),
    engine: String(row.engine ?? ""),
    export_file: row.export_file || null,
    export_at: row.export_at || null,
    total: Number(row.total ?? 0),
    needs_review: Number(row.needs_review ?? 0),
    status_counts: counts,
  };
}

/** Everything the Overview screen needs, degrading to empty state on any gap. */
export async function getOverviewData(): Promise<OverviewData> {
  const empty: OverviewData = {
    run: null,
    eligibleTotal: 0,
    formNeeded: [],
    formNeededTotal: 0,
    noFormNeeded: [],
    noFormNeededTotal: 0,
    statusCounts: [],
    tracking: { tracked: 0, open: 0, remindedOnce: 0 },
  };

  try {
    const supabase = await createClient();
    const run = await getLatestRunMeta();

    const tracking = await fetchAll<{
      email: string;
      status: string | null;
      form_sent_date: string | null;
      reminder_count: string | null;
      last_reminder_date: string | null;
    }>(
      (c) =>
        c
          .from("form_tracking")
          .select("email, status, form_sent_date, reminder_count, last_reminder_date"),
      supabase,
    );

    // A learner needs NO (further) form if the operators have closed them out
    // (a terminal status like no_change / closed / shifted — e.g. "already
    // completed the default electives") OR they've already been sent one.
    const noForm = new Set<string>(); // emails already handled
    let open = 0;
    let remindedOnce = 0;
    for (const t of tracking) {
      const email = norm(t.email);
      const terminal = TERMINAL_STATUSES.has((t.status ?? "").trim().toLowerCase());
      if (terminal || nonEmpty(t.form_sent_date)) noForm.add(email);
      if ((t.status ?? "").toLowerCase() === "open") open += 1;
      if (remindedAtLeastOnce(t.reminder_count, t.last_reminder_date)) remindedOnce += 1;
    }

    // Split the latest run's ELIGIBLE learners into "form needed" (still to send)
    // vs "no form needed" (already handled), by program.
    const formNeededByProgram = new Map<string, number>();
    const noFormByProgram = new Map<string, number>();
    let eligibleTotal = 0;
    let formNeededTotal = 0;
    let noFormNeededTotal = 0;
    if (run?.run_id) {
      const eligibleRows = await fetchAll<{ email: string; program: string | null }>(
        (c) =>
          c
            .from("eligibility_log")
            .select("email, program")
            .eq("run_id", run.run_id)
            .eq("status", "ELIGIBLE"),
        supabase,
      );
      for (const row of eligibleRows) {
        const program = (row.program || "unknown").toLowerCase();
        eligibleTotal += 1;
        if (noForm.has(norm(row.email))) {
          noFormByProgram.set(program, (noFormByProgram.get(program) ?? 0) + 1);
          noFormNeededTotal += 1;
        } else {
          formNeededByProgram.set(program, (formNeededByProgram.get(program) ?? 0) + 1);
          formNeededTotal += 1;
        }
      }
    }
    const toSorted = (m: Map<string, number>): ProgramCount[] =>
      [...m.entries()]
        .map(([program, count]) => ({ program, count }))
        .sort((a, b) => b.count - a.count);

    const statusCounts = run
      ? Object.entries(run.status_counts)
          .map(([status, count]) => ({ status, count }))
          .sort((a, b) => b.count - a.count)
      : [];

    return {
      run,
      eligibleTotal,
      formNeeded: toSorted(formNeededByProgram),
      formNeededTotal,
      noFormNeeded: toSorted(noFormByProgram),
      noFormNeededTotal,
      statusCounts,
      tracking: { tracked: tracking.length, open, remindedOnce },
    };
  } catch {
    return empty;
  }
}

// Form Tracking statuses that mean "done — no form to send" (mirrors the Python
// scheduler's TERMINAL_STATUSES). no_change = operator marked already-complete.
const TERMINAL_STATUSES = new Set([
  "done",
  "closed",
  "complete",
  "completed",
  "shifted",
  "no_change",
]);

function norm(email: string): string {
  return (email ?? "").trim().toLowerCase();
}

function nonEmpty(v: string | null | undefined): boolean {
  return !!v && String(v).trim() !== "";
}

/** Matches the Python side: a reminder_count > 0 OR any last_reminder_date. */
function remindedAtLeastOnce(
  reminderCount: string | null,
  lastReminderDate: string | null,
): boolean {
  if (nonEmpty(lastReminderDate)) return true;
  const n = parseInt(String(reminderCount ?? "").trim(), 10);
  return Number.isFinite(n) && n > 0;
}
