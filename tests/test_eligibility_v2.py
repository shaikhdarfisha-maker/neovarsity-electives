"""
Offline tests for the phase 2 eligibility check on Power BI module history.
Run:  python3 -m pytest tests -q
"""

import pandas as pd
import pytest

from modules.elective_engine import check_eligibility
from modules.elective_eligibility_v2 import (
    ModuleRecord,
    check_eligibility_v2,
    compare_engines,
    load_module_records,
    requirement_state,
)
from modules.module_mapping import load_registry


@pytest.fixture(scope="module")
def registry():
    return load_registry()


def rec(*pairs):
    """rec(("High Level Design", "completed"), ...) -> [ModuleRecord, ...]"""
    return [ModuleRecord(n, s) for n, s in pairs]


def academy(**roster):
    base = {
        "_program": "academy", "batch_persona": "Beginner", "current_batch": "Academy Oct25",
        "email": "a@x.com", "hld": "", "backend_capstone": "", "full_stack_capstone": "",
        "backend_lld_4": "", "fullstack_lld_4": "", "electives_started_or_completed": "0",
    }
    base.update(roster)
    return base


def dsml(**roster):
    base = {
        "_program": "dsml", "batch_persona": "Beginner", "current_batch": "DSML Jul26 Beginner",
        "email": "d@x.com", "base_module_completed": "0",
    }
    base.update(roster)
    return base


def v2(learner, records, registry):
    return check_eligibility_v2(learner, records, registry)


# ---------------------------------------------------------------------------
# Regression: old-name-only learners get the same status as today's engine
# ---------------------------------------------------------------------------

REGRESSION = [
    # name, roster learner, Power BI records written with old names
    ("hld + backend capstone",
     academy(hld="completed", backend_capstone="completed"),
     rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"))),
    ("hld + backend lld 4",
     academy(hld="completed", backend_lld_4="completed"),
     rec(("High Level Design", "completed"), ("Backend LLD and Development 4", "completed"))),
    ("hld + fullstack lld 4",
     academy(hld="completed", fullstack_lld_4="completed"),
     rec(("High Level Design", "completed"), ("Full-Stack LLD and Development 4", "completed"))),
    ("hld only",
     academy(hld="completed"),
     rec(("High Level Design", "completed"))),
    ("qualifier only",
     academy(backend_capstone="completed"),
     rec(("Backend Capstone Project", "completed"))),
    ("number-4 trap",
     academy(hld="completed"),
     rec(("High Level Design", "completed"), ("Data Structure Algorithms 4", "completed"))),
    ("two electives",
     academy(hld="completed", backend_capstone="completed", electives_started_or_completed="2"),
     rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"),
         ("Data Engineering", "completed"), ("Product Management for Software Engineers", "locked"))),
    ("one elective",
     academy(hld="completed", backend_capstone="completed", electives_started_or_completed="1"),
     rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"),
         ("Data Engineering", "completed"))),
    ("dsml base done", dsml(base_module_completed="1"), rec(("MLOps", "completed"))),
    ("dsml base not done", dsml(base_module_completed="0"), rec(("Advanced SQL", "completed"))),
    ("already in nv batch",
     academy(hld="completed", backend_capstone="completed", current_batch="Nv academy Dec25 elective bucket C"),
     rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"))),
    ("unknown program", {"_program": "aiml", "current_batch": "x", "batch_persona": "Beginner"}, rec()),
]


@pytest.mark.parametrize("name,learner,records", REGRESSION, ids=[r[0] for r in REGRESSION])
def test_old_name_learners_match_the_current_engine(registry, name, learner, records):
    old = check_eligibility(learner)
    new = v2(learner, records, registry).result
    assert new.status == old.status, (old.reason, new.reason)
    assert new.eligible == old.eligible


# ---------------------------------------------------------------------------
# New names, mixed names, statuses
# ---------------------------------------------------------------------------

def test_academy_3_0_names_are_eligible(registry):
    records = rec(
        ("Distributed System Design & AI-Integrated Architectures", "completed"),
        ("AI-First Backend Capstone Project - Advance", "completed"),
    )
    assert v2(academy(), records, registry).result.status == "ELIGIBLE"


def test_system_design_counts_as_hld(registry):
    records = rec(("System Design", "completed"), ("AI-First Backend Capstone Project - Advance", "completed"))
    assert v2(academy(), records, registry).result.status == "ELIGIBLE"


def test_primer_alone_does_not_qualify(registry):
    records = rec(
        ("Distributed System Design & AI-Integrated Architectures", "completed"),
        ("AI-First Backend Capstone Project - Primer", "completed"),
    )
    assert v2(academy(), records, registry).result.status == "NOT_READY"


