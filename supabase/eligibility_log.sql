-- Neovarsity Electives: Eligibility Log (append-only).
--
-- Optional, like the rest of the Supabase setup. Run once in the SQL editor.
-- Until SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are set, the log goes to the
-- "Eligibility Log" tab of the Elective Google Sheet instead.
--
-- Rows are only ever inserted. Nothing in the code updates or deletes them.

create table if not exists eligibility_log (
  id                  bigint generated always as identity primary key,
  run_id              text not null,
  processed_at        text not null,
  email               text not null,
  program             text,
  track               text,
  curriculum_version  text,
  status              text not null,
  reason              text,
  form_trigger        text,
  allowed_buckets     text,
  evidence_json       text,
  created_at          timestamptz not null default now()
);

create index if not exists eligibility_log_run_idx on eligibility_log (run_id);
create index if not exists eligibility_log_email_idx on eligibility_log (email, created_at desc);
create index if not exists eligibility_log_status_idx on eligibility_log (status, created_at desc);
