"""
Read the graduated / excluded learner list.

A tab (default "excluded sheet") in the Elective workbook lists learners who
must NOT receive the elective form or be processed (e.g. already graduated).

IMPORTANT: that tab is populated by a live =IMPORTRANGE() formula mirroring an
external graduated-learners sheet — it is NOT a manual list. NEVER write/append
to it: a manual cell collides with the formula's spill range and breaks the
whole import (#REF!). To exclude a one-off address (e.g. an operator test
submission), add it to _ALWAYS_EXCLUDE below instead.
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

# Addresses to always exclude, on top of the IMPORTRANGE'd graduated list.
# Sourced from ALWAYS_EXCLUDE_EMAILS (comma-separated) so no personal address is
# hard-coded in this (public) repo — set it in .env locally and in the Streamlit
# secret on cloud. Use for operator/test submissions that must never be counted.
# (The excluded-sheet tab is an IMPORTRANGE formula spill and cannot be written to.)
_ALWAYS_EXCLUDE = {
    e.strip().lower()
    for e in os.getenv("ALWAYS_EXCLUDE_EMAILS", "").split(",")
    if e.strip()
}


def get_excluded_emails() -> set[str]:
    """Return the set of lower-cased emails to exclude. Empty if no tab/config.

    Reads raw values (not get_all_records) so it tolerates blank/duplicate
    header cells that a maintained graduated-learners export often has.
    """
    out: set[str] = set(_ALWAYS_EXCLUDE)
    if not SHEET_ID:
        return out
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    ss = gspread.authorize(creds, http_client=BackOffHTTPClient).open_by_key(SHEET_ID)
    try:
        ws = ss.worksheet(EXCLUDED_TAB)
    except gspread.WorksheetNotFound:
        return out

    values = ws.get_all_values()
    if not values:
        return out

    header = [h.strip().lower() for h in values[0]]
    email_i = next((i for i, h in enumerate(header) if h in _EMAIL_HEADERS), None)
    if email_i is None:
        return out

    for row in values[1:]:
        if email_i < len(row):
            email = row[email_i].strip().lower()
            if email:
                out.add(email)
    return out
