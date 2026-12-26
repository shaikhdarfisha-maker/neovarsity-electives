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

/** Selected filter values per dimension. Empty/absent array = no restriction
 * on that dimension. Values are the raw eligibility_log strings (program:
 * "academy"/"dsml", track: "Beg"/"Intermediate"/"Advanced"/"Int/Adv",
 * curriculum: "2.0"/"3.0"/"UNDETERMINED"/"" for not-applicable). */
export type OverviewFilters = {
  programs?: string[];
  tracks?: string[];
  curricula?: string[];
};

export type ValueCount = { value: string; count: number };

/** Every distinct value each filter dimension can take, from the latest run's
 * full eligibility_log (not just ELIGIBLE rows) — drives the Filter panel's
 * checkbox lists. Counts are UNFILTERED, so the panel never shrinks as you
 * narrow down (a filter dimension's own options stay stable while you filter
 * on other dimensions). */
export type FilterOptions = {
  programs: ValueCount[];
  tracks: ValueCount[];
  curricula: ValueCount[];
};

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
  // Operational funnel from Form Tracking status.
  funnel: {
    formNeeded: number; // still to send (= formNeededTotal)
    sent: number; // has a form_sent_date
    responded: number; // replied (responded / pending_shift / shifted / completed)
    choseDefault: number; // replied, default bucket, no move needed
    needsMove: number; // replied, different bucket, awaiting manual move (pending_shift)
    shifted: number; // already moved
  };
  statusCounts: { status: string; count: number }[];
  tracking: { tracked: number; open: number; remindedOnce: number };
  // Reminder pipeline (cadence: 1 reminder on day 5, close end of day 7).
  reminders: {
    awaitingInWindow: number; // sent, no response, still inside the 7-day window
    reminded: number; // got the reminder (reminder_count >= 1)
    closedNoResponse: number; // window elapsed, no response, kept default
  };
};

const WINDOW_DAYS = 7;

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

/** Distinct filter values (program/track/curriculum) for the latest run, with
 * unfiltered counts, to populate the Filter panel. Empty arrays if no run. */
export async function getFilterOptions(): Promise<FilterOptions> {
  const empty: FilterOptions = { programs: [], tracks: [], curricula: [] };
  try {
    const supabase = await createClient();
    const run = await getLatestRunMeta();
    if (!run?.run_id) return empty;

    const rows = await fetchAll<{
      program: string | null;
      track: string | null;
      curriculum_version: string | null;
    }>(
      (c) =>
        c.from("eligibility_log").select("program, track, curriculum_version").eq("run_id", run.run_id),
      supabase,
    );

    const tally = (pick: (r: (typeof rows)[number]) => string | null): ValueCount[] => {
      const counts = new Map<string, number>();
      for (const r of rows) {
        const v = (pick(r) ?? "").trim();
        counts.set(v, (counts.get(v) ?? 0) + 1);
      }
      return [...counts.entries()]
        .map(([value, count]) => ({ value, count }))
        .sort((a, b) => b.count - a.count);
    };

    return {
      programs: tally((r) => r.program),
      tracks: tally((r) => r.track),
      curricula: tally((r) => r.curriculum_version),
    };
  } catch {
    return empty;
  }
}

/** Everything the Overview screen needs, degrading to empty state on any gap.
 * `filters` scopes the eligible-learner breakdown AND the Form Tracking
 * funnel to the matching email set — see the filtering block below for why
 * the funnel is untouched when no filter is active. */
