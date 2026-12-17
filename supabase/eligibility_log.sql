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


-- --------------------------------------------------------------------------- --
-- Run-level metadata — ONE row per run (the eligibility_log above has one row
-- per learner per run). Records which engine produced the run and how fresh the
-- Power BI export was, so the web admin UI (web/) can show an "engine +
-- export-age" strip and a run-history view WITHOUT running any Python.
--
-- Written only on a real --write run by scripts/eligibility_log_run.py, via
-- modules.eligibility_log.record_run(). Upserted on run_id, so re-recording the
-- same run is harmless (unlike eligibility_log, which refuses a duplicate run).
-- Skipped silently when Supabase is not configured — the per-learner log keeps
-- its Google Sheets fallback; only this Supabase-only convenience table is new.
-- --------------------------------------------------------------------------- --
create table if not exists eligibility_runs (
  run_id        text primary key,
  processed_at  text not null,                 -- matches eligibility_log.processed_at of this run
  engine        text not null,                 -- ELIGIBILITY_ENGINE at run time ('v2' / 'v1')
  export_file   text,                          -- Power BI export filename used (basename only, no path/PII)
  export_at     text,                          -- when that export was downloaded (file mtime)
  total         int not null default 0,        -- learners in the run
  needs_review  int not null default 0,        -- rows with status NEEDS_REVIEW
  status_counts text,                          -- JSON object: {"ELIGIBLE": n, "NEEDS_REVIEW": n, ...}
  created_at    timestamptz not null default now()
);

create index if not exists eligibility_runs_processed_idx on eligibility_runs (processed_at desc);
