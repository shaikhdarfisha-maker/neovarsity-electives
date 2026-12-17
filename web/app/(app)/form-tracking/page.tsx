import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function FormTrackingPage() {
  return (
    <>
      <PageHeader title="Form tracking" subtitle="Per-learner invite, reminder and shift state." />
      <PhasePlaceholder phase={2} note="Read-only view of form_tracking with tolerant date handling." />
    </>
  );
}
