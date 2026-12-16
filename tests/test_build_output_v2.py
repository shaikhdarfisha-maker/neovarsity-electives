"""Unit tests for the v2 cutover translation layer in modules/elective_output.py.

Pure-function tests only (no network): status translation + bucket relabel.
The v1/v2 dispatch, fail-closed SLA and full-row build are exercised live via
scripts/eligibility_shadow_report.py and manual build_output() runs.
"""

from modules.elective_output import _v2_form_status, _V2_BUCKET_LABEL


def test_v2_form_status_eligible_send_vs_already_completed():
    assert _v2_form_status("ELIGIBLE", "SEND_FORM") == "FORM_REQUIRED"
    assert _v2_form_status("ELIGIBLE", "ALREADY_COMPLETED") == "ALREADY_COMPLETED"
    # A NO_FORM trigger on an ELIGIBLE learner must still not invite.
    assert _v2_form_status("ELIGIBLE", "NO_FORM") == "ALREADY_COMPLETED"


def test_v2_form_status_terminal_mappings():
    assert _v2_form_status("COMPLETED_ELECTIVES", "NO_FORM") == "ALREADY_COMPLETED"
    assert _v2_form_status("IN_ELECTIVE_BATCH", "NO_FORM") == "EXCLUDED"
    assert _v2_form_status("NEEDS_REVIEW", "NO_FORM") == "NEEDS_REVIEW"
    assert _v2_form_status("NOT_READY", "NO_FORM") == "NOT_ELIGIBLE"


def test_v2_form_status_unknown_is_not_eligible():
    # Anything unexpected must fail safe to "not invited".
    assert _v2_form_status("SOMETHING_NEW", "NO_FORM") == "NOT_ELIGIBLE"


def test_v2_only_form_required_invites():
    # The daily runner invites ONLY FORM_REQUIRED; everything else is a skip.
    invite = {_v2_form_status("ELIGIBLE", "SEND_FORM")}
    assert invite == {"FORM_REQUIRED"}
    for status, trig in [
        ("ELIGIBLE", "ALREADY_COMPLETED"), ("COMPLETED_ELECTIVES", "NO_FORM"),
        ("IN_ELECTIVE_BATCH", "NO_FORM"), ("NEEDS_REVIEW", "NO_FORM"),
        ("NOT_READY", "NO_FORM"),
    ]:
        assert _v2_form_status(status, trig) != "FORM_REQUIRED"


def test_v2_bucket_relabel():
    assert _V2_BUCKET_LABEL == {"1": "A", "2": "B", "3": "C"}
