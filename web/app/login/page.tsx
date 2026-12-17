"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

const ALLOWED_DOMAIN =
  process.env.NEXT_PUBLIC_ALLOWED_EMAIL_DOMAIN || "scaler.com";

function LoginCard() {
  const params = useSearchParams();
  const error = params.get("error");
  const [loading, setLoading] = useState(false);

  async function signIn() {
    setLoading(true);
    const supabase = createClient();
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: `${window.location.origin}/auth/callback`,
        // hd hints Google to the org domain; the hard check is server-side.
        queryParams: { hd: ALLOWED_DOMAIN, prompt: "select_account" },
      },
    });
    if (oauthError) setLoading(false);
  }

  const message =
    error === "domain"
      ? `Use your @${ALLOWED_DOMAIN} account — other accounts can't sign in.`
      : error === "auth"
        ? "Sign-in failed. Please try again."
        : null;

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="card w-full max-w-sm p-6">
        <div className="mb-1 text-section text-ink">Neovarsity Electives</div>
        <p className="mb-5 text-body text-muted">Admin console. Sign in to continue.</p>

        {message ? (
          <div className="mb-4 rounded-md border border-warning/30 bg-warning/10 px-3 py-2 text-[12.5px] text-warning">
            {message}
          </div>
        ) : null}

        <button
          type="button"
          onClick={signIn}
          disabled={loading}
          className="btn btn-primary w-full"
        >
          {loading ? "Redirecting…" : "Sign in with Google"}
        </button>

        <p className="mt-4 text-[11.5px] text-muted">
          Restricted to @{ALLOWED_DOMAIN} accounts.
        </p>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginCard />
    </Suspense>
  );
}