export async function getOverviewData(filters?: OverviewFilters): Promise<OverviewData> {
  const empty: OverviewData = {
    run: null,
    eligibleTotal: 0,
    formNeeded: [],
    formNeededTotal: 0,
    noFormNeeded: [],
    noFormNeededTotal: 0,
    funnel: { formNeeded: 0, sent: 0, responded: 0, choseDefault: 0, needsMove: 0, shifted: 0 },
    statusCounts: [],
    tracking: { tracked: 0, open: 0, remindedOnce: 0 },
    reminders: { awaitingInWindow: 0, reminded: 0, closedNoResponse: 0 },
  };

  try {
    const supabase = await createClient();
    const run = await getLatestRunMeta();

    const [tracking, logRows] = await Promise.all([
      fetchAll<{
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
      ),
      run?.run_id
        ? fetchAll<{
            email: string;
            program: string | null;
            track: string | null;
            curriculum_version: string | null;
            status: string | null;
            form_trigger: string | null;
          }>(
            (c) =>
              c
                .from("eligibility_log")
                .select("email, program, track, curriculum_version, status, form_trigger")
                .eq("run_id", run.run_id),
            supabase,
          )
        : Promise.resolve([]),
    ]);

    // Apply the Program / Track / Curriculum filters to the run's rows (OR
    // within a dimension, AND across dimensions; an empty/absent dimension
    // imposes no restriction). This is the one place filtering happens — every
    // number below derives from filteredRows / filteredEmails.
    const want = (list: string[] | undefined) =>
      list && list.length ? new Set(list) : null;
    const wantPrograms = want(filters?.programs);
    const wantTracks = want(filters?.tracks);
    const wantCurricula = want(filters?.curricula);
    const filterActive = !!(wantPrograms || wantTracks || wantCurricula);

    const filteredRows = logRows.filter(
      (r) =>
        (!wantPrograms || wantPrograms.has((r.program ?? "").trim())) &&
        (!wantTracks || wantTracks.has((r.track ?? "").trim())) &&
        (!wantCurricula || wantCurricula.has((r.curriculum_version ?? "").trim())),
    );
    const filteredEmails = new Set(filteredRows.map((r) => norm(r.email)));

    // Form Tracking has no program/track/curriculum of its own — scope it to
    // the filtered run's emails ONLY when a filter is active, so unfiltered
    // behaviour (today's numbers) is byte-for-byte unchanged.
    const trackingScoped = filterActive
      ? tracking.filter((t) => filteredEmails.has(norm(t.email)))
      : tracking;

    // A learner needs NO (further) form if the operators have closed them out
    // (a terminal status like no_change / closed / shifted — e.g. "already
    // completed the default electives") OR they've already been sent one.
    const noForm = new Set<string>(); // emails already handled
    let open = 0;
    let remindedOnce = 0;
    let sent = 0;
    let awaitingInWindow = 0;
    let closedNoResponse = 0;
    const byStatus: Record<string, number> = {};
    for (const t of trackingScoped) {
      const email = norm(t.email);
      const st = (t.status ?? "").trim().toLowerCase();
      byStatus[st] = (byStatus[st] ?? 0) + 1;
      const hasSent = nonEmpty(t.form_sent_date);
      if (hasSent) sent += 1;
      const terminal = TERMINAL_STATUSES.has(st);
      if (terminal || hasSent) noForm.add(email);
      if (st === "open") open += 1;
      if (remindedAtLeastOnce(t.reminder_count, t.last_reminder_date)) remindedOnce += 1;
      if (st === "closed") closedNoResponse += 1;
      // Awaiting = sent, still "open" (no response), inside the 7-day window.
      if (hasSent && st === "open") {
        const day = daysSince(t.form_sent_date);
        if (day !== null && day >= 0 && day < WINDOW_DAYS) awaitingInWindow += 1;
      }
    }

    // Split the (filtered) ELIGIBLE learners into "form needed" (still to send)
    // vs "no form needed" (already handled), by program.
    const formNeededByProgram = new Map<string, number>();
    const noFormByProgram = new Map<string, number>();
    let eligibleTotal = 0;
    let formNeededTotal = 0;
    let noFormNeededTotal = 0;
    for (const row of filteredRows) {
      if ((row.status ?? "").trim().toUpperCase() !== "ELIGIBLE") continue;
      const program = (row.program || "unknown").toLowerCase();
      eligibleTotal += 1;
      // No form if the engine already decided so (ALREADY_COMPLETED — the
      // curriculum-aware default-bucket rule), or the learner was already sent
      // one / closed out in Form Tracking.
      const engineNoForm =
        (row.form_trigger ?? "").trim().toUpperCase() === "ALREADY_COMPLETED";
      if (engineNoForm || noForm.has(norm(row.email))) {
        noFormByProgram.set(program, (noFormByProgram.get(program) ?? 0) + 1);
        noFormNeededTotal += 1;
      } else {
        formNeededByProgram.set(program, (formNeededByProgram.get(program) ?? 0) + 1);
        formNeededTotal += 1;
      }
    }
    const toSorted = (m: Map<string, number>): ProgramCount[] =>
      [...m.entries()]
        .map(([program, count]) => ({ program, count }))
        .sort((a, b) => b.count - a.count);

    // Tallied from filteredRows rather than run.status_counts (which is
    // precomputed, unfiltered JSON) — verified identical to run.status_counts
    // when no filter is active, and the only way to get a filtered breakdown.
    const statusTally = new Map<string, number>();
    for (const row of filteredRows) {
      const st = (row.status ?? "").trim();
      if (st) statusTally.set(st, (statusTally.get(st) ?? 0) + 1);
    }
    const statusCounts = [...statusTally.entries()]
      .map(([status, count]) => ({ status, count }))
      .sort((a, b) => b.count - a.count);

    const s = (k: string) => byStatus[k] ?? 0;
    const funnel = {
      formNeeded: formNeededTotal,
      sent,
      responded: s("responded") + s("pending_shift") + s("shifted") + s("completed"),
      choseDefault: s("responded") + s("completed"),
      needsMove: s("pending_shift"),
      shifted: s("shifted"),
    };

    return {
      run,
      eligibleTotal,
      formNeeded: toSorted(formNeededByProgram),
      formNeededTotal,
      noFormNeeded: toSorted(noFormByProgram),
      noFormNeededTotal,
      funnel,
      statusCounts,
      tracking: { tracked: trackingScoped.length, open, remindedOnce },
      reminders: { awaitingInWindow, reminded: remindedOnce, closedNoResponse },
    };
  } catch {
    return empty;
  }
}

/** Whole days between a "YYYY-MM-DD…" date string and today, or null. */
function daysSince(dateStr: string | null | undefined): number | null {
  if (!dateStr) return null;
  const d = new Date(String(dateStr).trim().slice(0, 10));
  const ms = d.getTime();
  if (!Number.isFinite(ms)) return null;
  return Math.floor((Date.now() - ms) / 86400000);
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
