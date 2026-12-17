import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function ReviewPage() {
  return (
    <>
      <PageHeader title="Review queue" subtitle="Learners the v2 engine flagged for a human decision." />
      <PhasePlaceholder phase={4} note="Latest run NEEDS_REVIEW rows, an evidence panel from evidence_json, filter chips, and append-only Mark eligible / Keep on hold." />
    </>
  );
}
