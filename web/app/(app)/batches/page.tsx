import { PageHeader } from "@/components/PageHeader";
import BatchManager from "@/components/batch/BatchManager";
import { getBatches, isConfigured } from "@/lib/data/batches";

export const dynamic = "force-dynamic";

export default async function BatchesPage() {
  const [batches, configured] = await Promise.all([
    getBatches(),
    Promise.resolve(isConfigured()),
  ]);

  return (
    <>
      <PageHeader
        title="Batch Master"
        subtitle="Add or edit batches here instead of the Sheet. Every save runs the same validator the daily job uses."
      />
      <BatchManager batches={batches} configured={configured} />
    </>
  );
}
