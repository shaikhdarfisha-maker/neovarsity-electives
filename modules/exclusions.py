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
# Static policy-learner exclusion list — a one-time snapshot (not live), kept in
# a local file of one-email-per-line ('#' lines ignored). These learners (from
# the Policy + Autofinalise Tracker) are never invited to electives, alongside
# the graduated list. Gitignored (PII), so it stays on the machine that runs the
# job rather than in the repo; override the path with POLICY_EXCLUDE_FILE.
POLICY_EXCLUDE_FILE = os.getenv("POLICY_EXCLUDE_FILE", "data/policy_excluded_emails.txt")


def _load_policy_excludes() -> set[str]:
    """Lower-cased emails from the static policy file; empty set if absent."""
    out: set[str] = set()
    try:
        with open(POLICY_EXCLUDE_FILE) as fh:
            for line in fh:
                e = line.strip().lower()
                if e and not e.startswith("#"):
                    out.add(e)
    except FileNotFoundError:
        pass
    return out


_ALWAYS_EXCLUDE = {
    e.strip().lower()
    for e in os.getenv("ALWAYS_EXCLUDE_EMAILS", "").split(",")
    if e.strip()
}


def get_excluded_emails() -> set[str]:
    """Return the set of lower-cased emails to exclude.

    Three sources, always unioned: the env ALWAYS_EXCLUDE_EMAILS, the local
    policy file, and the graduated list. The graduated list comes from Supabase
    (excluded_emails table) when ROSTER_SOURCE=supabase and configured, else from
    the live Google Sheets "excluded sheet" IMPORTRANGE tab.
    """
    from modules.supabase_client import use_supabase_roster

    out: set[str] = set(_ALWAYS_EXCLUDE) | _load_policy_excludes()
    if use_supabase_roster():
        return out | _get_excluded_from_supabase()
    return out | _get_excluded_from_sheets()


def _get_excluded_from_supabase() -> set[str]:
    """Lower-cased emails from the excluded_emails table (graduated list)."""
    from modules.supabase_client import get_client as _get_supabase_client

    client = _get_supabase_client()
    rows = client.table("excluded_emails").select("email").execute().data or []
    return {str(r.get("email") or "").strip().lower() for r in rows if r.get("email")}


def _get_excluded_from_sheets() -> set[str]:
    """Lower-cased emails from the "excluded sheet" IMPORTRANGE tab. Reads raw
    values (not get_all_records) to tolerate blank/duplicate header cells."""
    out: set[str] = set()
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
