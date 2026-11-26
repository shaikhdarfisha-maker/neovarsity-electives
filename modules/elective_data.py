"""
Read-only learner data reader for Neovarsity Electives.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

import gspread
from gspread.http_client import BackOffHTTPClient
from google.oauth2.service_account import Credentials


SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

SHEET_ID = os.getenv("ELECTIVE_GOOGLE_SHEET_ID", "")

SERVICE_ACCOUNT_FILE = os.getenv(
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "data/service_account.json",
)


def _get_client() -> gspread.Client:
    """Create an authenticated Google Sheets client."""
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

    return gspread.authorize(credentials, http_client=BackOffHTTPClient)


def get_learners(program: str) -> list[dict]:
    """
    Read all learner records for a program ("academy" / "dsml"). READ-ONLY.

    Reads from Supabase when ROSTER_SOURCE=supabase and Supabase is configured
    (and a sync has populated learner_roster); otherwise the live Google Sheets
    tab. See modules/supabase_client.use_supabase_roster().
    """
    program = program.strip().lower()
    if program not in ("academy", "dsml"):
        raise ValueError(f"Unsupported program: {program}")

    from modules.supabase_client import use_supabase_roster

    if use_supabase_roster():
        return _get_learners_from_supabase(program)
    return _get_learners_from_sheets(program)


def _get_learners_from_sheets(program: str) -> list[dict]:
    tab_map = {"academy": "Academy", "dsml": "DSML"}
    client = _get_client()
    spreadsheet = client.open_by_key(SHEET_ID)
    worksheet = spreadsheet.worksheet(tab_map[program])
    return worksheet.get_all_records()


def _get_learners_from_supabase(program: str) -> list[dict]:
    """Rows from learner_roster for one program, reconstructed to the exact dict
    shape get_all_records() returns (the verbatim JSONB `data`). The caller
    (get_all_learners) still stamps _program, but we also set it here so a direct
    caller gets a complete record."""
    from modules.supabase_client import get_client as _get_supabase_client

    client = _get_supabase_client()
    rows = (
        client.table("learner_roster")
        .select("data, program")
        .eq("program", program)
        .execute()
        .data
        or []
    )
    return [{**(r.get("data") or {}), "_program": r.get("program", program)} for r in rows]


def get_all_learners() -> list[dict]:
    """Read learners from both Academy and DSML."""
    learners = []

    for program in ("academy", "dsml"):
        rows = get_learners(program)

        for row in rows:
            row["_program"] = program

        learners.extend(rows)

    return learners
