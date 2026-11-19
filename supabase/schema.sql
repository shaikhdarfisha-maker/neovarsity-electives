-- Neovarsity Electives — Batch Master schema.
--
-- Run this once in your Supabase project's SQL editor (Project -> SQL Editor
-- -> New query -> paste -> Run), after creating the project, BEFORE running
-- scripts/backfill_batch_master.py.
--
-- Replaces the two hand-edited Google Sheets tabs ("Academy - Batch Master",
-- "DSML - Batch Master"). See /Users/darfisha/.claude/plans/swirling-orbiting-kurzweil.md
-- for the full plan. Deliberately NOT included here: learners / form_tracking
-- tables — those are a deferred, separate piece of work.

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
