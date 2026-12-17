import Sidebar from "@/components/Sidebar";
import { createClient } from "@/lib/supabase/server";
import { getLatestRunMeta } from "@/lib/data/overview";

// Authenticated shell. Middleware guarantees a session before we get here;
// we still read the user to show their email and (later) the review count.
export default async function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  // Review badge = learners needing a manual look in the latest recorded run.
  const latestRun = await getLatestRunMeta();
  const reviewCount = latestRun?.needs_review ?? 0;

  return (
    <div className="lg:flex">
      <Sidebar userEmail={user?.email ?? ""} reviewCount={reviewCount} />
      <main className="min-w-0 flex-1">
        <div className="mx-auto max-w-[1200px] px-4 py-6 sm:px-6">{children}</div>
      </main>
    </div>
  );
}
