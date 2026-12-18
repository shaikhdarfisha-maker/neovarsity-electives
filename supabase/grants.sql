-- Neovarsity Electives — role grants (run ONCE in the Supabase SQL editor).
--
-- On some projects the default privileges that let the API roles touch new
-- tables aren't applied, so the service role (Python job + the web app's admin
-- writes) and the signed-in reader role hit "permission denied for table ..."
-- (SQLSTATE 42501) even though RLS would otherwise allow them. This grants the
-- base table privileges; RLS (supabase/rls.sql) still governs what rows the
-- authenticated role can actually see.
--
-- Safe to re-run.

grant usage on schema public to authenticated, service_role;

-- service_role: full access (it bypasses RLS; used for all writes).
grant all privileges on all tables    in schema public to service_role;
grant all privileges on all sequences in schema public to service_role;

-- authenticated (signed-in web users): read only; RLS narrows it to the
-- allowed email domain (see supabase/rls.sql).
grant select on all tables in schema public to authenticated;

-- Apply the same to any tables/sequences created later.
alter default privileges in schema public grant all    on tables    to service_role;
alter default privileges in schema public grant all    on sequences to service_role;
alter default privileges in schema public grant select on tables    to authenticated;
