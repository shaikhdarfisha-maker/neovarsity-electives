import { createClient } from "@/lib/supabase/server";

/**
 * Operations data — read-only, Supabase only, from what the Python daily job
 * persists in form_tracking (+ batches for the move-before date, learner_roster
 * for program). The daily job hands a responder off by setting their status to
 * "pending_shift" and writing resolved_batch; the operator then moves them and
 * the Form Responses "Shifted or not?" column (mirrored to form_tracking.status
 * = "shifted") takes them off this list. This screen reflects that persisted
 * state; it never sends email and does not write back (sending + the shift
 * write stay in the Python job / later phases).
 */

const PENDING_SHIFT = "pending_shift";

export type ShiftRow = {
  email: string;
  program: string;
  chosenBucket: string;
  resolvedBatch: string;
  moveBefore: string; // raw free-text date, or ""
  urgency: "overdue" | "soon" | "later" | "tba";
  reason: string; // shift_not_done_reason, or ""
};

export type OperationsData = {
  toShift: ShiftRow[]; // pending_shift WITH a resolved batch
  needsAttention: ShiftRow[]; // pending_shift with NO resolved batch
  summary: {
    tracked: number;
    pendingShift: number;
    shiftedDone: number;
    withReason: number;
  };
};

type SupabaseClient = Awaited<ReturnType<typeof createClient>>;

const PAGE = 1000;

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

export async function getOperationsData(): Promise<OperationsData> {
  const empty: OperationsData = {
    toShift: [],
    needsAttention: [],
    summary: { tracked: 0, pendingShift: 0, shiftedDone: 0, withReason: 0 },
  };

  try {
    const supabase = await createClient();

    const tracking = await fetchAll<{
      email: string;
      status: string | null;
      resolved_batch: string | null;
      chosen_bucket: string | null;
      shift_not_done_reason: string | null;
      shifted: string | null;
    }>(
      (c) =>
        c
          .from("form_tracking")
          .select(
            "email, status, resolved_batch, chosen_bucket, shift_not_done_reason, shifted",
          ),
      supabase,
    );

    const programByEmail = await buildProgramMap(supabase);
    const moveBeforeByBatch = await buildMoveBeforeMap(supabase);

    let pendingShift = 0;
    let shiftedDone = 0;
    let withReason = 0;
    const toShift: ShiftRow[] = [];
    const needsAttention: ShiftRow[] = [];

    for (const t of tracking) {
      const status = (t.status ?? "").toLowerCase();
      if (status === "shifted" || truthyShifted(t.shifted)) shiftedDone += 1;
      if (status !== PENDING_SHIFT || truthyShifted(t.shifted)) continue;

      pendingShift += 1;
      const reason = (t.shift_not_done_reason ?? "").trim();
      if (reason) withReason += 1;

      const batch = (t.resolved_batch ?? "").trim();
      const moveBefore = batch ? moveBeforeByBatch.get(batch.toLowerCase()) ?? "" : "";
      const row: ShiftRow = {
        email: norm(t.email),
        program: programByEmail.get(norm(t.email)) ?? "",
        chosenBucket: (t.chosen_bucket ?? "").trim(),
        resolvedBatch: batch,
        moveBefore,
        urgency: urgencyOf(moveBefore),
        reason,
      };
      (batch ? toShift : needsAttention).push(row);
    }

    toShift.sort((a, b) => urgencyRank(a.urgency) - urgencyRank(b.urgency));

    return {
      toShift,
      needsAttention,
      summary: {
        tracked: tracking.length,
        pendingShift,
        shiftedDone,
        withReason,
      },
    };
  } catch {
    return empty;
  }
}

/** Lower-cased email -> program, from the learner roster. */
async function buildProgramMap(
  supabase: SupabaseClient,
): Promise<Map<string, string>> {
  const map = new Map<string, string>();
  try {
    const rows = await fetchAll<{ email: string; program: string | null }>(
      (c) => c.from("learner_roster").select("email, program"),
      supabase,
    );
    for (const r of rows) {
      if (r.email) map.set(norm(r.email), (r.program ?? "").toLowerCase());
    }
  } catch {
    // roster may be empty / not yet synced — program just shows blank.
  }
  return map;
}

/**
 * Lower-cased batch_name -> move-before date (the batch's first class, i.e. the
 * start_date of its lowest-sort_order module), as the raw free-text string.
 */
async function buildMoveBeforeMap(
  supabase: SupabaseClient,
): Promise<Map<string, string>> {
  const map = new Map<string, string>();
  try {
    const batches = await fetchAll<{ id: number; batch_name: string | null }>(
      (c) => c.from("batches").select("id, batch_name"),
      supabase,
    );
    const nameById = new Map<number, string>();
    for (const b of batches) {
      if (b.batch_name) nameById.set(b.id, b.batch_name.trim().toLowerCase());
    }

    const mods = await fetchAll<{
      batch_id: number;
      start_date: string | null;
      sort_order: number | null;
    }>(
      (c) => c.from("batch_modules").select("batch_id, start_date, sort_order"),
      supabase,
    );
    const firstByBatch = new Map<number, { order: number; start: string }>();
    for (const m of mods) {
      const order = Number(m.sort_order ?? 0);
      const start = (m.start_date ?? "").trim();
      const seen = firstByBatch.get(m.batch_id);
      if (!seen || order < seen.order) {
        firstByBatch.set(m.batch_id, { order, start });
      }
    }
    for (const [batchId, { start }] of firstByBatch) {
      const name = nameById.get(batchId);
      if (name && start) map.set(name, start);
    }
  } catch {
    // batches not migrated yet — move-before just shows "to be announced".
  }
  return map;
}

/** Best-effort free-text date parse (e.g. "23 Sep 2026, Wed, 9:00 pm"). */
function parseDate(raw: string): Date | null {
  if (!raw) return null;
  const head = raw.split(",")[0].trim(); // "23 Sep 2026"
  const d = new Date(head);
  return Number.isFinite(d.getTime()) ? d : null;
}

function urgencyOf(moveBefore: string): ShiftRow["urgency"] {
  const d = parseDate(moveBefore);
  if (!d) return "tba";
  const days = Math.round((d.getTime() - Date.now()) / 86400000);
  if (days <= 7) return "overdue";
  if (days <= 14) return "soon";
  return "later";
}

function urgencyRank(u: ShiftRow["urgency"]): number {
  return { overdue: 0, soon: 1, later: 2, tba: 3 }[u];
}

function norm(email: string): string {
  return (email ?? "").trim().toLowerCase();
}

/** Mirrors the Python _truthy() on the Form Responses "Shifted or not?" value. */
function truthyShifted(v: string | null | undefined): boolean {
  return ["1", "true", "yes", "y", "done", "shifted", "complete", "completed"].includes(
    (v ?? "").trim().toLowerCase(),
  );
}
