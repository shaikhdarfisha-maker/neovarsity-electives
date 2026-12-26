import type { ReactElement } from "react";

type IconProps = { className?: string };

// Minimal inline stroke icons (no icon library — keeps deps few). Decorative:
// callers render a text label alongside, so these are aria-hidden.
const base = {
  width: 18,
  height: 18,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

export function OverviewIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  );
}

export function OperationsIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <polygon points="6 4 20 12 6 20 6 4" />
    </svg>
  );
}

export function ReviewIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <path d="M4 4h16v12H5.5L4 18V4Z" />
      <path d="M12 8v3" />
      <path d="M12 13.5h.01" />
    </svg>
  );
}

export function BatchesIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <path d="M12 3 3 8l9 5 9-5-9-5Z" />
      <path d="m3 13 9 5 9-5" />
    </svg>
  );
}

export function FormTrackingIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <rect x="5" y="4" width="14" height="17" rx="2" />
      <path d="M9 4V3h6v1" />
      <path d="M9 10h6M9 14h4" />
    </svg>
  );
}

export function RunsIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 8v4l3 2" />
    </svg>
  );
}

export function MonthlyIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <rect x="4" y="5" width="16" height="15" rx="2" />
      <path d="M4 10h16" />
      <path d="M8 3v4M16 3v4" />
    </svg>
  );
}

export function MenuIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <path d="M4 6h16M4 12h16M4 18h16" />
    </svg>
  );
}

export function SignOutIcon(p: IconProps) {
  return (
    <svg {...base} className={p.className}>
      <path d="M15 4h3a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-3" />
      <path d="M10 8l-4 4 4 4" />
      <path d="M6 12h10" />
    </svg>
  );
}

export const NAV_ICONS: Record<string, (p: IconProps) => ReactElement> = {
  overview: OverviewIcon,
  monthly: MonthlyIcon,
  operations: OperationsIcon,
  review: ReviewIcon,
  batches: BatchesIcon,
  "form-tracking": FormTrackingIcon,
  runs: RunsIcon,
};
