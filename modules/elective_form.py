"""
Google Form builder for Neovarsity Elective Bucket Selection.

Flow:
    Program
        -> Academy / DSML
            -> Track
                -> Available bucket selection

This module:
- Creates/updates a Google Form.
- Reads bucket configuration from elective_config.py.
- Does NOT recommend a bucket.
- Does NOT allot a bucket.
- Does NOT send learner communications.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from modules.elective_config import ELECTIVE_CONFIG


load_dotenv(".env")

FORM_ID = os.getenv("ELECTIVE_FORM_ID", "").strip()

OAUTH_TOKEN = "data/oauth_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/forms.responses.readonly",
]


def get_forms_service():
    """Authenticate using the existing OAuth token."""
    token_path = Path(OAUTH_TOKEN)

    if not token_path.exists():
        raise FileNotFoundError(
            f"OAuth token not found: {token_path}"
        )

    credentials = Credentials.from_authorized_user_file(
        token_path,
        SCOPES,
    )

    return build(
        "forms",
        "v1",
        credentials=credentials,
    )


def get_form(service):
    """Fetch the existing test form."""
    if not FORM_ID:
        raise ValueError(
            "ELECTIVE_FORM_ID is not configured in .env"
        )

    return service.forms().get(
        formId=FORM_ID
    ).execute()


def print_form(service):
    """Print the current form structure."""
    form = get_form(service)

    print("=" * 60)
    print("CURRENT FORM")
    print("=" * 60)

    print("FORM ID:", form["formId"])
    print("TITLE:", form["info"]["title"])
    print("REVISION:", form.get("revisionId"))
    print("URL:", form.get("responderUri"))

    print("\nITEMS:")

    for index, item in enumerate(form.get("items", [])):
        print(
            index,
            "|",
            item.get("itemId"),
            "|",
            item.get("title"),
            "|",
            list(item.keys()),
        )


def main():
    service = get_forms_service()

    print("Google Forms authentication: OK")

    print_form(service)


if __name__ == "__main__":
    main()
