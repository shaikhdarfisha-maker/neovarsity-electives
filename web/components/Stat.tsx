/** Presentational stat primitives shared across screens. */

export function StatCard({
  label,
  value,
  help,
}: {
  label: string;
  value: string | number;
  help?: string;
}) {
  return (
    <div className="card">
      <div className="label mb-1">{label}</div>
      <div className="stat-value tabular-nums">
        {typeof value === "number" ? value.toLocaleString() : value}
      </div>
      {help ? <p className="mt-1 text-[12px] text-muted">{help}</p> : null}
    </div>
  );
}

export function StatGrid({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {children}
    </div>
  );
}
