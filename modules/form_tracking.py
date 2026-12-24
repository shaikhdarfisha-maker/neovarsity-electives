"""
Form Tracking I/O for the elective daily job.

Reads the per-learner window state and writes back the fields in `_WRITABLE`
(reminder dates/counts, status, resolved batch, etc.). Never touches
email / responded / shifted.

Backed by Google Sheets OR Supabase, chosen per call by
modules.supabase_client.is_configured() — mirroring modules.batch_master. Until
SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are set (and the data is backfilled via
scripts/backfill_form_tracking.py) everything stays on Sheets, so nothing
changes behaviour until that one-time setup is done. Sheets writes need the
service account to be an Editor on the sheet.
"""

from __future__ import annotations

import os
from datetime import date

import gspread
from gspread.http_client import BackOffHTTPClient
from google.oauth2.service_account import Credentials

from modules.batch_master import SHEET_ID, SERVICE_ACCOUNT_FILE

FORM_TRACKING_TAB = os.getenv("FORM_TRACKING_TAB", "Form Tracking")

_READ_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
_WRITE_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# Field -> accepted header spellings (case-insensitive).
_FIELD_HEADERS = {
    "email": ("email", "learner email", "e-mail"),
    "form_sent_date": ("form_sent_date", "form sent date", "sent date", "day0", "day 0"),
    "last_reminder_date": ("last_reminder_date", "last reminder date", "last reminder"),
    "status": ("status", "state"),
    "resolved_batch": ("resolved_batch", "resolved batch", "shift batch", "batch name"),
    "enrolled_date": ("enrolled_date", "enrolled date", "added_on", "added on", "eligible_since"),
    "chosen_bucket": ("chosen_bucket", "chosen bucket", "responded bucket", "bucket chosen", "selected bucket"),
    "reminder_count": ("reminder_count", "reminder count", "reminders sent", "no of reminders"),
    "reminder_dates": ("reminder_dates", "reminder dates", "reminders sent on", "all reminders"),
    "shift_not_done_reason": ("shift_not_done_reason", "shift not done reason", "not shifted reason", "reason"),
}

# Fields this module is allowed to write (never email/responded).
# form_sent_date is stamped when the initial invitation is actually sent.
# shift_not_done_reason is written WITHOUT touching status — see dashboard.py's
# "Mark not shifted" button: the learner stays pending_shift and visibly stays
# on the Operations list, now annotated with why, instead of dropping off.
_WRITABLE = ("form_sent_date", "last_reminder_date", "status", "resolved_batch",
             "enrolled_date", "chosen_bucket", "reminder_count", "reminder_dates",
             "shift_not_done_reason")


def _worksheet(write: bool = False):
    scopes = _WRITE_SCOPES if write else _READ_SCOPES
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=scopes)
    ss = gspread.authorize(creds, http_client=BackOffHTTPClient).open_by_key(SHEET_ID)
    return ss.worksheet(FORM_TRACKING_TAB)


def _col_index(header_lower: list[str], field: str):
    for name in _FIELD_HEADERS[field]:
        if name in header_lower:
            return header_lower.index(name)
    return None


def apply_updates(updates_by_email: dict[str, dict[str, str]]) -> dict:
    """Write field updates for the given learners.

    updates_by_email: {email: {'last_reminder_date': '2026-08-31', 'status': 'closed'}}
    Only `_WRITABLE` fields are written. Returns {updated, cells, missing} — the
    same shape from either backend. Routes to Supabase once configured.
    """
    from modules.supabase_client import is_configured as _supabase_configured

    if _supabase_configured():
        return _apply_updates_to_supabase(updates_by_email)
    return _apply_updates_to_sheets(updates_by_email)


def _apply_updates_to_supabase(updates_by_email: dict[str, dict[str, str]]) -> dict:
    """Supabase form_tracking writer. Mirrors the Sheets semantics exactly:
    only updates rows that already exist (never inserts), only writes `_WRITABLE`
    fields, and returns {updated, cells, missing} where `cells` counts the fields
    actually written (one per field, matching the Sheets A1-range count)."""
    from datetime import datetime, timezone

    from modules.supabase_client import get_client as _get_supabase_client

    updates_by_email = {
        (e or "").strip().lower(): f for e, f in updates_by_email.items() if e
    }
    if not updates_by_email:
        return {"updated": 0, "cells": 0, "missing": []}

    client = _get_supabase_client()
    from modules.supabase_client import select_all
    existing_rows = select_all("form_tracking", "email")  # paged (>1000 rows)
    existing = {str(r.get("email") or "").strip().lower() for r in existing_rows}

    updated = 0
    cells = 0
    missing = []
    for email, fields in updates_by_email.items():
        if email not in existing:
            missing.append(email)
            continue
        writable = {f: v for f, v in fields.items() if f in _WRITABLE}
        if not writable:
            continue
        payload = {**writable, "updated_at": datetime.now(timezone.utc).isoformat()}
        client.table("form_tracking").update(payload).eq("email", email).execute()
        updated += 1
        cells += len(writable)
    return {"updated": updated, "cells": cells, "missing": missing}


