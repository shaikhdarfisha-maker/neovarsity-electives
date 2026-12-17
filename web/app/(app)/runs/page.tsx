import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function RunsPage() {
  return (
    <>
      <PageHeader title="Run history" subtitle="Past eligibility runs from the append-only log." />
      <PhasePlaceholder phase={4} note="Run list from eligibility_log, newest first, with per-run status counts." />
    </>
  );
}
