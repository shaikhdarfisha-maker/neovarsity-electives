/**
 * Pure month-label helper — safe to import from client AND server components
 * (no "server-only" dependency), mirroring lib/batch/model.ts's split: the
 * data-fetching module (lib/data/monthly.ts) is server-only, but this formatter
 * is also needed by the client-side month picker.
 */
export function monthLabel(key: string): string {
  const [y, m] = key.split("-").map(Number);
  if (!y || !m) return key;
  return new Date(y, m - 1, 1).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });
}
