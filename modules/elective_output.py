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

from modules.elective_response import (
    get_answer,
    get_email,
    get_selected_bucket,
    get_selected_bucket_raw,
)

from modules.elective_data import get_all_learners
from modules.elective_engine import check_eligibility, classify_academy_flavor
from modules.exclusions import get_excluded_emails
from modules.elective_bucket import get_bucket_options


def get_shifted_emails() -> set[str]:
    """Emails the operator marked shifted in the Form Responses sheet.

    NO LONGER CONSULTED by modules.elective_runner.build_plan() — Form
    Tracking's `status` column is now the single source of truth for
    "has this learner been shifted", set via the dashboard's "Mark shifted"
    button (modules.form_tracking.apply_updates). Previously this function's
    result was an independent override that could silently disagree with
    Form Tracking's own status; that's been collapsed into one source now
    that a real write path exists for it. Left defined (not deleted) in case
    it's useful for a one-off reconciliation check against old data.

    Source of truth for 'has this learner been shifted' — read from the
    'Shifted or not?' column the operator maintains on the Form Responses tab
    (matched against both the verified and typed email columns). Returns a set
    of lower-cased emails. Best-effort: empty set on any read problem.
    """
    try:
        import os as _os
        from modules.batch_master import _get_client, SHEET_ID
        tab = _os.getenv("FORM_RESPONSES_TAB", "Form Responses 1")
        ws = _get_client().open_by_key(SHEET_ID).worksheet(tab)
        vals = ws.get_all_values()
    except Exception:  # noqa: BLE001
        return set()
    if not vals:
        return set()
    header = [h.strip().lower() for h in vals[0]]
    shifted_i = next((i for i, h in enumerate(header)
                      if h in {"shifted or not?", "shifted or not", "shifted"}), None)
    email_cols = [i for i, h in enumerate(header)
                  if h in {"email address", "your registered email id", "email",
                           "registered email", "learner email"}]
    if shifted_i is None or not email_cols:
        return set()
    out: set[str] = set()
    for row in vals[1:]:
        v = row[shifted_i].strip().lower() if shifted_i < len(row) else ""
        is_shifted = v in {"shifted", "yes", "y", "done", "true", "1"} or (
            "shift" in v and "not" not in v and "pending" not in v)
        if not is_shifted:
            continue
        for ci in email_cols:
            if ci < len(row):
                e = row[ci].strip().lower()
                if e:
                    out.add(e)
    return out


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


def _response_emails(response: dict[str, Any]) -> list[str]:
    """Both emails a response can be matched on, lower-cased, de-duped:
    the verified Google account email AND the typed 'registered email ID'.
    Learners mistype one or log in with a different account, so we try both.
    """
    out: list[str] = []
    for e in (response.get("respondentEmail"), get_email(response)):
        e = str(e or "").strip().lower()
        if e and e not in out:
            out.append(e)
    return out


def _get_form_responses() -> dict[str, dict[str, Any]]:
    """Fetch Google Form responses once and index by BOTH matchable emails."""
    indexed = {}
    for response in _fetch_all_responses():
        for email in _response_emails(response):
            indexed[email] = response
    return indexed


def get_response_dates() -> list[str]:
    """Return each response's submission date as 'YYYY-MM-DD' (for charts)."""
    dates: list[str] = []
    for response in _fetch_all_responses():
        ts = response.get('lastSubmittedTime') or response.get('createTime')
        if ts:
            dates.append(str(ts)[:10])
    return dates


def get_response_email_dates() -> list[tuple[str, str]]:
    """(matchable email, 'YYYY-MM-DD') per response — emitted under BOTH emails."""
    out: list[tuple[str, str]] = []
    for response in _fetch_all_responses():
        ts = response.get('lastSubmittedTime') or response.get('createTime')
        if not ts:
            continue
        day = str(ts)[:10]
        for email in _response_emails(response):
            out.append((email, day))
    return out


_PERSONA_QIDS = ("371b0e23", "2e2f2448")  # Academy persona, DSML persona


