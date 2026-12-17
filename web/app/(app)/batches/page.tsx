import { PageHeader, PhasePlaceholder } from "@/components/PageHeader";

export default function BatchesPage() {
  return (
    <>
      <PageHeader title="Batch Master" subtitle="Live batches by program, intake and bucket (A, B, C)." />
      <PhasePlaceholder phase={5} note="Batches table, intake filters, an add form, edit, and the one-active-batch-per-live-bucket validation banner." />
    </>
  );
}
