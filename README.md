# Neovarsity Electives

Automation for Neovarsity **elective bucket selection → batch resolution → learner shift**.

A learner is sent a Google Form to choose their elective bucket. This system reads
their choice, validates it, resolves the correct downstream batch from a maintained
**Batch Master** sheet, sends reminder emails while the choice is pending, and hands
off the confirmed learner-to-batch changes.

> **The learner chooses the bucket. This system never recommends or assigns one** —
> it only reads, validates, and resolves the learner's own choice into the correct batch.

---

## The flow

```
Form sent to learner  ──  day 0 recorded in the Form Tracking sheet
        │
        ▼   (a daily job evaluates every learner in their 15-day window)
        ├─ responded?        → resolve batch (Batch Master) → add to "TO SHIFT" list
        ├─ no response, alt-day? → send Gmail reminder (days 2, 4, 6 … 14)
        └─ day 15, no response? → CLOSE — make NO change (default elective stays)
```

Key rules:
- **A non-responder is never shifted.** On day 15 the window closes and the learner
  keeps whatever default elective is already on their dashboard.
- **Batch names are never guessed.** They are typed by a human into the Batch Master
  sheet; the code only *looks them up*. No match / ambiguous match → STOP and report.
- Reminders go out on alternate days and self-heal if the daily job misses a run.

---

## Version roadmap

| Version | Scope |
|---|---|
| **v1 (current)** | Read + validate + resolve batch, auto Gmail reminders, Form Tracking write-back, and a **"TO SHIFT" hand-off list**. The actual shift is done **manually** by a human in Scaler's Admin V2 UI. |
| **v2 (later)** | Automate the Admin V2 "enter email → enter batch name → Submit → Proceed with Shift" browser flow (reuses Playwright + saved-login, like the contest tool). |
| **future** | Offer the DSML "C" bucket (GenAI / AI Agents) if/when the form adds it. |

---

## Status

**Done and unit-tested (offline):**
- Eligibility + program/track determination
- Bucket configuration and available-bucket listing (never recommends)
- Google Form response parsing + bucket-label normalization
- Selected-bucket validation against allowed buckets
- **Batch Master** append-only lookup (`batch_master.py`) + validator (`batch_master_validate.py`)
- **15-day decision engine** (`elective_schedule.py`): SHIFT / REMIND / CLOSE / WAIT / SKIP
- **Dry-run runner** (`elective_runner.py`): joins everything into a per-learner action plan
- **Gmail reminder sender** (`elective_mailer.py`): dry-run, daily cap, dedup, throttle
- Config aligned to the live form's A/B/C bucket labels (all tracks resolve)

**Pending for v1 go-live:**
1. "TO SHIFT" hand-off list output (email + resolved batch name)
2. Form Tracking write-back (stamp `last_reminder_date`, set `status=closed`, mark shifted)
3. Runner live mode (currently refuses live; sends + writes back, keeps dry-run default)
4. One-time **Gmail `gmail.send` re-authorization** (operator action)

---

## Modules

| File | Purpose |
|---|---|
| `modules/elective_data.py` | Read learner rows from the Elective Google Sheet (read-only) |
| `modules/elective_engine.py` | Eligibility (fails closed on missing/ambiguous data) |
| `modules/elective_config.py` | Bucket → module configuration (A/B/C, matches the form) |
| `modules/elective_bucket.py` | List bucket options / modules — **never recommends** |
| `modules/elective_response.py` | Parse Form responses; normalize "Elective Bucket B - (…)" → `B` |
| `modules/elective_output.py` | Join learners + eligibility + responses (one bulk fetch) |
| `modules/batch_master.py` | Look up exact Batch Name; STOP on none/ambiguous |
| `modules/batch_master_validate.py` | Pre-run health check of the Batch Master tab |
| `modules/elective_schedule.py` | Pure daily decision engine for the 15-day window |
| `modules/elective_runner.py` | Dry-run runner: per-learner action plan |
| `modules/elective_mailer.py` | Gmail reminder sender (dry-run by default) |
| `modules/elective_form.py` / `elective_form_builder.py` | Inspect / build the Google Form |

