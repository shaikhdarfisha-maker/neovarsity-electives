-- Neovarsity Electives — Supabase schema.
--
-- Run this once in your Supabase project's SQL editor (Project -> SQL Editor
-- -> New query -> paste -> Run), after creating the project, BEFORE running
-- the backfill/sync scripts (scripts/backfill_*.py, scripts/sync_*.py).
--
-- Replaces the Google Sheets tabs: Batch Master ("Academy - Batch Master",
-- "DSML - Batch Master"), Form Tracking, the learner roster ("Academy"/"DSML"),
-- and the graduated "excluded sheet". NOT moved (and never will be): the Google
-- FORM responses — learners submit there and it's read via the Forms REST API
-- (modules/elective_output.py), which has no Supabase equivalent.

create table if not exists batches (
  id            bigint generated always as identity primary key,
  program       text not null check (program in ('academy', 'dsml')),
  track         text not null,          -- raw label, e.g. "Advanced - Backend" — fuzzy-matched in code (modules/batch_master.py), not here
  intake        text not null,          -- e.g. "Sep26"
  bucket        text not null,          -- "A" / "B" / "C"
  batch_name    text not null,          -- human-typed, NEVER derived — the UI form must keep this a required free-text field
  status        text not null default 'active',
  notes         text,
  created_by    text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

create index if not exists batches_lookup_idx
  on batches (program, intake, bucket, status);

-- Intentionally NO uniqueness constraint on (program, track, intake, bucket):
-- detecting ambiguous/duplicate active batches is a deliberate application-level
-- feature of modules/batch_master_validate.py, not something to prevent here.

create table if not exists batch_modules (
  id          bigint generated always as identity primary key,
  batch_id    bigint not null references batches(id) on delete cascade,
  module_name text not null,
  start_date  text,   -- kept as free text, matching today's "23 Sep 2026, Wed, 9:00 pm" format
  end_date    text,
  sort_order  int not null default 0
);

create index if not exists batch_modules_order_idx
  on batch_modules (batch_id, sort_order);


-- --------------------------------------------------------------------------- --
-- Form Tracking — the per-learner invite/reminder/shift state machine.
-- Read AND written by the daily job (modules/form_tracking.py). Keyed by email
-- (the natural key the code already upserts on). Dates and reminder_count are
-- kept as TEXT to match the existing tolerant parsers (_parse_date,
-- _reminder_fields) — zero conversion risk. `responded`/`shifted` are stored
-- for lossless backfill but never written by the app (live truth = Forms API /
-- the `status` column).
-- --------------------------------------------------------------------------- --
create table if not exists form_tracking (
  email                 text primary key,
  form_sent_date        text,
  last_reminder_date    text,
  status                text not null default 'open',
  resolved_batch        text,
  enrolled_date         text,
  chosen_bucket         text,
  reminder_count        text,
  reminder_dates        text,
  shift_not_done_reason text,
  responded             text,
  shifted               text,
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);


-- --------------------------------------------------------------------------- --
-- Learner roster — replaces the "Academy" / "DSML" tabs. The roster is wide and
-- partly opaque (modules/elective_engine.py reads many dynamically-named columns
-- by key, and staff add columns over time), so the verbatim get_all_records()
-- row is stored as JSONB and reconstructed as {**data, "_program": program} —
-- the engine needs zero changes. Only `email`/`program` are promoted out for
-- indexing. Kept fresh by scripts/sync_roster.py (upsert + delete).
-- --------------------------------------------------------------------------- --
create table if not exists learner_roster (
  id         bigint generated always as identity primary key,
  program    text not null check (program in ('academy', 'dsml')),
  email      text not null,
  data       jsonb not null,
  synced_at  timestamptz not null default now(),
  constraint learner_roster_program_email_key unique (program, email)
);

create index if not exists learner_roster_email_idx   on learner_roster (lower(email));
create index if not exists learner_roster_program_idx on learner_roster (program);


-- --------------------------------------------------------------------------- --
-- Excluded emails — the graduated learners mirrored from the "excluded sheet"
-- IMPORTRANGE tab. ONLY the sheet-sourced list lives here; the app still unions
-- the ALWAYS_EXCLUDE_EMAILS env var and the local policy file
-- (data/policy_excluded_emails.txt) on top in code. Kept fresh by
-- scripts/sync_excluded.py (upsert + delete).
-- --------------------------------------------------------------------------- --
create table if not exists excluded_emails (
  email     text primary key,
  source    text,
  synced_at timestamptz not null default now()
);