def _apply_updates_to_sheets(updates_by_email: dict[str, dict[str, str]]) -> dict:
    updates_by_email = {
        (e or "").strip().lower(): f for e, f in updates_by_email.items() if e
    }
    if not updates_by_email:
        return {"updated": 0, "cells": 0, "missing": []}

    ws = _worksheet(write=True)
    values = ws.get_all_values()
    if not values:
        return {"updated": 0, "cells": 0, "missing": list(updates_by_email)}

    header_lower = [h.strip().lower() for h in values[0]]
    email_i = _col_index(header_lower, "email")
    field_col = {f: _col_index(header_lower, f) for f in _WRITABLE}
    if email_i is None:
        raise ValueError("Form Tracking tab has no 'email' column.")

    # email -> 1-based sheet row
    row_of: dict[str, int] = {}
    for r in range(1, len(values)):
        row = values[r]
        email = row[email_i].strip().lower() if email_i < len(row) else ""
        if email:
            row_of[email] = r + 1

    requests = []
    updated = 0
    missing = []
    for email, fields in updates_by_email.items():
        rownum = row_of.get(email)
        if not rownum:
            missing.append(email)
            continue
        wrote_any = False
        for field, value in fields.items():
            ci = field_col.get(field)
            if ci is None:
                continue
            a1 = gspread.utils.rowcol_to_a1(rownum, ci + 1)
            requests.append({"range": a1, "values": [[value]]})
            wrote_any = True
        if wrote_any:
            updated += 1

    if requests:
        ws.batch_update(requests)
    return {"updated": updated, "cells": len(requests), "missing": missing}


def _dedup_emails(emails) -> list[str]:
    """Order-preserving de-dup of a raw email iterable (strip, skip blanks)."""
    wanted = []
    seen = set()
    for e in emails:
        key = str(e or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            wanted.append(str(e).strip())
    return wanted


def add_learners(emails) -> int:
    """Append tracking rows (status=open) for emails not already present.
    Idempotent — used to enrol newly-eligible learners each run. Returns the
    number of rows actually appended. Routes to Supabase once configured.
    """
    from modules.supabase_client import is_configured as _supabase_configured

    if _supabase_configured():
        return _add_learners_to_supabase(emails)
    return _add_learners_to_sheets(emails)


def _add_learners_to_supabase(emails) -> int:
    """Insert status=open rows for emails not already in form_tracking. The email
    PK + ignore_duplicates makes this idempotent; returns rows actually added."""
    from modules.supabase_client import get_client as _get_supabase_client

    wanted = _dedup_emails(emails)
    if not wanted:
        return 0

    client = _get_supabase_client()
    from modules.supabase_client import select_all
    existing_rows = select_all("form_tracking", "email")  # paged (>1000 rows)
    existing = {str(r.get("email") or "").strip().lower() for r in existing_rows}

    today = date.today().isoformat()
    new_rows = [
        {"email": e.strip().lower(), "status": "open", "enrolled_date": today}
        for e in wanted
        if e.lower() not in existing
    ]
    if new_rows:
        client.table("form_tracking").upsert(
            new_rows, on_conflict="email", ignore_duplicates=True
        ).execute()
    return len(new_rows)


def _add_learners_to_sheets(emails) -> int:
    wanted = _dedup_emails(emails)
    if not wanted:
        return 0

    ws = _worksheet(write=True)
    values = ws.get_all_values()
    if not values:
        return 0
    header = [h.strip().lower() for h in values[0]]
    email_i = _col_index(header, "email")
    status_i = _col_index(header, "status")
    enrolled_i = _col_index(header, "enrolled_date")
    if email_i is None:
        raise ValueError("Form Tracking tab has no 'email' column.")

    existing = {
        row[email_i].strip().lower()
        for row in values[1:] if email_i < len(row) and row[email_i].strip()
    }

    today = date.today().isoformat()
    new_rows = []
    for e in wanted:
        if e.lower() in existing:
            continue
        row = [""] * len(header)
        row[email_i] = e
        if status_i is not None:
            row[status_i] = "open"
        if enrolled_i is not None:
            row[enrolled_i] = today
        new_rows.append(row)

    if new_rows:
        ws.append_rows(new_rows, value_input_option="RAW")
    return len(new_rows)


def get_tracking_rows() -> list[dict]:
    """Read every Form Tracking row as a raw dict (unshaped). Callers still pass
    these through modules.elective_schedule.shape_tracking_row(), so the source
    (Sheets vs Supabase) is invisible to them. Routes to Supabase once configured.
    """
    from modules.supabase_client import is_configured as _supabase_configured

    if _supabase_configured():
        return _get_tracking_rows_from_supabase()
    return _get_tracking_rows_from_sheets()


def _get_tracking_rows_from_sheets() -> list[dict]:
    return _worksheet(write=False).get_all_records()


def _get_tracking_rows_from_supabase() -> list[dict]:
    """Supabase form_tracking rows. Column names are the canonical field names,
    which shape_tracking_row() already accepts via its alias lists, so no
    remapping is needed here."""
    from modules.supabase_client import select_all

    return select_all("form_tracking", "*")  # paged (>1000 rows)
