"""
Batch Master reader + resolver for Neovarsity Electives.

Source of truth: two maintained, APPEND-ONLY tabs inside the Elective workbook:
  - "Academy - Batch Master"
  - "DSML - Batch Master"

Each tab uses a GROUPED layout: one batch = a header row carrying
Program / Persona-Track / Intake / Bucket / Batch Name / Status, followed by
module-name rows that leave those columns blank. Only the header row (the row
that has a Batch Name) matters for resolution, so we keep those and ignore the
module/date continuation rows.

Rules honoured here:
  - READ-ONLY. Never writes/overwrites/deletes rows.
  - Batch names are human-typed. This code NEVER derives/constructs a name —
    it only looks up the exact Batch Name cell.
  - 0 matches            -> NO_MAPPING  (caller must STOP and report)
  - 2+ active matches    -> AMBIGUOUS   (caller must STOP and report)
  - exactly 1 match      -> RESOLVED    (returns the literal Batch Name cell)

Lookup key: Program + Persona/Track + Intake + Bucket, where:
  - Persona/Track cells can list several base tracks ("Beginner/Intermediate",
    "Intermediate/Advanced"); a learner matches if their base track is one of
    them (set intersection).
  - Academy Bucket A additionally splits into Fullstack vs Backend (encoded in
    the track label, e.g. "Advanced - Backend"); the caller passes the learner's
    flavor and it must match. Other buckets/programs ignore flavor.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

import gspread
from gspread.http_client import BackOffHTTPClient
from google.oauth2.service_account import Credentials


SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

SHEET_ID = os.getenv("ELECTIVE_GOOGLE_SHEET_ID", "")

# Per-program Batch Master tabs (program key -> tab title).
BATCH_MASTER_TABS = {
    "academy": os.getenv("ACADEMY_BATCH_MASTER_TAB", "Academy - Batch Master"),
    "dsml": os.getenv("DSML_BATCH_MASTER_TAB", "DSML - Batch Master"),
}

SERVICE_ACCOUNT_FILE = os.getenv(
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "data/service_account.json",
)

_ACTIVE_STATUSES = {"", "active", "live", "current", "enabled"}


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #

@dataclass
class BatchResolution:
    status: str  # "RESOLVED" | "NO_MAPPING" | "AMBIGUOUS"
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
    return str(value if value is not None else "").strip().lower()


def _norm_program(value: object) -> str:
    v = _norm(value)
    return {"academy": "academy", "acd": "academy", "nv acd": "academy", "dsml": "dsml"}.get(v, v)


def _norm_intake(value: object) -> str:
    return _norm(value)


def _norm_bucket(value: object) -> str:
    return _norm(value)


# Base academy/dsml persona tokens (flavor-independent).
_BASE_TRACK_MAP = {
    "beg": "beginner",
    "beginner": "beginner",
    "intermediate": "intermediate",
    "int": "intermediate",
    "advanced": "advanced",
    "adv": "advanced",
}

# Kept for backward-compat (imported by batch_master_validate).
def _norm_track(value: object) -> str:
    v = _norm(value)
    mapping = {
        "beg": "beginner", "beginner": "beginner",
        "intermediate": "intermediate", "int": "intermediate",
        "advanced": "advanced", "adv": "advanced",
        "int/adv": "intermediate_advanced",
        "intermediate/advanced": "intermediate_advanced",
        "intermediate_advanced": "intermediate_advanced",
    }
    return mapping.get(v, v)


def _track_base_set(label: object) -> set[str]:
    """Parse a track label into its set of base tokens (beginner/intermediate/advanced).

    Handles combined labels ("Beginner/Intermediate", "Intermediate/Advanced",
    "Int/Adv") and strips any Fullstack/Backend flavor qualifier first.
    """
    s = str(label or "")
    # Drop a trailing flavor qualifier like " - Fullstack" / " - Backend".
    s = re.sub(r"[-–].*(full\s*stack|back\s*end).*$", "", s, flags=re.I)
    out: set[str] = set()
    for part in re.split(r"[/,_]| and | & ", s):
        p = part.strip().lower()
        if p in _BASE_TRACK_MAP:
            out.add(_BASE_TRACK_MAP[p])
    return out


def _flavor_of(label: object) -> Optional[str]:
    """Return 'fullstack' / 'backend' if the label carries that flavor, else None."""
    s = re.sub(r"[\s\-_]", "", str(label or "").lower())
    if "fullstack" in s:
        return "fullstack"
    if "backend" in s:
        return "backend"
    return None


def _norm_flavor(value: object) -> Optional[str]:
    f = _flavor_of(value)
    if f:
        return f
    v = _norm(value)
    return v or None


# --------------------------------------------------------------------------- #
# Row shaping (tolerant header matching)
# --------------------------------------------------------------------------- #

_HEADER_ALIASES = {
    "program": ("program", "prog"),
    "track": ("persona/track", "persona / track", "track", "persona"),
    "intake": ("intake", "batch/intake", "batch intake"),
    "bucket": ("bucket", "elective bucket"),
    "batch_name": ("batch name", "batch_name", "name"),
    "status": ("status", "state"),
    "notes": ("notes", "note", "remarks"),
}


def _shape_row(raw: dict) -> dict:
    """Flatten a raw sheet record into canonical field names (tolerant headers)."""
    lowered = {_norm(k): v for k, v in raw.items()}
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
    flavor: Optional[str] = None,
) -> BatchResolution:
    """Resolve a batch from already-shaped header rows. Pure — safe to unit test."""
    want_program = _norm_program(program)
    want_intake = _norm_intake(intake)
    want_bucket = _norm_bucket(bucket)
    learner_bases = _track_base_set(track)
    want_flavor = _norm_flavor(flavor)
    flavor_relevant = want_program == "academy" and want_bucket == "a"

    matches: list[dict] = []
    for row in rows:
        if not _is_active(row):
            continue
        if _norm_program(row.get("program")) != want_program:
            continue
        if _norm_intake(row.get("intake")) != want_intake:
            continue
        if _norm_bucket(row.get("bucket")) != want_bucket:
            continue
        row_bases = _track_base_set(row.get("track"))
        if not (learner_bases & row_bases):
            continue
        if flavor_relevant:
            row_flavor = _flavor_of(row.get("track"))
            if row_flavor is not None:
                # A flavored batch requires a known, matching learner flavor.
                if want_flavor is None or want_flavor != row_flavor:
                    continue
        matches.append(row)

    key_str = (
        f"program={program!r}, track={track!r}, intake={intake!r}, bucket={bucket!r}"
        + (f", flavor={flavor!r}" if flavor_relevant else "")
    )

    if not matches:
        return BatchResolution(
            "NO_MAPPING", None,
            f"No active Batch Master row matches {key_str}.", [],
        )

    named = [m for m in matches if str(m.get("batch_name")).strip() != ""]
    if not named:
        return BatchResolution(
            "NO_MAPPING", None,
            f"Matched {len(matches)} row(s) for {key_str} but the Batch Name cell is blank.",
            matches,
        )

    distinct = {str(m.get("batch_name")).strip() for m in named}
    if len(named) > 1 or len(distinct) > 1:
        return BatchResolution(
            "AMBIGUOUS", None,
            f"{len(named)} active Batch Master rows match {key_str} ({sorted(distinct)}). "
            "Deactivate the stale row(s).",
            named,
        )

    return BatchResolution(
        "RESOLVED", str(named[0].get("batch_name")).strip(),
        f"Resolved from Batch Master for {key_str}.", named,
    )


# --------------------------------------------------------------------------- #
# Sheet I/O
# --------------------------------------------------------------------------- #

def _get_client() -> gspread.Client:
    if not SHEET_ID:
        raise ValueError("ELECTIVE_GOOGLE_SHEET_ID is not configured.")
    credentials_path = Path(SERVICE_ACCOUNT_FILE)
    if not credentials_path.exists():
        raise FileNotFoundError(f"Google service account file not found: {credentials_path}")
    credentials = Credentials.from_service_account_file(credentials_path, scopes=SCOPES)
    return gspread.authorize(credentials, http_client=BackOffHTTPClient)


def get_batch_master_rows() -> list[dict]:
    """Read both per-program Batch Master tabs and return their batch HEADER rows.

    A header row is one with a non-empty Batch Name; the module/date continuation
    rows below it (blank Program/Track/Intake/Bucket) are skipped. READ-ONLY.
    """
    client = _get_client()
    spreadsheet = client.open_by_key(SHEET_ID)

    out: list[dict] = []
    for tab in BATCH_MASTER_TABS.values():
        try:
            worksheet = spreadsheet.worksheet(tab)
        except gspread.WorksheetNotFound:
            continue
        for raw in worksheet.get_all_records():
            shaped = _shape_row(raw)
            if str(shaped.get("batch_name")).strip():
                out.append(shaped)
    return out


def resolve_batch(
    *,
    program: str,
    track: str,
    intake: str,
    bucket: str,
    flavor: Optional[str] = None,
    rows: Optional[list[dict]] = None,
) -> BatchResolution:
    """Look up the exact Batch Name for one learner's selection.

    Pass `flavor` ('fullstack'/'backend') for Academy Bucket A learners; ignored
    otherwise. Pass `rows` (from get_batch_master_rows()) to reuse a bulk fetch.
    """
    if rows is None:
        rows = get_batch_master_rows()
    return _resolve_from_rows(
        rows, program=program, track=track, intake=intake, bucket=bucket, flavor=flavor,
    )


# --------------------------------------------------------------------------- #
# Manual smoke test:
#   python3 -m modules.batch_master academy Intermediate Sep26 A fullstack
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    if len(sys.argv) < 5:
        print("usage: python3 -m modules.batch_master <program> <track> <intake> <bucket> [flavor]")
        raise SystemExit(2)
    _program, _track, _intake, _bucket = sys.argv[1:5]
    _flavor = sys.argv[5] if len(sys.argv) > 5 else None
    result = resolve_batch(
        program=_program, track=_track, intake=_intake, bucket=_bucket, flavor=_flavor,
    )
    print("STATUS:     ", result.status)
    print("BATCH NAME: ", result.batch_name)
    print("REASON:     ", result.reason)
    if result.status == "AMBIGUOUS":
        for m in result.matches:
            print("  -", m.get("batch_name"))
