import "server-only";

import { createClient } from "@/lib/supabase/server";
import { createAdminClient } from "@/lib/supabase/admin";
import type { BatchModule, BatchRow } from "@/lib/batch/model";

/**
 * Batch Master read/write — the only write surface in the app so far. Reads use
 * the user-scoped client; writes use the admin client (service role), gated on
 * Supabase being configured. Mirrors modules/batch_master.py: batch_name is
 * human-typed and never derived, and every write is validated with the same
 * rules the daily job uses (see lib/batch/validate.ts) before it lands.
 *
 * Pure types + text helpers live in lib/batch/model.ts so client components can
 * share them without importing this server-only module.
 */

export type { BatchModule, BatchRow } from "@/lib/batch/model";

/** True once both the public URL and the service-role key are present. */
export function isConfigured(): boolean {
  return (
    !!process.env.NEXT_PUBLIC_SUPABASE_URL &&
    !!process.env.SUPABASE_SERVICE_ROLE_KEY
  );
}

export async function getBatches(): Promise<BatchRow[]> {
  if (!isConfigured()) return [];
  try {
    const supabase = await createClient();
    // Sort client-side, not via chained .order() calls — every other reader in
    // this app sorts in JS after a plain .select() (see lib/data/operations.ts);
    // this is the one query that didn't, and chaining .order() three times is a
    // known trigger for a supabase-js/postgrest-js query-builder bug on some
    // versions ("Cannot read properties of undefined (reading 'map')").
    const { data: batches, error } = await supabase
      .from("batches")
      .select("id, program, track, intake, bucket, batch_name, status, notes");
    if (error || !batches) return [];

    const ids = batches.map((b: any) => b.id);
    const modulesByBatch = new Map<number, BatchModule[]>();
    if (ids.length) {
      const { data: mods } = await supabase
        .from("batch_modules")
        .select("batch_id, module_name, start_date, end_date, sort_order")
        .in("batch_id", ids);
      for (const m of mods ?? []) {
        const list = modulesByBatch.get(m.batch_id) ?? [];
        list.push({
          module_name: m.module_name ?? "",
          start_date: m.start_date ?? "",
          end_date: m.end_date ?? "",
          sort_order: Number(m.sort_order ?? 0),
        });
        modulesByBatch.set(m.batch_id, list);
      }
      for (const list of modulesByBatch.values()) {
        list.sort((a, b) => a.sort_order - b.sort_order);
      }
    }

    const rows = batches.map((b: any) => ({
      id: b.id,
      program: b.program ?? "",
      track: b.track ?? "",
      intake: b.intake ?? "",
      bucket: b.bucket ?? "",
      batch_name: b.batch_name ?? "",
      status: (b.status ?? "").trim() || "active",
      notes: b.notes ?? "",
      modules: modulesByBatch.get(b.id) ?? [],
    }));
    rows.sort(
      (a, b) =>
        a.program.localeCompare(b.program) ||
        a.intake.localeCompare(b.intake) ||
        a.bucket.localeCompare(b.bucket),
    );
    return rows;
  } catch {
    return [];
  }
}

export async function insertBatch(input: {
  program: string;
  track: string;
  intake: string;
  bucket: string;
  batch_name: string;
  status: string;
  notes: string;
  created_by: string;
  modules: Omit<BatchModule, "sort_order">[];
}): Promise<void> {
  const admin = createAdminClient();
  const { data, error } = await admin
    .from("batches")
    .insert({
      program: input.program,
      track: input.track,
      intake: input.intake,
      bucket: input.bucket,
      batch_name: input.batch_name,
      status: input.status,
      notes: input.notes,
      created_by: input.created_by,
    })
    .select("id")
    .single();
  if (error || !data) throw new Error(error?.message ?? "insert failed");
  await writeModules(admin, data.id, input.modules);
}

export async function updateBatch(
  id: number,
  fields: { status: string; notes: string },
): Promise<void> {
  const admin = createAdminClient();
  const { error } = await admin
    .from("batches")
    .update({ status: fields.status, notes: fields.notes, updated_at: new Date().toISOString() })
    .eq("id", id);
  if (error) throw new Error(error.message);
}

export async function replaceBatchModules(
  id: number,
  modules: Omit<BatchModule, "sort_order">[],
): Promise<void> {
  const admin = createAdminClient();
  const { error } = await admin.from("batch_modules").delete().eq("batch_id", id);
  if (error) throw new Error(error.message);
  await writeModules(admin, id, modules);
}

async function writeModules(
  admin: ReturnType<typeof createAdminClient>,
  batchId: number,
  modules: Omit<BatchModule, "sort_order">[],
): Promise<void> {
  if (!modules.length) return;
  const payload = modules.map((m, i) => ({
    batch_id: batchId,
    module_name: m.module_name,
    start_date: m.start_date,
    end_date: m.end_date,
    sort_order: i,
  }));
  const { error } = await admin.from("batch_modules").insert(payload);
  if (error) throw new Error(error.message);
}
