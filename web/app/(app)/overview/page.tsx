import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function OverviewPage() {
  return (
    <>
      <PageHeader title="Overview" subtitle="Pipeline health, today's run, and the live eligibility engine." />
      <PhasePlaceholder phase={2} note="Stat cards, per-program rollout, today's run, the engine + export-age strip, and the review-queue banner land here with real Supabase data." />
    </>
  );
}
