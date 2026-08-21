"""
Populate the existing Neovarsity Elective test form.

The section skeleton already exists.
This script inserts questions at exact positions so that
each question belongs to the intended section.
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

TOKEN_PATH = Path("data/oauth_token.json")

SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/forms.responses.readonly",
]


def get_service():
    credentials = Credentials.from_authorized_user_file(
        TOKEN_PATH,
        SCOPES,
    )

    return build(
        "forms",
        "v1",
        credentials=credentials,
    )


def make_question(title, options, description=None):
    item = {
        "title": title,
        "questionItem": {
            "question": {
                "required": True,
                "choiceQuestion": {
                    "type": "RADIO",
                    "options": [
                        {"value": option}
                        for option in options
                    ],
                    "shuffle": False,
                },
            }
        },
    }

    if description:
        item["description"] = description

    return item


def main():
    service = get_service()

    # ------------------------------------------------------------
    # Read current form first
    # ------------------------------------------------------------

    form = service.forms().get(
        formId=FORM_ID
    ).execute()

    print("CURRENT REVISION:", form["revisionId"])
    print("CURRENT ITEMS:", len(form.get("items", [])))

    # ------------------------------------------------------------
    # We expect exactly the 7 sections we created.
    # ------------------------------------------------------------

    if len(form.get("items", [])) != 7:
        raise RuntimeError(
            "Expected exactly 7 existing sections. "
            "Refusing to modify the form."
        )

    # ------------------------------------------------------------
    # Build requests in REVERSE insertion order.
    #
    # This is important because inserting at a lower index shifts
    # everything after it.
    # ------------------------------------------------------------

    requests = []

    academy = ELECTIVE_CONFIG["academy"]
    dsml = ELECTIVE_CONFIG["dsml"]

    # ------------------------------------------------------------
    # DSML INT/ADV bucket question
    # Section currently at index 6
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your elective bucket",
                [
                    "Bucket 1",
                    "Bucket 2",
                    "Bucket 3",
                ],
                (
                    "Please select the elective bucket you want "
                    "to be allotted."
                ),
            ),
            "location": {"index": 7},
        }
    })

    # ------------------------------------------------------------
    # DSML BEGINNER bucket question
    # Section currently at index 5
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your elective bucket",
                [
                    "Bucket 1",
                    "Bucket 2",
                ],
                (
                    "Please select the elective bucket you want "
                    "to be allotted."
                ),
            ),
            "location": {"index": 6},
        }
    })

    # ------------------------------------------------------------
    # DSML TRACK question
    # Section currently at index 1.
    #
    # We place it AFTER the DSML Track page break.
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your DSML track",
                [
                    "Beginner",
                    "Int/Adv",
                ],
            ),
            "location": {"index": 2},
        }
    })

    # ------------------------------------------------------------
    # ACADEMY ADVANCED bucket question
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your elective bucket",
                [
                    "Bucket 1",
                    "Bucket 2",
                ],
                (
                    "Please select the elective bucket you want "
                    "to be allotted."
                ),
            ),
            "location": {"index": 5},
        }
    })

    # ------------------------------------------------------------
    # ACADEMY INTERMEDIATE bucket question
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your elective bucket",
                [
                    "Bucket A",
                    "Bucket B",
                    "Bucket C",
                ],
                (
                    "Please select the elective bucket you want "
                    "to be allotted."
                ),
            ),
            "location": {"index": 4},
        }
    })

    # ------------------------------------------------------------
    # ACADEMY BEGINNER bucket question
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your elective bucket",
                [
                    "Bucket A",
                    "Bucket B",
                    "Bucket C",
                ],
                (
                    "Please select the elective bucket you want "
                    "to be allotted."
                ),
            ),
            "location": {"index": 3},
        }
    })

    # ------------------------------------------------------------
    # ACADEMY TRACK question
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your Academy track",
                [
                    "Beginner",
                    "Intermediate",
                    "Advanced",
                ],
            ),
            "location": {"index": 1},
        }
    })

    # ------------------------------------------------------------
    # PROGRAM question
    # ------------------------------------------------------------

    requests.append({
        "createItem": {
            "item": make_question(
                "Select your program",
                [
                    "Academy",
                    "DSML",
                ],
            ),
            "location": {"index": 0},
        }
    })

    print("REQUESTS:", len(requests))
    print()
    print("Writing questions...")

    result = service.forms().batchUpdate(
        formId=FORM_ID,
        body={
            "requests": requests,
        },
    ).execute()

    print("SUCCESS")
    print("NEW REVISION:", result["writeControl"]["requiredRevisionId"])


if __name__ == "__main__":
    main()