def get_form_personas() -> dict[str, str]:
    """Return {lower-email: self-reported persona} from the form's persona question."""
    out: dict[str, str] = {}
    for response in _fetch_all_responses():
        persona = None
        for qid in _PERSONA_QIDS:
            answer = get_answer(response, qid)
            if answer:
                persona = answer
                break
        if not persona:
            continue
        for email in _response_emails(response):
            out[email] = persona
    return out


def build_output() -> list[dict[str, Any]]:
    """Dispatch to the v2 (Power BI dual-mapping) or v1 (legacy roster-flag)
    eligibility engine based on ELIGIBILITY_ENGINE (default 'v2' — v2 is now the
    live engine; the old v1 roster-flag logic had known-incorrect results and is
    retired). v1 is kept only as an emergency fallback: set ELIGIBILITY_ENGINE=v1
    to roll back. Both return the same row shape so the daily runner and dashboard
    are source-agnostic."""
    engine = os.getenv("ELIGIBILITY_ENGINE", "v2").strip().lower()
    if engine == "v1":
        return _build_output_v1()
    return _build_output_v2()


def _build_output_v1() -> list[dict[str, Any]]:
    rows = get_all_learners()
    form_responses = _get_form_responses()
    excluded = get_excluded_emails()

    # Power BI completion check: a DSML beginner who has completed AT LEAST ONE
    # module of their default bucket (bucket A = Neural Networks / Computer
    # Vision / Natural Language Processing) needs no invite. Loaded once from the
    # latest ~/Downloads export; fails OPEN (empty map -> invite normally) when
    # no export is present.
    from modules.powerbi_exclusions import load_completion_map, skip_invite_powerbi

    completed_by_email, _pbi_path = load_completion_map()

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
            "selected_bucket_raw": None,
            "academy_flavor": (
                classify_academy_flavor(learner)
                if eligibility.program == "academy"
                else None
            ),
            "form_status": "NOT_ELIGIBLE",
            "form_reason": None,
        }

        # Parse what the learner picked (if they responded) up front, so it is
        # available even for not-eligible responders surfaced in "Needs
        # attention" (they replied but their record now excludes them).
        response = form_responses.get((row["email"] or "").strip().lower())
        if response:
            row["selected_bucket"] = get_selected_bucket(
                response, program=eligibility.program, track=eligibility.track,
            )
            row["selected_bucket_raw"] = get_selected_bucket_raw(
                response, program=eligibility.program, track=eligibility.track,
            )

        # Graduated / policy / otherwise-excluded learners never receive the form.
        if (row["email"] or "").strip().lower() in excluded:
            row["form_status"] = "EXCLUDED"
            row["form_reason"] = "Graduated or policy learner — excluded from elective form."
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

        row["available_buckets"] = bucket_options.buckets
        row["default_bucket"] = bucket_options.default_bucket
        row["form_status"] = bucket_options.status
        row["form_reason"] = bucket_options.reason

        # Completed at least one default-bucket module (per Power BI) -> no
        # invite. Only overrides learners who would otherwise be invited; anyone
        # not FORM_REQUIRED (already placed, excluded, needs review) is left as
        # is. Fails open when no export is loaded (completed_by_email is empty).
        if row["form_status"] == "FORM_REQUIRED" and skip_invite_powerbi(
            row, completed_by_email
        ):
            row["form_status"] = "ALREADY_COMPLETED"
            row["form_reason"] = (
                "Completed at least one default-bucket module "
                f"({row['default_bucket']}) per Power BI — no invite needed."
            )

        output.append(row)

    return output


# --------------------------------------------------------------------------- #
# v2 engine: Power BI dual-module-mapping (cutover path, off by default)
# --------------------------------------------------------------------------- #

# New engine buckets are numbered 1/2/3; the live form, parser and Batch Master
# use A/B/C. Per the cutover decision we keep A/B/C and map 1->A, 2->B, 3->C.
_V2_BUCKET_LABEL = {"1": "A", "2": "B", "3": "C"}

# Max age (days) of the per-module export before it's treated as missing.
_V2_EXPORT_MAX_AGE_DAYS = 3


