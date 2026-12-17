import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

// Sign out via a POST form (works without client JS). 303 so the browser
// follows with GET to the login page.
export async function POST(request: Request) {
  const supabase = await createClient();
  await supabase.auth.signOut();
  return NextResponse.redirect(new URL("/login", request.url), { status: 303 });
}
