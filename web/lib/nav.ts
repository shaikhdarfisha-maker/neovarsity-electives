export type NavItem = {
  key: string;
  label: string;
  href: string;
  /** when true, the sidebar shows a count badge (populated in a later phase) */
  badge?: "review";
};

/** Sidebar navigation, in display order (per the design spec). */
export const NAV: NavItem[] = [
  { key: "overview", label: "Overview", href: "/overview" },
  { key: "monthly", label: "Monthly", href: "/monthly" },
  { key: "operations", label: "Operations", href: "/operations" },
  { key: "review", label: "Review queue", href: "/review", badge: "review" },
  { key: "batches", label: "Batch Master", href: "/batches" },
  { key: "form-tracking", label: "Form tracking", href: "/form-tracking" },
  { key: "runs", label: "Run history", href: "/runs" },
];
