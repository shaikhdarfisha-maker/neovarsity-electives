import "server-only";

import { createClient as createSupabaseClient } from "@supabase/supabase-js";

/**
 * SERVER-ONLY privileged client (service role key). NEVER import this from a
 * client component — the `server-only` guard above makes such an import fail the
 * build. Use sparingly, only for operations that genuinely need to bypass RLS;
 * prefer the user-scoped client in server.ts wherever possible so writes are
 * attributable and policy-checked.
 */
export function createAdminClient() {
  return createSupabaseClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.SUPABASE_SERVICE_ROLE_KEY!,
    { auth: { persistSession: false, autoRefreshToken: false } },
  );
}
