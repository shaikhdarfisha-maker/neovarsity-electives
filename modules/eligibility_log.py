"""
Eligibility Log (phase 4): an append-only record of every eligibility decision.

One row per learner per run, so a person can see why someone was ELIGIBLE,
NOT_READY or sent to NEEDS_REVIEW, and which Power BI modules decided it.

Design rules:
  * APPEND ONLY. Rows are never edited or deleted by code. A new run adds new rows.
  * It is separate from Form Tracking. Form Tracking has one row per learner who
    was sent a form. The log covers every learner, every run.
  * One run id per run. A run id that is already in the log is refused, so a
    repeated command cannot write the same run twice.
  * Dry run is the default everywhere. Nothing is written to a sheet or to
    Supabase unless the caller asks for it.

Backends mirror modules/form_tracking.py: Supabase once it is configured,
otherwise the "Eligibility Log" tab of the Elective Google Sheet.

Columns form_trigger and allowed_buckets are reserved for the form trigger and
bucket steps and stay blank until those are built.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from typing import Dict, Iterable, List, Optional

from modules.elective_eligibility_v2 import ModuleRecord, check_eligibility_v2
from modules.elective_buckets_v2 import plan_with_history
from modules.module_mapping import Registry, load_registry

ELIGIBILITY_LOG_TAB = os.getenv("ELIGIBILITY_LOG_TAB", "Eligibility Log")
SUPABASE_TABLE = "eligibility_log"
RUNS_SUPABASE_TABLE = "eligibility_runs"

LOG_COLUMNS = [
    "run_id",
    "processed_at",
    "email",
    "program",
    "track",
    "curriculum_version",
    "status",
    "reason",
    "form_trigger",
    "allowed_buckets",
    "evidence_json",
]


def new_run_id(now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    return now.strftime("run-%Y%m%d-%H%M%S")


# --------------------------------------------------------------------------- #
# Building rows (pure, no I/O)
# --------------------------------------------------------------------------- #

def build_log_rows(
    learners: Iterable[dict],
    records_by_email: Dict[str, List[ModuleRecord]],
    registry: Optional[Registry] = None,
    run_id: Optional[str] = None,
    processed_at: Optional[datetime] = None,
    require_curriculum: bool = True,
) -> List[dict]:
    """One log row per learner. Reads nothing and writes nothing."""
    registry = registry or load_registry()
    processed_at = processed_at or datetime.now()
    run_id = run_id or new_run_id(processed_at)

    rows = []
    for learner in learners:
        email = str(learner.get("email") or "").strip().lower()
        decision = check_eligibility_v2(
            learner,
            records_by_email.get(email),
            registry,
            require_curriculum=require_curriculum,
        )
        result = decision.result
        curriculum = decision.evidence.get("curriculum", {}).get("version", "")
        plan, done = plan_with_history(
            result.program, result.status, records_by_email.get(email), curriculum
        )
        if done:
            decision.evidence["default_bucket_completed"] = done
        decision.evidence["buckets"] = {
            "allowed": plan.allowed_buckets, "default": plan.default_bucket, "note": plan.reason,
        }
        rows.append({
            "run_id": run_id,
            "processed_at": processed_at.strftime("%Y-%m-%d %H:%M:%S"),
            "email": email,
            "program": result.program,
            "track": result.track,
            "curriculum_version": curriculum,
            "status": result.status,
            "reason": result.reason,
            "form_trigger": plan.form_trigger,
            "allowed_buckets": ",".join(plan.allowed_buckets),
            "evidence_json": json.dumps(
                decision.evidence, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            ),
        })
    return rows


def needs_review(rows: Iterable[dict]) -> List[dict]:
    """The review queue: rows whose status is NEEDS_REVIEW."""
    return [r for r in rows if str(r.get("status")) == "NEEDS_REVIEW"]


def summarise(rows: Iterable[dict]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return counts


# --------------------------------------------------------------------------- #
# Local file (dry run)
# --------------------------------------------------------------------------- #

def write_csv(rows: List[dict], path: str) -> str:
    """Write rows to a local CSV (the data/ folder is git-ignored: it holds emails)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


# --------------------------------------------------------------------------- #
# Appending (explicit only)
# --------------------------------------------------------------------------- #

class DuplicateRun(Exception):
    """The run id is already in the log."""


def append_rows(rows: List[dict]) -> dict:
    """
    Append rows to the log. Routes to Supabase once configured, else Google Sheets.
    Refuses a run id that is already in the log. Returns {"backend", "written"}.
    """
    if not rows:
        return {"backend": "none", "written": 0}

    from modules.supabase_client import is_configured as _supabase_configured

    if _supabase_configured():
        return _append_to_supabase(rows)
    return _append_to_sheets(rows)


def _run_ids(rows: List[dict]) -> set:
    return {r["run_id"] for r in rows}


def _sheet(write: bool):
    import gspread
    from gspread.http_client import BackOffHTTPClient
    from google.oauth2.service_account import Credentials

    from modules.batch_master import SERVICE_ACCOUNT_FILE, SHEET_ID

    scopes = (
        ["https://www.googleapis.com/auth/spreadsheets"]
        if write
        else ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    )
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=scopes)
    return gspread.authorize(creds, http_client=BackOffHTTPClient).open_by_key(SHEET_ID)