@pytest.mark.parametrize(
    "name",
    ["Backend Product Systems, APIs and Production Engineering", "Backend Product Systems - Deep Dive"],
)
def test_fullstack_lld4_new_names_qualify(registry, name):
    records = rec(("High Level Design", "completed"), (name, "completed"))
    assert v2(academy(), records, registry).result.status == "ELIGIBLE"


def test_locked_does_not_meet_a_requirement(registry):
    records = rec(("High Level Design", "completed"), ("Backend Capstone Project", "locked"))
    decision = v2(academy(), records, registry)
    assert decision.result.status == "NOT_READY"
    assert decision.evidence["requirements"]["ACAD_BACKEND_CAPSTONE"]["status"] == "in_progress"


def test_completed_wins_over_locked_and_counts_once(registry):
    records = rec(
        ("High Level Design", "completed"),
        ("Distributed System Design & AI-Integrated Architectures", "locked"),
        ("Backend Capstone Project", "locked"),
        ("Backend Project", "completed"),
    )
    decision = v2(academy(), records, registry)
    assert decision.result.status == "ELIGIBLE"
    hld = decision.evidence["requirements"]["ACAD_HLD"]
    assert hld["status"] == "completed" and len(hld["matched"]) == 2  # both logged


def test_elective_gate_still_applies_on_new_names(registry):
    records = rec(("System Design", "completed"), ("AI-First Backend Capstone Project - Advance", "completed"),
                  ("Data Engineering", "completed"), ("AWS 1", "locked"))
    assert v2(academy(electives_started_or_completed="0"), records, registry).result.status == "COMPLETED_ELECTIVES"


# ---------------------------- DSML ----------------------------------------

def test_dsml_3_0_base_completed(registry):
    records = rec(("Cloud & Data Analytics on AWS", "completed"))
    assert v2(dsml(), records, registry).result.status == "ELIGIBLE"


def test_dsml_3_0_base_locked_is_not_ready(registry):
    records = rec(("Cloud & Data Analytics on AWS", "locked"), ("Advanced SQL & AI for Data Professionals", "completed"))
    decision = v2(dsml(), records, registry)
    assert decision.result.status == "NOT_READY"
    assert "in progress" in decision.result.reason


def test_dsml_2_0_base_is_mlops(registry):
    assert v2(dsml(), rec(("MLOPS", "completed")), registry).result.status == "ELIGIBLE"


def test_dsml_new_mlops_elective_is_not_the_base_module(registry):
    records = rec(("MLOps & AI Deployment", "completed"))
    assert v2(dsml(), records, registry).result.status == "NOT_READY"


def test_mlops_does_nothing_for_academy(registry):
    records = rec(("MLOps", "completed"))
    assert v2(academy(), records, registry).result.status == "NOT_READY"


# ---------------------- fail closed and order ------------------------------

def test_learner_missing_from_export_is_not_enrolled(registry):
    # No module data -> can't be eligible and nothing to review -> NOT_ENROLLED.
    decision = v2(academy(hld="completed", backend_capstone="completed"), None, registry)
    assert decision.result.status == "NOT_ENROLLED"
    assert "not in the power bi export" in decision.result.reason.lower()


def test_old_batch_is_too_old_for_electives(registry):
    # Batch year <= 2022 -> no form, regardless of modules (checked up front).
    assert v2(academy(current_batch="Academy Apr22 Beginner"), [], registry).result.status == "BATCH_TOO_OLD"
    assert v2(dsml(current_batch="DSML Mar22 Advanced"), [], registry).result.status == "BATCH_TOO_OLD"
    # 2023+ is within range -> not excluded by the batch rule
    assert v2(academy(current_batch="Academy Mar23 Beginner"), [], registry).result.status != "BATCH_TOO_OLD"


def test_classical_ml_learner_gets_no_form(registry):
    # Any Classical ML module disqualifies, even an otherwise-eligible learner.
    with_cml = rec(("MLOps", "completed"), ("Classical ML 1", "completed"))
    assert v2(dsml(), with_cml, registry).result.status == "HAS_CLASSICAL_ML"
    # the same learner without it is eligible
    assert v2(dsml(), rec(("MLOps", "completed")), registry).result.status == "ELIGIBLE"


def test_nv_batch_is_checked_before_the_export(registry):
    learner = academy(current_batch="Nv academy Dec25 elective bucket C")
    assert v2(learner, None, registry).result.status == "IN_ELECTIVE_BATCH"


def test_track_does_not_change_the_result(registry):
    records = rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"))
    for persona in ["Beginner", "Intermediate", "Advanced", "", "anything"]:
        assert v2(academy(batch_persona=persona), records, registry).result.status == "ELIGIBLE"


def test_empty_history_is_not_ready_not_review(registry):
    # learner IS in the export but has no matching modules
    assert v2(academy(), rec(("Databases & SQL", "completed")), registry).result.status == "NOT_READY"


# ---------------------------- export loader -------------------------------

