import { redirect } from "next/navigation";

// Root just forwards to Overview. Unauthenticated users are caught by the
// middleware and sent to /login before this renders.
export default function Home() {
  redirect("/overview");
}