def _append_to_sheets(rows: List[dict]) -> dict:
    import gspread

    spreadsheet = _sheet(write=True)
    try:
        ws = spreadsheet.worksheet(ELIGIBILITY_LOG_TAB)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(ELIGIBILITY_LOG_TAB, rows=2000, cols=len(LOG_COLUMNS))
        ws.append_row(LOG_COLUMNS, value_input_option="RAW")

    values = ws.get_all_values()
    header = values[0] if values else []
    if header != LOG_COLUMNS:
        raise ValueError(
            f"The {ELIGIBILITY_LOG_TAB!r} tab has unexpected headers {header!r}. "
            "Refusing to append so existing data is not mixed up."
        )
    existing = {row[0] for row in values[1:] if row}
    clash = _run_ids(rows) & existing
    if clash:
        raise DuplicateRun(f"Run already logged: {sorted(clash)}")

    ws.append_rows(
        [[str(row.get(col, "")) for col in LOG_COLUMNS] for row in rows],
        value_input_option="RAW",
    )
    return {"backend": "sheets", "written": len(rows)}


def _append_to_supabase(rows: List[dict]) -> dict:
    from modules.supabase_client import get_client

    client = get_client()
    run_ids = sorted(_run_ids(rows))
    found = (
        client.table(SUPABASE_TABLE).select("run_id").in_("run_id", run_ids).limit(1).execute().data
    )
    if found:
        raise DuplicateRun(f"Run already logged: {run_ids}")

    payload = [{col: row.get(col, "") for col in LOG_COLUMNS} for row in rows]
    for start in range(0, len(payload), 500):
        client.table(SUPABASE_TABLE).insert(payload[start:start + 500]).execute()
    return {"backend": "supabase", "written": len(rows)}


# --------------------------------------------------------------------------- #
# Run-level metadata (one row per run) — Supabase only.
#
# Consumed by the web admin UI (web/) for its "engine + export-age" strip and
# run-history view, so the browser never has to run Python. The per-learner log
# above keeps its Google Sheets fallback; this convenience table does not — when
# Supabase is not configured, record_run() is a no-op and returns backend "none".
# --------------------------------------------------------------------------- #

def record_run(
    run_id: str,
    processed_at: str,
    engine: str,
    counts: Dict[str, int],
    export_file: Optional[str] = None,
    export_at: Optional[str] = None,
) -> dict:
    """
    Record (upsert) one run's metadata in Supabase. Idempotent on run_id, so
    re-recording the same run just overwrites it (unlike append_rows, which
    refuses a duplicate run). No-op when Supabase is not configured.

    Never raises: run metadata is a convenience for the web UI, so a failure
    here must not fail the daily job that already wrote the per-learner log.
    Returns {"backend", "run_id"}.
    """
    try:
        from modules.supabase_client import is_configured as _supabase_configured

        if not _supabase_configured():
            return {"backend": "none", "run_id": run_id}

        from modules.supabase_client import get_client

        payload = {
            "run_id": run_id,
            "processed_at": processed_at,
            "engine": engine,
            "export_file": export_file or "",
            "export_at": export_at or "",
            "total": sum(counts.values()),
            "needs_review": int(counts.get("NEEDS_REVIEW", 0)),
            "status_counts": json.dumps(counts, sort_keys=True, ensure_ascii=False),
        }
        get_client().table(RUNS_SUPABASE_TABLE).upsert(
            payload, on_conflict="run_id"
        ).execute()
        return {"backend": "supabase", "run_id": run_id}
    except Exception:  # noqa: BLE001
        return {"backend": "error", "run_id": run_id}


def read_latest_run_meta() -> Optional[dict]:
    """
    The most recent run's metadata row, or None if there is none / Supabase is
    not configured. Never raises: the UI must keep working before the first run.
    """
    try:
        from modules.supabase_client import is_configured as _supabase_configured

        if not _supabase_configured():
            return None

        from modules.supabase_client import get_client

        rows = (
            get_client().table(RUNS_SUPABASE_TABLE).select("*")
            .order("processed_at", desc=True).limit(1).execute().data
        )
        return rows[0] if rows else None
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# Reading (for the dashboard review queue)
# --------------------------------------------------------------------------- #

def read_latest_run() -> List[dict]:
    """
    Rows of the most recent run in the log, or [] if there is no log yet.
    Never raises: the dashboard must keep working before the first run.
    """
    try:
        from modules.supabase_client import is_configured as _supabase_configured

        if _supabase_configured():
            from modules.supabase_client import get_client

            client = get_client()
            latest = (
                client.table(SUPABASE_TABLE).select("run_id")
                .order("processed_at", desc=True).limit(1).execute().data
            )
            if not latest:
                return []
            return (
                client.table(SUPABASE_TABLE).select("*")
                .eq("run_id", latest[0]["run_id"]).execute().data or []
            )

        import gspread

        try:
            ws = _sheet(write=False).worksheet(ELIGIBILITY_LOG_TAB)
        except gspread.WorksheetNotFound:
            return []
        records = ws.get_all_records()
        if not records:
            return []
        latest_run = records[-1]["run_id"]
        return [r for r in records if r["run_id"] == latest_run]
    except Exception:  # noqa: BLE001
        return []
