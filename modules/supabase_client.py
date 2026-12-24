"""
Supabase client factory for Neovarsity Electives.

Single shared factory, mirroring the existing one-client-factory-per-concern
pattern already used for Google Sheets (`modules.batch_master._get_client()`
/ `modules.elective_data._get_client()`).

Batch Master is the only thing backed by Supabase so far — see
/Users/darfisha/.claude/plans/swirling-orbiting-kurzweil.md for the full
migration plan and what's deliberately deferred (learner roster, Form
Tracking, the live daily Gmail-sending job's read/write path).
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

# Whether the learner roster + graduated-exclusion reads come from Supabase.
# Deliberately a SEPARATE flag from is_configured(): those two stores are
# externally/continuously maintained and only mirrored into Supabase by the
# sync scripts, so we never want them silently served from a possibly-stale
# cache just because Batch Master (is_configured) is on. Default 'sheets'.
ROSTER_SOURCE = os.getenv("ROSTER_SOURCE", "sheets").strip().lower()

_client = None


def is_configured() -> bool:
    """True once SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY are set.

    Callers use this to decide whether to read/write Supabase or fall back
    to the existing Google Sheets path — see modules/batch_master.py and
    modules/schedule.py. This is what makes the migration safe to ship
    before a Supabase project exists: nothing changes behavior until both
    env vars are actually set.
    """
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def use_supabase_roster() -> bool:
    """True when the roster + excluded-emails reads should come from Supabase:
    ROSTER_SOURCE == 'supabase' AND Supabase is configured. Both conditions are
    required so a missing-keys or deliberately-sheets setup always falls back to
    the live Google Sheets source.
    """
    return ROSTER_SOURCE == "supabase" and is_configured()


def get_client():
    """Return a cached, authenticated Supabase client.

    Raises RuntimeError with a clear message if the env vars aren't set —
    callers should check is_configured() first if they want to fall back
    instead of raising.
    """
    global _client
    if _client is not None:
        return _client
    if not is_configured():
        raise RuntimeError(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not configured. "
            "Set them in .env (see .env.example) once you've created a "
            "Supabase project and run supabase/schema.sql."
        )
    from supabase import create_client  # local import: optional dependency until configured

    _client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    return _client


# PostgREST caps a single SELECT at 1000 rows by default. Any table that can
# exceed that (form_tracking, learner_roster, excluded_emails) MUST be read with
# paging or it silently truncates — a correctness bug, not just a perf issue.
_PAGE = 1000


def select_all(table: str, columns: str = "*", eq: dict | None = None) -> list[dict]:
    """Read ALL rows of a table, paging past PostgREST's 1000-row cap.

    `eq` is an optional {column: value} equality filter. Returns the full list of
    row dicts. Use this instead of `client.table(t).select(...).execute()` for any
    table that may hold more than 1000 rows.
    """
    client = get_client()
    out: list[dict] = []
    start = 0
    while True:
        q = client.table(table).select(columns)
        for col, val in (eq or {}).items():
            q = q.eq(col, val)
        batch = q.range(start, start + _PAGE - 1).execute().data or []
        out.extend(batch)
        if len(batch) < _PAGE:
            break
        start += _PAGE
    return out
