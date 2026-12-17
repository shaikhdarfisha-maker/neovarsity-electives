-- Neovarsity Electives — Row Level Security (Phase 6).
--
-- Run this ONCE in the Supabase SQL editor AFTER schema.sql + eligibility_log.sql
-- and AFTER the web app's Google sign-in works, but BEFORE sharing the app URL.
--
-- Security model
-- --------------
-- * The Python daily job and the web app's WRITES both use the service-role
--   key, which BYPASSES RLS. So enabling RLS changes nothing for them.
-- * RLS only governs the web app's READS, which run under the signed-in user's
--   session (anon key + Supabase Auth JWT). We grant SELECT to authenticated
--   users whose email is on the allowed domain — defense-in-depth on top of the
--   middleware domain guard (middleware.ts).
-- * We grant NO insert/update/delete policies to authenticated users. Writes
--   therefore remain service-role-only (the web Add/Edit forms use the admin
--   client server-side; the browser can never write directly).
--
-- Adjust the domain: the checks below hardcode '@scaler.com'. If you change
-- ALLOWED_EMAIL_DOMAIN, update every policy here to match.

-- --------------------------------------------------------------------------- --
-- Helper: true when the current request is a signed-in allowed-domain user.
-- --------------------------------------------------------------------------- --
create or replace function public.is_allowed_reader()
returns boolean
language sql
stable
as $$
  select coalesce(auth.jwt() ->> 'email', '') ilike '%@scaler.com'
$$;

-- --------------------------------------------------------------------------- --
-- Enable RLS and add a single SELECT policy per table. With RLS on and no other
-- policies, every insert/update/delete from a non-service-role client is denied.
-- --------------------------------------------------------------------------- --
alter table batches          enable row level security;
alter table batch_modules    enable row level security;
alter table form_tracking    enable row level security;
alter table learner_roster   enable row level security;
alter table excluded_emails  enable row level security;
alter table eligibility_log  enable row level security;
alter table eligibility_runs enable row level security;

drop policy if exists sel_allowed on batches;
create policy sel_allowed on batches
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on batch_modules;
create policy sel_allowed on batch_modules
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on form_tracking;
create policy sel_allowed on form_tracking
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on learner_roster;
create policy sel_allowed on learner_roster
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on excluded_emails;
create policy sel_allowed on excluded_emails
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on eligibility_log;
create policy sel_allowed on eligibility_log
  for select to authenticated using (public.is_allowed_reader());

drop policy if exists sel_allowed on eligibility_runs;
create policy sel_allowed on eligibility_runs
  for select to authenticated using (public.is_allowed_reader());

-- --------------------------------------------------------------------------- --
-- Verify (optional). As an allowed user in the app these return rows; the anon
-- role (no session) returns none. To confirm writes are blocked for the browser
-- path, an authenticated (non-service) insert into batches should ERROR.
-- --------------------------------------------------------------------------- --
-- select tablename, rowsecurity from pg_tables where schemaname = 'public';
-- select schemaname, tablename, policyname, cmd from pg_policies where schemaname = 'public';
