import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function OperationsPage() {
  return (
    <>
      <PageHeader title="Operations" subtitle="What the automation will do today, and who needs to move." />
      <PhasePlaceholder phase={3} note="Action counts, the TO SHIFT list with its two-column CSV export, needs-attention, and a disabled Run-today button." />
    </>
  );
}
