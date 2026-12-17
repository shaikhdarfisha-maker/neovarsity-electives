export function PageHeader({
  title,
  subtitle,
}: {
  title: string;
  subtitle?: string;
}) {
  return (
    <header className="mb-5">
      <h1 className="text-[19px] font-semibold text-ink">{title}</h1>
      {subtitle ? (
        <p className="mt-0.5 text-body text-muted">{subtitle}</p>
      ) : null}
    </header>
  );
}

export function PhasePlaceholder({ phase, note }: { phase: number; note: string }) {
  return (
    <div className="card">
      <div className="label mb-1">Phase {phase}</div>
      <p className="text-body text-secondary">{note}</p>
    </div>
  );
}
