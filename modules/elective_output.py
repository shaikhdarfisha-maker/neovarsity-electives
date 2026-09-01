"""
Build the Neovarsity Elective form-eligibility output.

This module:
- Reads learner data from elective_data.py
- Checks eligibility using elective_engine.py
- Gets all configured bucket options for the learner
- Does NOT recommend a bucket
- Does NOT assign a bucket
- Does NOT send forms
- Does NOT write to Google Sheets

Flow:
1. Eligible learner receives Google Form.
2. All configured buckets for their track are shown.
3. Learner selects a bucket.
4. Selected bucket is assigned later.
5. If there is no valid selection, the default bucket is used.
"""

from __future__ import annotations

from collections import Counter
import os
from typing import Any

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from modules.elective_response import get_answer, get_email, get_selected_bucket

from modules.elective_data import get_all_learners
from modules.elective_engine import check_eligibility, classify_academy_flavor
from modules.exclusions import get_excluded_emails
from modules.elective_bucket import get_bucket_options


def _fetch_all_responses() -> list[dict[str, Any]]:
    """Fetch ALL Google Form responses, following pagination.

    Without paging, responses beyond the first page are silently dropped once
    the form has enough submissions — so always page through nextPageToken.
    """
    load_dotenv('.env')

    credentials = Credentials.from_authorized_user_file(
        'data/oauth_token.json',
        ['https://www.googleapis.com/auth/forms.responses.readonly'],
    )
    service = build('forms', 'v1', credentials=credentials)
    form_id = os.getenv('ELECTIVE_FORM_ID')

    out: list[dict[str, Any]] = []
    page_token = None
    while True:
        resp = service.forms().responses().list(
            formId=form_id, pageToken=page_token,
        ).execute()
        out.extend(resp.get('responses', []))
        page_token = resp.get('nextPageToken')
        if not page_token:
            break
    return out


def _get_form_responses() -> dict[str, dict[str, Any]]:
    """Fetch Google Form responses once and index them by email."""
    indexed = {}
    for response in _fetch_all_responses():
        email = get_email(response)
        if email:
            indexed[email.strip().lower()] = response
    return indexed


def get_response_dates() -> list[str]:
    """Return each response's submission date as 'YYYY-MM-DD' (for charts)."""
    dates: list[str] = []
    for response in _fetch_all_responses():
        ts = response.get('lastSubmittedTime') or response.get('createTime')
        if ts:
            dates.append(str(ts)[:10])
    return dates


_PERSONA_QIDS = ("371b0e23", "2e2f2448")  # Academy persona, DSML persona


def get_form_personas() -> dict[str, str]:
    """Return {lower-email: self-reported persona} from the form's persona question."""
    out: dict[str, str] = {}
    for response in _fetch_all_responses():
        email = get_email(response)
        if not email:
            continue
        for qid in _PERSONA_QIDS:
            answer = get_answer(response, qid)
            if answer:
                out[email.strip().lower()] = answer
                break
    return out


def get_response_email_dates() -> list[tuple[str, str]]:
    """Return (lower-cased email, 'YYYY-MM-DD') per response — for per-program charts."""
    out: list[tuple[str, str]] = []
    for response in _fetch_all_responses():
        email = get_email(response)
        ts = response.get('lastSubmittedTime') or response.get('createTime')
        if email and ts:
            out.append((email.strip().lower(), str(ts)[:10]))
    return out


def build_output() -> list[dict[str, Any]]:
    rows = get_all_learners()
    form_responses = _get_form_responses()
    excluded = get_excluded_emails()
    output = []

    for learner in rows:
        eligibility = check_eligibility(learner)

        row = {
            "email": learner.get("email"),
            "user_id": learner.get("user_id"),
            "mentee_id": learner.get("mentee_id"),
            "program": eligibility.program,
            "track": eligibility.track,
            "current_batch": learner.get("current_batch"),
            "eligibility_status": eligibility.status,
            "eligibility_reason": eligibility.reason,
            "available_buckets": None,
            "default_bucket": eligibility.default_bucket,
            "selected_bucket": None,
            "academy_flavor": (
                classify_academy_flavor(learner)
                if eligibility.program == "academy"
                else None
            ),
            "form_status": "NOT_ELIGIBLE",
            "form_reason": None,
        }

        # Graduated / excluded learners never receive the form.
        if (row["email"] or "").strip().lower() in excluded:
            row["form_status"] = "EXCLUDED"
            row["form_reason"] = "Graduated — excluded from elective form."
            output.append(row)
            continue

        if not eligibility.eligible:
            output.append(row)
            continue

        bucket_options = get_bucket_options(
            program=eligibility.program,
            track=(
                "beginner"
                if eligibility.track == "Beg"
                else "intermediate"
                if eligibility.track == "Intermediate"
                else "advanced"
                if eligibility.track == "Advanced"
                else "intermediate_advanced"
                if eligibility.program == "dsml"
                and eligibility.track == "Int/Adv"
                else eligibility.track.lower()
            ),
            default_bucket=eligibility.default_bucket,
        )

        response = form_responses.get((row["email"] or "").strip().lower())
        if response:
            row["selected_bucket"] = get_selected_bucket(
                response,
                program=eligibility.program,
                track=eligibility.track,
            )

        row["available_buckets"] = bucket_options.buckets
        row["default_bucket"] = bucket_options.default_bucket
        row["form_status"] = bucket_options.status
        row["form_reason"] = bucket_options.reason

        output.append(row)

    return output


def print_summary(rows: list[dict[str, Any]]) -> None:
    print("=" * 60)
    print("ELECTIVE FORM ELIGIBILITY DRY RUN")
    print("=" * 60)

    print(f"Total rows: {len(rows)}")

    print("\nELIGIBILITY:")
    print(Counter(r["eligibility_status"] for r in rows))

    print("\nFORM STATUS:")
    print(Counter(r["form_status"] for r in rows))

    print("\nBUCKET OPTIONS:")

    bucket_counts = Counter()

    for row in rows:
        if row["form_status"] != "FORM_REQUIRED":
            continue

        for bucket in row["available_buckets"] or []:
            bucket_counts[
                (
                    row["program"],
                    row["track"],
                    bucket,
                )
            ] += 1

    for key, count in bucket_counts.items():
        print(key, "=>", count)

    print("\nNEEDS REVIEW:")

    for row in rows:
        if row["form_status"] == "NEEDS_REVIEW":
            print(
                row["email"],
                "=>",
                row["program"],
                row["track"],
                "|",
                row["form_reason"],
            )


if __name__ == "__main__":
    rows = build_output()
    print_summary(rows)
