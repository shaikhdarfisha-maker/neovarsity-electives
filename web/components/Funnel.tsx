/** Operational form funnel: needed → sent → responded → bucket choice → shifted. */

type FunnelData = {
  formNeeded: number;
  sent: number;
  responded: number;
  choseDefault: number;
  needsMove: number;
  shifted: number;
};

function n(v: number) {
  return v.toLocaleString();
}

function Stage({ label, value, sub }: { label: string; value: number; sub?: string }) {
  return (
    <div className="flex-1 rounded-card border border-border bg-surface p-4 text-center">
      <div className="stat-value tabular-nums">{n(value)}</div>
      <div className="label mt-0.5">{label}</div>
      {sub ? <div className="mt-0.5 text-[11px] text-muted">{sub}</div> : null}
    </div>
  );
}

function Arrow() {
  return (
    <div className="hidden shrink-0 self-center text-muted sm:block" aria-hidden>
      →
    </div>
  );
}

function Mini({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "warning" | "success";
}) {
  const color =
    tone === "warning" ? "text-warning" : tone === "success" ? "text-success" : "text-ink";
  return (
    <div className="flex-1 rounded-md border border-border bg-canvas px-3 py-2 text-center">
      <div className={`text-[20px] font-semibold tabular-nums ${color}`}>{n(value)}</div>
      <div className="text-[11px] text-muted">{label}</div>
    </div>
  );
}

export default function Funnel({ data }: { data: FunnelData }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-stretch">
        <Stage label="Form needed" value={data.formNeeded} sub="still to send" />
        <Arrow />
        <Stage label="Form sent" value={data.sent} />
        <Arrow />
        <Stage label="Responded" value={data.responded} />
      </div>

      <div className="rounded-card border border-border bg-surface p-4">
        <div className="label mb-2">Of the {n(data.responded)} who responded</div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Mini label="Chose default bucket (no move)" value={data.choseDefault} tone="success" />
          <Mini label="Chose different bucket — needs manual move" value={data.needsMove} tone="warning" />
          <Mini label="Shifted (moved)" value={data.shifted} />
        </div>
      </div>
    </div>
  );
}