---

## Google Sheet tabs

All tabs live in the one Elective workbook (`ELECTIVE_GOOGLE_SHEET_ID`).

**Batch Master** — two per-program tabs, `Academy - Batch Master` and
`DSML - Batch Master` (append-only — never overwrite/delete historical rows;
retire a batch by setting `Status` to something other than active).

Can be migrated to Supabase and managed from the dashboard's **📦 Batch
Master** tab instead of typing into the Sheet — see `supabase/schema.sql`
for the one-time setup. Until that's done, this stays exactly as described
below (read-only in-app, edited by hand in the Sheet); nothing changes
automatically.

### Supabase migration (optional, whole app)

All Sheets-backed stores can move to Supabase, mirroring the Batch Master
pattern (`is_configured()`-gated `_from_sheets`/`_from_supabase` pairs):

- **Form Tracking** (read + write) — switches with `SUPABASE_URL` /
  `SUPABASE_SERVICE_ROLE_KEY`, after `scripts/backfill_form_tracking.py` +
  `scripts/verify_form_tracking_migration.py`.
- **Roster + graduated-exclusion list** — maintained live by staff, so they
  move via a scheduled **sync** (`scripts/sync_roster.py`,
  `scripts/sync_excluded.py`, in `launchd/com.neovarsity.electives.sync.plist`)
  and a separate `ROSTER_SOURCE=supabase` flag (default `sheets`). Verify with
  `scripts/verify_roster_migration.py` / `verify_excluded_migration.py`. With
  `supabase`, data is only as fresh as the last sync.
- **Not moved:** the Google **Form responses** stay on the Forms REST API
  (`modules/elective_output.py`) — that is where learners submit; no mirror.

Rollback at any time = unset the keys (and `ROSTER_SOURCE`) → back to Sheets.

Grouped layout: one batch = a **header row** carrying the key fields + Batch
Name, followed by module rows that leave those columns blank (only the header
row is read for resolution):

| Program | Persona/Track | Intake | Bucket | Module Name | Start Date | End Date | Batch Name | Status | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Academy | Beginner/Intermediate - Fullstack | Sep26 | A | Web Platform Foundations… | 16 Sep 2026… | | Nv academy Sep26 elective bucket A Complete Full-stack | active | |
| | | | | JavaScript Runtime Systems… | 9 Oct 2026… | | | | |

Lookup key: `Program + Persona/Track + Intake + Bucket` → `Batch Name`, where:
- **Persona/Track** may list several base tracks (`Beginner/Intermediate`,
  `Intermediate/Advanced`); a learner matches if their track is one of them.
- **Academy Bucket A** additionally splits **Fullstack vs Backend** (in the
  track label, e.g. `Advanced - Backend`). The learner's flavor is derived from
  their data — more completed `fullstack_lld_*` → Fullstack, more
  `backend_lld_*` → Backend, a tie/zero → flagged for manual review. Other
  buckets/programs ignore flavor.
- `Start Date` / `End Date` are for your reference only — resolution ignores them.

**Form Tracking** (one row per learner):

| email | form_sent_date | responded | shifted | last_reminder_date | status | resolved_batch | shift_not_done_reason |
|---|---|---|---|---|---|---|---|
| learner@x.com | 2026-09-01 | | | | open | | |

`form_sent_date` is day 0. `status` lifecycle:
- `open` — active window.
- `no_change` — responded but chose their **default** bucket (already on it, no shift). Terminal.
- `pending_shift` — responded + batch resolved; **handed off to a human**, who then does the actual shift in Scaler's Admin V2 (that part is still manual — see the v2 roadmap item above). The resolved batch name is written to `resolved_batch`, and the learner shows in the dashboard's Operations tab under **"Responders to move"** (not re-listed as new each day).
- `shifted` — set via the dashboard's **"✅ Shifted"** button once the Admin V2 move is actually done (terminal; drops off the list). No more hand-editing the Sheet for this.
- `closed` — set automatically at day 15 for non-responders (terminal; no change made).