def _v2_form_status(new_status: str, form_trigger: str) -> str:
    """Translate the v2 engine's status + form trigger into a production
    form_status the daily runner understands (it only invites FORM_REQUIRED)."""
    if new_status == "ELIGIBLE":
        return "FORM_REQUIRED" if form_trigger == "SEND_FORM" else "ALREADY_COMPLETED"
    return {
        "COMPLETED_ELECTIVES": "ALREADY_COMPLETED",
        "IN_ELECTIVE_BATCH": "EXCLUDED",
        "NEEDS_REVIEW": "NEEDS_REVIEW",
        "NOT_READY": "NOT_ELIGIBLE",
    }.get(new_status, "NOT_ELIGIBLE")


def _build_output_v2() -> list[dict[str, Any]]:
    import datetime as _dt

    from modules.elective_eligibility_v2 import check_eligibility_v2, load_module_records
    from modules.elective_buckets_v2 import plan_with_history
    from modules.module_mapping import load_registry
    from modules.powerbi_completion import export_date, find_latest_export

    rows = get_all_learners()
    form_responses = _get_form_responses()
    excluded = get_excluded_emails()
    registry = load_registry()

    # Export SLA / fail-closed: need a per-module export no older than N days.
    path = find_latest_export()
    held_reason = None
    records_by_email: dict = {}
    if not path:
        held_reason = "No Power BI per-module export found — invites held (fail-closed)."
    else:
        age_days = (_dt.datetime.now() - export_date(path)).days
        if age_days > _V2_EXPORT_MAX_AGE_DAYS:
            held_reason = (
                f"Power BI export is {age_days} days old (> {_V2_EXPORT_MAX_AGE_DAYS}) "
                "— invites held (fail-closed)."
            )
        else:
            records_by_email = load_module_records(path)
    if held_reason:
        # Loud alert so a stale/missing export can't silently stop the pipeline.
        print(f"ELIGIBILITY v2 FAIL-CLOSED: {held_reason}")

    output = []
    for learner in rows:
        # program / track / flavor labels come from the same helpers as v1, so
        # downstream batch resolution and dashboard filters are unaffected.
        labels = check_eligibility(learner)
        email_l = (learner.get("email") or "").strip().lower()

        row = {
            "email": learner.get("email"),
            "user_id": learner.get("user_id"),
            "mentee_id": learner.get("mentee_id"),
            "program": labels.program,
            "track": labels.track,
            "current_batch": learner.get("current_batch"),
            "eligibility_status": labels.status,
            "eligibility_reason": labels.reason,
            "available_buckets": None,
            "default_bucket": None,
            "selected_bucket": None,
            "selected_bucket_raw": None,
            "academy_flavor": (
                classify_academy_flavor(learner) if labels.program == "academy" else None
            ),
            "form_status": "NOT_ELIGIBLE",
            "form_reason": None,
        }

        response = form_responses.get(email_l)
        if response:
            row["selected_bucket"] = get_selected_bucket(
                response, program=labels.program, track=labels.track,
            )
            row["selected_bucket_raw"] = get_selected_bucket_raw(
                response, program=labels.program, track=labels.track,
            )

        # Graduated / policy / excluded — never invited, same as v1 (first gate).
        if email_l in excluded:
            row["form_status"] = "EXCLUDED"
            row["form_reason"] = "Graduated or policy learner — excluded from elective form."
            output.append(row)
            continue

        # Fail-closed: no usable export -> hold everyone for manual review, never invite.
        if held_reason:
            row["form_status"] = "NEEDS_REVIEW"
            row["form_reason"] = held_reason
            output.append(row)
            continue

        decision = check_eligibility_v2(learner, records_by_email.get(email_l), registry)
        new = decision.result
        _cv = decision.evidence.get("curriculum", {}).get("version", "")
        plan, _done = plan_with_history(
            new.program, new.status, records_by_email.get(email_l), _cv
        )

        row["eligibility_status"] = new.status
        row["eligibility_reason"] = new.reason
        row["form_status"] = _v2_form_status(new.status, plan.form_trigger)
        row["form_reason"] = plan.reason or new.reason
        row["available_buckets"] = [
            _V2_BUCKET_LABEL.get(b, b) for b in (plan.allowed_buckets or [])
        ]
        row["default_bucket"] = (
            _V2_BUCKET_LABEL.get(plan.default_bucket, plan.default_bucket)
            if plan.default_bucket else None
        )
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
