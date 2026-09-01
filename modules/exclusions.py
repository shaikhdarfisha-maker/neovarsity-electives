"""
Read the graduated / excluded learner list.

An append-only tab (default "Excluded") in the Elective workbook lists learners
who must NOT receive the elective form or be processed (e.g. already graduated).
Add rows to exclude more learners over time — no code change needed.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

import gspread
from gspread.http_client import BackOffHTTPClient
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
SHEET_ID = os.getenv("ELECTIVE_GOOGLE_SHEET_ID", "")
SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "data/service_account.json")
EXCLUDED_TAB = os.getenv("EXCLUDED_TAB", "excluded sheet")

_EMAIL_HEADERS = {"email", "learner email", "e-mail"}


def get_excluded_emails() -> set[str]:
    """Return the set of lower-cased emails to exclude. Empty if no tab/config.

    Reads raw values (not get_all_records) so it tolerates blank/duplicate
    header cells that a maintained graduated-learners export often has.
    """
    if not SHEET_ID:
        return set()
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    ss = gspread.authorize(creds, http_client=BackOffHTTPClient).open_by_key(SHEET_ID)
    try:
        ws = ss.worksheet(EXCLUDED_TAB)
    except gspread.WorksheetNotFound:
        return set()

    values = ws.get_all_values()
    if not values:
        return set()

    header = [h.strip().lower() for h in values[0]]
    email_i = next((i for i, h in enumerate(header) if h in _EMAIL_HEADERS), None)
    if email_i is None:
        return set()

    out: set[str] = set()
    for row in values[1:]:
        if email_i < len(row):
            email = row[email_i].strip().lower()
            if email:
                out.add(email)
    return out
