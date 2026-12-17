# Neovarsity Electives — Admin UI (`web/`)

Next.js (App Router) + TypeScript + Tailwind admin console that reads/writes the
**same Supabase project** the Python automation uses. It replaces the Streamlit
dashboard (`../dashboard.py`) screen-for-screen. Both run side by side until the
Streamlit one is retired.

> This app **reads and writes Supabase only**. It never sends email (Gmail stays
> in Python), never runs the daily job, and never changes `ELIGIBILITY_ENGINE`.
> The Python daily job is untouched by this app.

## Stack
- Next.js App Router, TypeScript, Tailwind CSS
- `@supabase/supabase-js` + `@supabase/ssr` (cookie-based auth for the App
  Router — the only reason for the extra `ssr` package; no component library)

## Environment variables
Set these locally in `web/.env.local` and in Vercel (values pasted by the
operator — never committed). Full list with comments is in
[`.env.example`](./.env.example):

| Variable | Scope | Purpose |
|---|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | public | Supabase project URL (same as Python's `SUPABASE_URL`) |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | public | Anon key; browser-safe (RLS protects data) |
| `SUPABASE_SERVICE_ROLE_KEY` | **server-only** | Privileged key; never reaches the browser |
| `ALLOWED_EMAIL_DOMAIN` | server | Sign-in domain guard (default `scaler.com`) |
| `NEXT_PUBLIC_ALLOWED_EMAIL_DOMAIN` | public | Same value for the login screen copy |

## Auth
Supabase Auth with Google sign-in, restricted to `@<ALLOWED_EMAIL_DOMAIN>`
(default `scaler.com`). Enforced centrally in `middleware.ts`: every app page
requires a session; a wrong-domain account is signed out and bounced to
`/login?error=domain`. The signed-in user's email is recorded in `created_by`
on writes (wired per screen in later phases).

**Supabase setup required** (operator, one-time):
- Add the Google provider in Supabase Auth, with the Vercel URL's
  `/auth/callback` as an allowed redirect.
- Enable **Row Level Security** on every table before this app writes anything
  (checklist delivered in Phase 6).

## Local development
```bash
cd web
cp .env.example .env.local   # fill in the values
npm install
npm run dev                  # http://localhost:3000
```

## Deployment (Vercel)
- **Root directory: `web/`**.
- Set the env vars above in the Vercel project.
- No `vercel.json` unless something needs it. No runtime filesystem writes and no
  long-running work — anything slow stays in the Python job.

## Build phases
1. ✅ Scaffold, auth, sidebar, empty screens, env, README
2. ✅ Overview with real data + engine/export-age strip
3. ✅ Operations + TO SHIFT CSV export
4. ✅ Eligibility review + evidence panel
5. ✅ Batch Master with add/edit/validation (validator ported from the daily job)
6. ✅ RLS + deployment checklist — see [`DEPLOY.md`](./DEPLOY.md) and
   [`../supabase/rls.sql`](../supabase/rls.sql)

Follow-ups (not in the original 6, now also done): the Form Tracking screen and
Run history (reads the `eligibility_runs` table). All sidebar screens are live.

## Project layout
```
web/
  app/
    layout.tsx            root layout (Inter)
    login/page.tsx        Google sign-in
    auth/callback         OAuth code exchange
    auth/signout          POST sign-out
    (app)/                authenticated shell + screens
  components/             Sidebar, icons, page header
  lib/supabase/           client / server / admin / middleware clients
  lib/nav.ts              sidebar nav
  middleware.ts           session refresh + domain guard
```
