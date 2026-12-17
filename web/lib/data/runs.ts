import { createClient } from "@/lib/supabase/server";

/**
 * Run history — read-only, Supabase only. One row per recorded eligibility run,
 * from the eligibility_runs table (written by modules/eligibility_log.record_run
 * on each `--write` of the daily job). Newest first.
 */

export type Run = {
  runId: string;
  processedAt: string;
  engine: string;
  exportFile: string;
  exportAt: string;
  total: number;
  needsReview: number;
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

export async function getRuns(): Promise<Run[]> {
  try {
    const supabase = await createClient();
    const rows = await fetchAll<Record<string, any>>(
      (c) =>
        c
          .from("eligibility_runs")
          .select("*")
          .order("processed_at", { ascending: false }),
      supabase,
    );
    return rows.map(normaliseRun);
  } catch {
    return [];
  }
}

function normaliseRun(row: any): Run {
  let counts: Record<string, number> = {};
  try {
    counts = row.status_counts ? JSON.parse(row.status_counts) : {};
  } catch {
    counts = {};
  }
  return {
    runId: String(row.run_id ?? ""),
    processedAt: String(row.processed_at ?? ""),
    engine: String(row.engine ?? ""),
    exportFile: row.export_file ?? "",
    exportAt: row.export_at ?? "",
    total: Number(row.total ?? 0),
    needsReview: Number(row.needs_review ?? 0),
    statusCounts: Object.entries(counts)
      .map(([status, count]) => ({ status, count: Number(count) }))
      .sort((a, b) => b.count - a.count),
  };
}
