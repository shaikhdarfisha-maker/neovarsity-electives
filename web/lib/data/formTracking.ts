import { createClient } from "@/lib/supabase/server";

/**
 * Form Tracking data — read-only, Supabase only. One row per learner who was
 * sent the elective form, straight from the form_tracking table the daily job
 * maintains. This screen never writes (sending + shift write-back stay in the
 * Python job).
 */

export type FormTrackingRow = {
  email: string;
  status: string;
  formSentDate: string;
  lastReminderDate: string;
  reminderCount: string;
  chosenBucket: string;
  resolvedBatch: string;
  shifted: string;
  reason: string;
};

export type FormTrackingData = {
  rows: FormTrackingRow[];
  statusCounts: { status: string; count: number }[];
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

export async function getFormTracking(): Promise<FormTrackingData> {
  try {
    const supabase = await createClient();
    const raw = await fetchAll<Record<string, any>>(
      (c) =>
        c
          .from("form_tracking")
          .select(
            "email, status, form_sent_date, last_reminder_date, reminder_count, chosen_bucket, resolved_batch, shifted, shift_not_done_reason",
          )
          .order("form_sent_date", { ascending: false }),
      supabase,
    );

    const counts = new Map<string, number>();
    const rows: FormTrackingRow[] = raw.map((r) => {
      const status = (r.status ?? "").trim() || "open";
      counts.set(status, (counts.get(status) ?? 0) + 1);
      return {
        email: (r.email ?? "").trim(),
        status,
        formSentDate: (r.form_sent_date ?? "").trim(),
        lastReminderDate: (r.last_reminder_date ?? "").trim(),
        reminderCount: (r.reminder_count ?? "").trim(),
        chosenBucket: (r.chosen_bucket ?? "").trim(),
        resolvedBatch: (r.resolved_batch ?? "").trim(),
        shifted: (r.shifted ?? "").trim(),
        reason: (r.shift_not_done_reason ?? "").trim(),
      };
    });

    return {
      rows,
      statusCounts: [...counts.entries()]
        .map(([status, count]) => ({ status, count }))
        .sort((a, b) => b.count - a.count),
    };
  } catch {
    return { rows: [], statusCounts: [] };
  }
}