def test_loader_skips_footer_rows_and_keeps_statuses(tmp_path):
    cols = ["email", "program", "module_name", "module_status"]
    df = pd.DataFrame(
        [
            ["A@X.com", "Academy", "High Level Design", "completed"],
            ["a@x.com", "Academy", "Backend Project", "locked"],
            ["Total", None, None, None],
            [None, None, None, None],
            ["Applied filters:\nemail is x", None, None, None],
        ],
        columns=cols,
    )
    path = tmp_path / "data.xlsx"
    df.to_excel(path, index=False)
    loaded = load_module_records(str(path))
    assert list(loaded) == ["a@x.com"]
    assert {(r.name, r.status) for r in loaded["a@x.com"]} == {
        ("High Level Design", "completed"), ("Backend Project", "locked"),
    }


def test_loader_refuses_the_wrong_report(tmp_path):
    path = tmp_path / "other.xlsx"
    pd.DataFrame({"email": ["a@x.com"]}).to_excel(path, index=False)
    with pytest.raises(ValueError):
        load_module_records(str(path))


# ---------------------------- comparison ----------------------------------

def test_compare_engines_reports_differences(registry):
    ok = academy(email="ok@x.com", hld="completed", backend_capstone="completed")
    gone = academy(email="gone@x.com", hld="completed", backend_capstone="completed")
    by_email = {"ok@x.com": rec(("High Level Design", "completed"), ("Backend Capstone Project", "completed"))}
    rows = {r["email"]: r for r in compare_engines([ok, gone], by_email, registry)}
    assert rows["ok@x.com"]["differs"] is False
    assert rows["gone@x.com"]["old_status"] == "ELIGIBLE"
    assert rows["gone@x.com"]["new_status"] == "NOT_ENROLLED"
    assert rows["gone@x.com"]["differs"] is True


def test_requirement_state_lists_every_match(registry):
    state = requirement_state(
        registry,
        rec(("system design", "completed"), ("High Level Design", "locked")),
        "ACAD_HLD",
    )
    assert state["status"] == "completed" and len(state["matched"]) == 2


# ---------------------------------------------------------------------------
# Elective count comes from Power BI, not the roster column
# ---------------------------------------------------------------------------

BASE = [("High Level Design", "completed"), ("Backend Project", "completed")]


def test_roster_count_is_ignored_but_kept_as_evidence(registry):
    learner = academy(electives_started_or_completed="x")
    decision = v2(learner, rec(*BASE), registry)
    assert decision.result.status == "ELIGIBLE"
    assert decision.evidence["electives"]["roster_value"] == "x"
    assert decision.evidence["electives"]["count"] == 0


def test_old_and_new_name_of_one_elective_count_once(registry):
    # "Data Analytics and Visualisation - Python Libraries" is the old name of
    # "Advanced Analytics with Python, Pandas & AI Workflows"
    records = rec(*BASE, ("Data Analytics and Visualisation - Python Libraries", "completed"),
                  ("Advanced Analytics with Python, Pandas & AI Workflows", "locked"))
    decision = v2(academy(), records, registry)
    assert decision.evidence["electives"]["count"] == 1
    assert decision.result.status == "ELIGIBLE"


def test_core_modules_and_distributed_system_design_are_not_electives(registry):
    records = rec(*BASE, ("Distributed System Design & AI-Integrated Architectures", "completed"),
                  ("Advance Programming Concepts", "completed"), ("Low Level Design", "completed"))
    assert v2(academy(), records, registry).evidence["electives"]["count"] == 0


def test_not_started_electives_are_not_counted(registry):
    records = rec(*BASE, ("Data Engineering", "others"), ("AWS 1", "not started"))
    assert v2(academy(), records, registry).evidence["electives"]["count"] == 0


def test_shadow_rows_flag_already_completed(registry):
    from modules.elective_eligibility_v2 import compare_engines
    learner = academy(email="z@x.com", hld="completed", backend_capstone="completed")
    records = {"z@x.com": rec(*BASE, ("Data Engineering", "completed"))}
    row = compare_engines([learner], records, registry)[0]
    assert row["already_completed"] is True
    assert row["default_modules_done"] == "Data Engineering"


def test_compare_engines_reports_form_decision(registry):
    ready = academy(email="r@x.com", hld="completed", backend_capstone="completed")
    done = academy(email="d@x.com", hld="completed", backend_capstone="completed")
    base = [("High Level Design", "completed"), ("Backend Project", "completed")]
    rows = {r["email"]: r for r in compare_engines(
        [ready, done],
        {"r@x.com": rec(*base), "d@x.com": rec(*base, ("Data Engineering", "completed"))},
        registry)}
    assert rows["r@x.com"]["new_form_trigger"] == "SEND_FORM" and rows["r@x.com"]["default_bucket_done"] == 0
    assert rows["d@x.com"]["new_form_trigger"] == "ALREADY_COMPLETED" and rows["d@x.com"]["default_bucket_done"] == 1
