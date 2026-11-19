"""
Bridge Streamlit Cloud secrets -> the files/env the elective modules expect.

Locally this is a NO-OP: the modules read `.env` and the `data/*.json` credential
files that already exist. On Streamlit Community Cloud those files don't exist,
so we materialize them from `st.secrets` (set in the app's Secrets manager)
BEFORE any `modules.*` import reads os.getenv / opens a credential file.

Import this module FIRST in dashboard.py, before importing `modules.*`.

Expected secret keys (see .streamlit/secrets.toml.example):
  ELECTIVE_GOOGLE_SHEET_ID, ELECTIVE_FORM_ID, FORM_TRACKING_GID,
  ELECTIVE_INTAKE, GMAIL_DAILY_CAP, GMAIL_SENDER,
  SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY  (plain values)
  service_account_json  (full service-account JSON — for Google Sheets)
  oauth_token_json      (full OAuth token JSON — for reading Google Form responses)
  gmail_token_json       (full OAuth token JSON — for SENDING reminder email;
                          previously missing here, which meant the dashboard's
                          "Send emails now" buttons had no way to actually
                          authenticate on Streamlit Cloud — fixed alongside the
                          Supabase/Batch Master migration since this file was
                          already being touched for that)
"""

from __future__ import annotations

import json
import os
import pathlib

_ENV_KEYS = (
    "ELECTIVE_GOOGLE_SHEET_ID",
    "ELECTIVE_FORM_ID",
    "FORM_TRACKING_GID",
    "ELECTIVE_INTAKE",
    "GMAIL_DAILY_CAP",
    "GMAIL_SENDER",
    "ELECTIVE_FORM_URL",
    "EXCLUDED_TAB",
    "FORM_TRACKING_TAB",
    "ALWAYS_EXCLUDE_EMAILS",
    "DASHBOARD_PASSWORD",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
)


def _materialize() -> None:
    try:
        import streamlit as st
    except Exception:
        return
    # Accessing st.secrets with no secrets configured raises — treat as local.
    try:
        secrets = st.secrets
        if len(secrets) == 0:
            return
    except Exception:
        return

    pathlib.Path("data").mkdir(exist_ok=True)

    for key in _ENV_KEYS:
        if key in secrets and not os.getenv(key):
            os.environ[key] = str(secrets[key])

    def _write_json(secret_key: str, path: str, env_key: str | None = None) -> None:
        if secret_key not in secrets:
            return
        value = secrets[secret_key]
        content = value if isinstance(value, str) else json.dumps(dict(value))
        target = pathlib.Path(path)
        # Never clobber a real local credential file — only write on cloud where
        # it doesn't exist. (Prevents corrupting local data/*.json when a
        # secrets.toml happens to be present during local dev.)
        if not target.exists():
            target.write_text(content)
        if env_key:
            os.environ.setdefault(env_key, path)

    # Google Sheets (read) — service account.
    _write_json("service_account_json", "data/service_account.json",
                "GOOGLE_SERVICE_ACCOUNT_JSON")
    # Google Forms (read responses) — OAuth token at the fixed path elective_form expects.
    _write_json("oauth_token_json", "data/oauth_token.json")
    # Gmail (SEND reminder/invite email) — previously missing; see module docstring.
    _write_json("gmail_token_json", "data/gmail_token.json", "GMAIL_OAUTH_TOKEN")


_materialize()
