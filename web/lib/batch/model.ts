/**
 * Pure Batch Master types + text helpers — safe to import from client AND
 * server. Kept separate from lib/data/batches.ts (which is `server-only`,
 * because it holds the Supabase service-role writes) so client components can
 * use these without pulling the server client into the browser bundle.
 */

export type BatchModule = {
  module_name: string;
  start_date: string;
  end_date: string;
  sort_order: number;
};

export type BatchRow = {
  id: number;
  program: string;
  track: string;
  intake: string;
  bucket: string;
  batch_name: string;
  status: string;
  notes: string;
  modules: BatchModule[];
};

/** Parse "Module Name | Start | End" per line (dates optional). */
export function parseModuleLines(text: string): Omit<BatchModule, "sort_order">[] {
  const out: Omit<BatchModule, "sort_order">[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const parts = line.split("|").map((p) => p.trim());
    out.push({
      module_name: parts[0] ?? "",
      start_date: parts[1] ?? "",
      end_date: parts[2] ?? "",
    });
  }
  return out;
}

export function modulesToLines(modules: BatchModule[]): string {
  return modules
    .map((m) => [m.module_name, m.start_date, m.end_date].join(" | "))
    .join("\n");
}
