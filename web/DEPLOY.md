# Deploying the web admin UI (`web/`) to Vercel

This puts the **new admin console** online at a private, Google-sign-in-only URL.
It reads/writes the **same Supabase project** the Python automation uses. It
**never sends email** and **never runs the daily job** — those stay on your Mac,
unchanged. The Streamlit dashboard keeps running in parallel until you retire it.

Because sign-in is locked to your work domain (`@scaler.com` by default) and the
data tables are protected by Row Level Security, only your team can see anything.

---

## One-time setup

### 1. Set up the Supabase database (if not already done)
In the Supabase project's **SQL Editor** (New query → paste → Run), run these
three files **in order**:
1. `supabase/schema.sql` — batches, form tracking, roster, excluded list
2. `supabase/eligibility_log.sql` — the eligibility log **and** the run-metadata table
3. `supabase/rls.sql` — Row Level Security (run this one **last**, after step 3 below works)

### 2. Turn on Google sign-in in Supabase
- Supabase → **Authentication → Providers → Google** → enable it.
  (Create a Google OAuth client in Google Cloud if you don't have one; paste its
  Client ID + Secret here.)
- Supabase → **Authentication → URL Configuration → Redirect URLs**, add:
  - `http://localhost:3000/auth/callback` (for local testing)
  - `https://<your-vercel-url>/auth/callback` (add after step 4 gives you the URL)

### 3. Fill in the environment variables
These come from Supabase → **Project Settings → API**. Full list with comments
is in [`.env.example`](./.env.example).

| Variable | Where to find it |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | Project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | anon / publishable key |
| `SUPABASE_SERVICE_ROLE_KEY` | service_role / secret key (**server-only — never shared**) |
| `ALLOWED_EMAIL_DOMAIN` | `scaler.com` |
| `NEXT_PUBLIC_ALLOWED_EMAIL_DOMAIN` | `scaler.com` |

**Locally:** copy the template and fill it in, then test:

    ! cp web/.env.example web/.env.local
    # edit web/.env.local with the values above
    ! cd web && npm install && npm run dev

Open http://localhost:3000, sign in with your `@scaler.com` account, and confirm
the screens load. A wrong-domain account should be bounced to `/login?error=domain`.
Once sign-in works, go back and run `supabase/rls.sql` (step 1.3).

### 4. Deploy to Vercel
- Go to **https://vercel.com**, **Add New → Project**, import
  `shaikhdarfisha-maker/neovarsity-electives`.
- **Root Directory: `web/`** (important — the app lives in a subfolder).
- Framework preset: **Next.js** (auto-detected).
- **Environment Variables:** add all five from step 3 (same values).
- Click **Deploy**. You'll get a URL like `https://neovarsity-electives-xxxx.vercel.app`.
- Copy that URL back into Supabase's **Redirect URLs** (step 2) as
  `https://<that-url>/auth/callback`.

---

## Verify after deploy
- [ ] Sign in with a `@scaler.com` account — you reach the Overview.
- [ ] A non-`@scaler.com` account is rejected (bounced to the login page).
- [ ] **Overview** shows the latest run once the Python job has recorded one
      (`python3 scripts/eligibility_log_run.py --write`). Before that it says
      "No run recorded yet" — expected.
- [ ] **Operations** lists responders to move and the "Download TO SHIFT CSV" works.
- [ ] **Review** shows the queue and expands evidence per learner.
- [ ] **Batch Master** lists batches; adding one with a duplicate/ambiguous
      definition is blocked with the same message the daily job would show.
- [ ] (RLS) Signed out, nothing loads; signed in, it does.

---

## Good to know
- **This app never sends email** and never changes `ELIGIBILITY_ENGINE`. Sending,
  reminders, and the shift write-back all stay in the Python daily job on your Mac.
- **Comms hold** (`data/HOLD_COMMS`) is a Python-side switch; this app doesn't see
  or change it.
- **Writes** (Batch Master add/edit) go through the server using the service-role
  key; the browser can never write directly (RLS blocks it).
- **Never** commit `web/.env.local` or paste the service-role key anywhere public
  — the data is learner PII. The repo's `.gitignore` already excludes it.
- The Streamlit dashboard and this app can run **side by side** on the same
  Supabase data; retire Streamlit only when you're happy with this one.