`shift_not_done_reason` — a free-text note an operator can save via the dashboard's **"⚠️ Not shifted"** button, WITHOUT changing `status` — the learner stays `pending_shift` and visibly stays on the list, now annotated with why (e.g. "learner's LMS account locked"), so the next person who looks doesn't re-attempt blind.

---

## Running

```bash
# Resolve one batch (Academy Bucket A needs a flavor: fullstack|backend)
python3 -m modules.batch_master academy Intermediate Sep26 A fullstack

# Health-check the Batch Master tabs
python3 -m modules.batch_master_validate

# Preview the whole day's plan — DRY RUN, nothing sent or written
python3 -m modules.elective_runner Sep26 2026-09-03

# LIVE: send reminders + write Form Tracking back (cap the send while testing)
python3 -m modules.elective_runner Sep26 2026-09-03 live 25
```

Dry-run is the default. Live mode sends reminder emails and stamps
`last_reminder_date` / `status=closed` back to the Form Tracking tab; the actual
V2 shift stays manual in v1 (SHIFT_READY learners are listed as a hand-off).
Live mode requires the one-time Gmail re-authorization below.

## Dashboard

A live analytics dashboard with three tabs:
- **📊 Overview** — stakeholder KPIs, funnel, trends, segment table.
- **🛠 Operations** — the daily action queue: send invites/reminders now,
  mark a responder **"✅ Shifted"** or **"⚠️ Not shifted"** (+ a typed
  reason) right from the list — no more opening the Sheet by hand — and the
  manual-review queue for responses that couldn't be auto-placed.
- **📦 Batch Master** — list every batch (with its modules), and once
  Supabase is set up (see `supabase/schema.sql`), add/edit batches —
  including future/upcoming intakes — directly here instead of typing into
  the Sheet. Every save is checked against the same validator the daily job
  uses, so a typo or accidental duplicate is caught before it affects real
  learners. Stays read-only (from Google Sheets) until Supabase is configured.

```bash
./dashboard.sh      # runs on port 8502 (8501 is the contest tool)
```
Then open **http://localhost:8502**. It reads the sheet live; use the
**Refresh data** button to re-pull.

---

## Setup

Requires Python 3.9+ and these credentials in `data/` (all git-ignored):

- `service_account.json` — Google service account with **Editor** access to the Elective
  sheet (read learners, read/write Batch Master + Form Tracking).
- `oauth_token.json` — OAuth token for the Forms API (reading responses) and, once
  re-authorized, `gmail.send` for reminders.

```bash
pip3 install -r requirements.txt
cp .env.example .env   # then fill in the values

# One-time: grant permission to SEND reminder emails (opens a browser).
# Sign in as the sending account and click Allow. Preserves Forms access.
python3 reauth_gmail.py
```

See `.env.example` for the required environment variables.

### Optional: Batch Master on Supabase

Batch Master works fine on Google Sheets as-is — this is only needed if you
want to add/edit batches from the dashboard's **📦 Batch Master** tab instead
of typing into the Sheet. One-time setup:

```bash
# 1. Create a project at supabase.com, then run supabase/schema.sql in its
#    SQL editor (Project -> SQL Editor -> New query -> paste -> Run).
# 2. Add SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY to .env
#    (Project Settings -> API in your Supabase project for both values).
# 3. Copy the existing Sheets data over, once:
python3 scripts/backfill_batch_master.py
# 4. Confirm it matches exactly before relying on it:
python3 scripts/verify_batch_master_migration.py
```

Once both env vars are set, `get_batch_master_rows()` / `get_batches_with_modules()`
automatically read from Supabase instead of Sheets — nothing else changes,
and this is reversible (just unset the two env vars to go back to Sheets).

---

## Safety rules (never violate)

1. Never overwrite or delete historical Batch Master rows (append-only).
2. Never recommend or auto-assign a bucket — the learner chooses.
3. Never shift a non-responder.
4. Validate the selected bucket against the learner's allowed buckets.
5. No batch mapping → STOP and report (don't guess). Multiple active mappings → STOP.
6. Never commit secrets (`data/*.json`) or learner PII (CSV exports).
7. Prefer dry-run before any live send or shift.
