"""
Batch Master reader + resolver for Neovarsity Electives.

Source of truth: a maintained, APPEND-ONLY tab (default "Batch Master") inside
the existing Elective Google Sheet workbook (ELECTIVE_GOOGLE_SHEET_ID).

Rules honoured here (see project safety rules):
  - This module is READ-ONLY. It never writes, overwrites, or deletes rows.
  - Batch names are typed by a human into the sheet. This code NEVER derives,
    constructs, or templates a batch name — it only looks up the exact cell.
  - 0 matches            -> NO_MAPPING  (caller must STOP and report)
  - 2+ active matches    -> AMBIGUOUS   (caller must STOP and report)
  - exactly 1 match      -> RESOLVED    (returns the literal Batch Name cell)

Lookup key: Program + Persona/Track + Intake + Bucket (+ optional Module Type).
Only rows whose Status is "active" (or blank) are eligible; historical rows are
marked inactive in the sheet and are preserved but never resolved.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

import gspread
from google.oauth2.service_account import Credentials


SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

SHEET_ID = os.getenv("ELECTIVE_GOOGLE_SHEET_ID", "")

BATCH_MASTER_TAB = os.getenv("BATCH_MASTER_TAB", "Batch Master")

SERVICE_ACCOUNT_FILE = os.getenv(
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "data/service_account.json",
)

# Statuses that make a row eligible for resolution. Blank counts as active so a
# freshly-added row is not silently dropped (the validator warns about blanks).
_ACTIVE_STATUSES = {"", "active", "live", "current", "enabled"}


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #

@dataclass
class BatchResolution:
    """Outcome of a batch lookup.

    status is one of: "RESOLVED", "NO_MAPPING", "AMBIGUOUS".
    batch_name is set only when status == "RESOLVED".
    matches holds the eligible rows found (for reporting on AMBIGUOUS).
    """

    status: str
    batch_name: Optional[str]
    reason: str
    matches: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "RESOLVED"


# --------------------------------------------------------------------------- #
# Normalisation helpers (pure)
# --------------------------------------------------------------------------- #

def _norm(value: object) -> str:
    """Lowercase + trim any cell/argument for tolerant comparison."""
    return str(value if value is not None else "").strip().lower()


def _norm_program(value: object) -> str:
    v = _norm(value)
    mapping = {
        "academy": "academy",
        "acd": "academy",
        "nv acd": "academy",
        "dsml": "dsml",
    }
    return mapping.get(v, v)


def _norm_track(value: object) -> str:
    """Map the several spellings of a track to one canonical token.

    The eligibility pipeline emits raw tracks like "Beg", "Intermediate",
    "Advanced", "Int/Adv"; a human typing the sheet may write "Beginner" or
    "Intermediate/Advanced". Both sides pass through here.
    """
    v = _norm(value)
    mapping = {
        "beg": "beginner",
        "beginner": "beginner",
        "intermediate": "intermediate",
        "int": "intermediate",
        "advanced": "advanced",
        "adv": "advanced",
        "int/adv": "intermediate_advanced",
        "intermediate/advanced": "intermediate_advanced",
        "intermediate_advanced": "intermediate_advanced",
        "intermediate & advanced": "intermediate_advanced",
    }
    return mapping.get(v, v)


def _norm_intake(value: object) -> str:
    return _norm(value)


def _norm_bucket(value: object) -> str:
    """Buckets are single tokens like A/B/C or 1/2/3 — compare case-insensitively."""
    return _norm(value)


def _norm_module_type(value: object) -> str:
    return _norm(value)


# --------------------------------------------------------------------------- #
# Row shaping (tolerant header matching)
# --------------------------------------------------------------------------- #

# Each logical field maps to the header spellings we accept in the sheet.
_HEADER_ALIASES = {
    "batch_id": ("batch id", "batch_id", "id"),
    "program": ("program", "prog"),
    "track": ("persona/track", "persona / track", "track", "persona", "persona/ track"),
    "intake": ("intake", "batch/intake", "batch intake"),
    "bucket": ("bucket", "elective bucket"),
    "module_type": ("module type", "module_type", "type", "modules"),
    "batch_name": ("batch name", "batch_name", "name"),
    "status": ("status", "state"),
    "notes": ("notes", "note", "remarks"),
}


def _shape_row(raw: dict) -> dict:
    """Turn a raw sheet record into a flat dict with our canonical field names.

    Header matching is case/space tolerant so "Track" and "Persona/Track" (etc.)
    both resolve to the same field.
    """
    lowered = { _norm(k): v for k, v in raw.items() }

    shaped: dict = {}
    for field_name, aliases in _HEADER_ALIASES.items():
        value = ""
        for alias in aliases:
            if alias in lowered and str(lowered[alias]).strip() != "":
                value = lowered[alias]
                break
        shaped[field_name] = value

    shaped["_raw"] = raw
    return shaped


def _is_active(row: dict) -> bool:
    return _norm(row.get("status")) in _ACTIVE_STATUSES


# --------------------------------------------------------------------------- #
# Pure resolution (no network — unit-testable)
# --------------------------------------------------------------------------- #

def _resolve_from_rows(
    rows: list[dict],
    *,
    program: str,
    track: str,
    intake: str,
    bucket: str,
    module_type: Optional[str] = None,
) -> BatchResolution:
    """Resolve a batch from already-shaped rows. Pure — safe to unit test.

    `rows` are dicts as produced by _shape_row.
    """
    key = (
        _norm_program(program),
        _norm_track(track),
        _norm_intake(intake),
        _norm_bucket(bucket),
    )
    want_module_type = (
        _norm_module_type(module_type) if module_type not in (None, "") else None
    )

    matches: list[dict] = []
    for row in rows:
        if not _is_active(row):
            continue
        row_key = (
            _norm_program(row.get("program")),
            _norm_track(row.get("track")),
            _norm_intake(row.get("intake")),
            _norm_bucket(row.get("bucket")),
        )
        if row_key != key:
            continue
        if want_module_type is not None and \
                _norm_module_type(row.get("module_type")) != want_module_type:
            continue
        matches.append(row)

    key_str = (
        f"program={program!r}, track={track!r}, intake={intake!r}, "
        f"bucket={bucket!r}"
        + (f", module_type={module_type!r}" if want_module_type is not None else "")
    )

    if not matches:
        return BatchResolution(
            status="NO_MAPPING",
            batch_name=None,
            reason=f"No active Batch Master row matches {key_str}.",
            matches=[],
        )

    # Guard: a matched row with a blank Batch Name is unusable — never invent one.
    named = [m for m in matches if str(m.get("batch_name")).strip() != ""]

    if len(named) == 0:
        return BatchResolution(
            status="NO_MAPPING",
            batch_name=None,
            reason=(
                f"Matched {len(matches)} row(s) for {key_str} but the Batch Name "
                "cell is blank. Fill it in the Batch Master tab."
            ),
            matches=matches,
        )

    distinct_names = { str(m.get("batch_name")).strip() for m in named }

    if len(distinct_names) > 1 or len(named) > 1:
        return BatchResolution(
            status="AMBIGUOUS",
            batch_name=None,
            reason=(
                f"{len(named)} active Batch Master rows match {key_str} "
                f"({sorted(distinct_names)}). Deactivate the stale row(s)."
            ),
            matches=named,
        )

    return BatchResolution(
        status="RESOLVED",
        batch_name=str(named[0].get("batch_name")).strip(),
        reason=f"Resolved from Batch Master for {key_str}.",
        matches=named,
    )


# --------------------------------------------------------------------------- #
# Sheet I/O
# --------------------------------------------------------------------------- #

def _get_client() -> gspread.Client:
    """Create an authenticated (read-only) Google Sheets client."""
    if not SHEET_ID:
        raise ValueError("ELECTIVE_GOOGLE_SHEET_ID is not configured.")

    credentials_path = Path(SERVICE_ACCOUNT_FILE)
    if not credentials_path.exists():
        raise FileNotFoundError(
            f"Google service account file not found: {credentials_path}"
        )

    credentials = Credentials.from_service_account_file(
        credentials_path,
        scopes=SCOPES,
    )
    return gspread.authorize(credentials)


def get_batch_master_rows() -> list[dict]:
    """Read all Batch Master rows once and shape them. READ-ONLY.

    Raises gspread.WorksheetNotFound if the tab does not exist yet.
    """
    client = _get_client()
    spreadsheet = client.open_by_key(SHEET_ID)
    worksheet = spreadsheet.worksheet(BATCH_MASTER_TAB)
    return [_shape_row(r) for r in worksheet.get_all_records()]


def resolve_batch(
    *,
    program: str,
    track: str,
    intake: str,
    bucket: str,
    module_type: Optional[str] = None,
    rows: Optional[list[dict]] = None,
) -> BatchResolution:
    """Look up the exact Batch Name for one learner's selection.

    Pass `rows` (from get_batch_master_rows()) to reuse a single bulk fetch
    across many learners; otherwise this fetches the tab itself.
    """
    if rows is None:
        rows = get_batch_master_rows()
    return _resolve_from_rows(
        rows,
        program=program,
        track=track,
        intake=intake,
        bucket=bucket,
        module_type=module_type,
    )


# --------------------------------------------------------------------------- #
# Manual smoke test:
#   python3 -m modules.batch_master academy Intermediate Sep26 B
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    if len(sys.argv) < 5:
        print(
            "usage: python3 -m modules.batch_master "
            "<program> <track> <intake> <bucket> [module_type]"
        )
        raise SystemExit(2)

    _program, _track, _intake, _bucket = sys.argv[1:5]
    _module_type = sys.argv[5] if len(sys.argv) > 5 else None

    result = resolve_batch(
        program=_program,
        track=_track,
        intake=_intake,
        bucket=_bucket,
        module_type=_module_type,
    )
    print("STATUS:     ", result.status)
    print("BATCH NAME: ", result.batch_name)
    print("REASON:     ", result.reason)
    if result.status == "AMBIGUOUS":
        for m in result.matches:
            print("  -", m.get("batch_name"))
