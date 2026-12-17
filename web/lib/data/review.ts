import { createClient } from "@/lib/supabase/server";

/**
 * Eligibility review data — read-only, Supabase only. Mirrors the Streamlit
 * "Eligibility review queue": the latest run of the Power BI eligibility check,
 * the learners whose status is NEEDS_REVIEW, and the evidence JSON behind each
 * decision. Append-only log — nothing here is written or acted on automatically.
 */

export type ReviewRow = {
  email: string;
  program: string;
  track: string;
  curriculumVersion: string;
  reason: string;
  allowedBuckets: string;
  formTrigger: string;
  evidence: unknown; // parsed evidence_json, or the raw string if it won't parse
};

export type ReviewData = {
  run: { runId: string; processedAt: string } | null;
  statusCounts: { status: string; count: number }[];
  queue: ReviewRow[];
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

export async function getReviewData(): Promise<ReviewData> {
  const empty: ReviewData = { run: null, statusCounts: [], queue: [] };

  try {
    const supabase = await createClient();

    // Latest run id (matches Python's read_latest_run: newest processed_at).
    const { data: latest, error: latestErr } = await supabase
      .from("eligibility_log")
      .select("run_id, processed_at")
      .order("processed_at", { ascending: false })
      .limit(1)
      .maybeSingle();
    if (latestErr || !latest?.run_id) return empty;

    const rows = await fetchAll<{
      email: string;
      program: string | null;
      track: string | null;
      curriculum_version: string | null;
      status: string | null;
      reason: string | null;
      allowed_buckets: string | null;
      form_trigger: string | null;
      evidence_json: string | null;
    }>(
      (c) =>
        c
          .from("eligibility_log")
          .select(
            "email, program, track, curriculum_version, status, reason, allowed_buckets, form_trigger, evidence_json",
          )
          .eq("run_id", latest.run_id),
      supabase,
    );

    const counts = new Map<string, number>();
    const queue: ReviewRow[] = [];
    for (const r of rows) {
      const status = (r.status ?? "").trim() || "UNKNOWN";
      counts.set(status, (counts.get(status) ?? 0) + 1);
      if (status === "NEEDS_REVIEW") {
        queue.push({
          email: (r.email ?? "").trim(),
          program: (r.program ?? "").trim(),
          track: (r.track ?? "").trim(),
          curriculumVersion: (r.curriculum_version ?? "").trim(),
          reason: (r.reason ?? "").trim(),
          allowedBuckets: (r.allowed_buckets ?? "").trim(),
          formTrigger: (r.form_trigger ?? "").trim(),
          evidence: parseEvidence(r.evidence_json),
        });
      }
    }

    queue.sort((a, b) => a.email.localeCompare(b.email));

    return {
      run: { runId: String(latest.run_id), processedAt: String(latest.processed_at ?? "") },
      statusCounts: [...counts.entries()]
        .map(([status, count]) => ({ status, count }))
        .sort((a, b) => b.count - a.count),
      queue,
    };
  } catch {
    return empty;
  }
}

function parseEvidence(raw: string | null): unknown {
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return raw; // keep the raw string so the operator still sees something
  }
}
