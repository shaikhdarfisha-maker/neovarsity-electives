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
    Read all learner records for a program.

    program must be:
        academy
        dsml

    This function is READ-ONLY.
    """
    program = program.strip().lower()

    tab_map = {
        "academy": "Academy",
        "dsml": "DSML",
    }

    if program not in tab_map:
        raise ValueError(f"Unsupported program: {program}")

    client = _get_client()
    spreadsheet = client.open_by_key(SHEET_ID)
    worksheet = spreadsheet.worksheet(tab_map[program])

    return worksheet.get_all_records()


def get_all_learners() -> list[dict]:
    """Read learners from both Academy and DSML."""
    learners = []

    for program in ("academy", "dsml"):
        rows = get_learners(program)

        for row in rows:
            row["_program"] = program

        learners.extend(rows)

    return learners
