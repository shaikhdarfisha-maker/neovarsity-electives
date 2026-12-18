"""
Offline tests for the phase 4 eligibility audit log.
Run:  python3 -m pytest tests -q
No Google or Supabase calls are made.
"""

import csv
import json
import sys
import types
from datetime import datetime

import pytest

from modules import eligibility_log as log
from modules.elective_eligibility_v2 import ModuleRecord
from modules.module_mapping import load_registry

NOW = datetime(2026, 12, 14, 9, 30, 0)


@pytest.fixture(scope="module")
def registry():
    return load_registry()


def learner(email, program="academy", **extra):
    base = {
        "_program": program, "batch_persona": "Beginner", "current_batch": "Academy Oct25",
        "email": email, "electives_started_or_completed": "0",
    }
    base.update(extra)
    return base


def rec(*pairs):
    return [ModuleRecord(n, s) for n, s in pairs]


def make_rows(registry, **kw):
    kw.setdefault("require_curriculum", False)
    learners = [
        learner("Ready@X.com"),
        learner("late@x.com"),
        learner("ghost@x.com"),
        learner("dsml@x.com", program="dsml", electives_started_or_completed=""),
    ]
    records = {
        "ready@x.com": rec(("High Level Design", "completed"), ("Backend Project", "completed")),
        "late@x.com": rec(("High Level Design", "locked")),
        "dsml@x.com": rec(("MLOps", "completed")),
    }
    return log.build_log_rows(learners, records, registry, run_id="run-test", processed_at=NOW, **kw)


def test_one_row_per_learner_with_all_columns(registry):
    rows = make_rows(registry)
    assert len(rows) == 4
    assert all(list(r.keys()) == log.LOG_COLUMNS for r in rows)
    assert {r["run_id"] for r in rows} == {"run-test"}
    assert rows[0]["processed_at"] == "2026-12-14 09:30:00"


def test_email_is_normalised_and_statuses(registry):
    rows = {r["email"]: r for r in make_rows(registry)}
    assert rows["ready@x.com"]["status"] == "ELIGIBLE"
    assert rows["late@x.com"]["status"] == "NOT_READY"
    # learner missing from the export = no module activity -> NOT_ENROLLED
    assert rows["ghost@x.com"]["status"] == "NOT_ENROLLED"
    assert rows["dsml@x.com"]["status"] == "ELIGIBLE"


def test_evidence_json_is_valid_and_has_reason(registry):
    rows = make_rows(registry)
    for r in rows:
        assert isinstance(json.loads(r["evidence_json"]), dict)
        assert r["reason"]


def test_review_queue_and_summary(registry):
    rows = make_rows(registry)
    queue = log.needs_review(rows)
    # ghost is NOT_ENROLLED now, not a review case -> queue is empty
    assert [r["email"] for r in queue] == []
    counts = log.summarise(rows)
    assert sum(counts.values()) == 4
    assert counts.get("NEEDS_REVIEW", 0) == 0
    assert counts["NOT_ENROLLED"] == 1


def test_run_id_format():
    assert log.new_run_id(NOW) == "run-20261214-093000"


def test_write_csv_round_trip(registry, tmp_path):
    rows = make_rows(registry)
    path = log.write_csv(rows, str(tmp_path / "sub" / "preview.csv"))
    with open(path, newline="", encoding="utf-8") as fh:
        back = list(csv.DictReader(fh))
    assert len(back) == 4
    assert list(back[0].keys()) == log.LOG_COLUMNS
    assert back[0]["email"] == "ready@x.com"


def test_append_nothing_does_nothing():
    assert log.append_rows([]) == {"backend": "none", "written": 0}


# --- append paths with fakes ------------------------------------------------ #

class FakeWS:
    def __init__(self, values):
        self.values = values
        self.appended = []

    def get_all_values(self):
        return self.values

    def append_rows(self, data, value_input_option=None):
        self.appended.extend(data)


class FakeSheet:
    def __init__(self, ws):
        self.ws = ws

    def worksheet(self, name):
        return self.ws


def use_sheet(monkeypatch, ws):
    monkeypatch.setitem(sys.modules, "gspread", types.SimpleNamespace(WorksheetNotFound=KeyError))
    monkeypatch.setitem(
        sys.modules, "modules.supabase_client", types.SimpleNamespace(is_configured=lambda: False)
    )
    monkeypatch.setattr(log, "_sheet", lambda write: FakeSheet(ws))


def test_sheet_append_writes_rows(registry, monkeypatch):
    ws = FakeWS([log.LOG_COLUMNS])
    use_sheet(monkeypatch, ws)
    rows = make_rows(registry)
    assert log.append_rows(rows) == {"backend": "sheets", "written": 4}
    assert len(ws.appended) == 4 and len(ws.appended[0]) == len(log.LOG_COLUMNS)


def test_sheet_append_refuses_duplicate_run(registry, monkeypatch):
    ws = FakeWS([log.LOG_COLUMNS, ["run-test", "x"]])
    use_sheet(monkeypatch, ws)
    with pytest.raises(log.DuplicateRun):
        log.append_rows(make_rows(registry))
    assert ws.appended == []


def test_sheet_append_refuses_header_mismatch(registry, monkeypatch):
    ws = FakeWS([["email", "something else"]])
    use_sheet(monkeypatch, ws)
    with pytest.raises(ValueError):
        log.append_rows(make_rows(registry))
    assert ws.appended == []


def test_unreadable_curriculum_goes_to_review_by_default(registry):
    learners = [learner("ready@x.com")]
    records = {"ready@x.com": rec(("High Level Design", "completed"), ("Backend Project", "completed"))}
    rows = log.build_log_rows(learners, records, registry, run_id="r", processed_at=NOW)
    # Eligible on core modules but curriculum unreadable -> still needs a human.
    assert rows[0]["status"] == "NEEDS_REVIEW"
    assert "Eligible on core modules" in rows[0]["reason"]
    off = log.build_log_rows(learners, records, registry, run_id="r", processed_at=NOW,
                             require_curriculum=False)
    assert off[0]["status"] == "ELIGIBLE"


def test_log_carries_form_trigger_and_buckets(registry):
    rows = {r["email"]: r for r in make_rows(registry)}
    assert rows["ready@x.com"]["form_trigger"] == "SEND_FORM"
    assert rows["ready@x.com"]["allowed_buckets"] == "1,2,3"
    assert rows["dsml@x.com"]["allowed_buckets"] == "1,2"
    assert rows["late@x.com"]["form_trigger"] == "NO_FORM"
    assert rows["late@x.com"]["allowed_buckets"] == ""
    assert json.loads(rows["ready@x.com"]["evidence_json"])["buckets"]["default"] == "1"


def test_dsml_no_form_threshold_is_curriculum_aware():
    """Operator decision 2026-12-18: DSML no-form threshold = 1 for 2.0, 3 for 3.0."""
    from modules.elective_buckets_v2 import no_form_limit, plan_with_history

    assert no_form_limit("dsml", "2.0") == 1
    assert no_form_limit("dsml", "3.0") == 3
    assert no_form_limit("dsml", "") == 1          # unknown -> 2.0 rule
    assert no_form_limit("academy", "2.0") == 1

    two = rec(("MLOps", "completed"), ("Computer Vision", "completed"),
              ("Neural Networks", "completed"))
    three = rec(("MLOps", "completed"), ("Computer Vision", "completed"),
                ("Neural Networks", "completed"), ("Natural Language Processing", "completed"))
    # 2.0: two completed default modules already means no form.
    assert plan_with_history("dsml", "ELIGIBLE", two, "2.0")[0].form_trigger == "ALREADY_COMPLETED"
    # 3.0: two still gets the form; three is no form.
    assert plan_with_history("dsml", "ELIGIBLE", two, "3.0")[0].form_trigger == "SEND_FORM"
    assert plan_with_history("dsml", "ELIGIBLE", three, "3.0")[0].form_trigger == "ALREADY_COMPLETED"


def test_dsml_2_0_no_form_once_any_default_module_done(registry):
    # These synthetic learners detect as 2.0 (or undetermined -> 2.0 default),
    # so the threshold is 1: completing ANY default-bucket module -> no form.
    ids = ["one", "two", "three", "none", "base"]
    learners = [learner(f"{i}@x.com", program="dsml") for i in ids]
    base = ("MLOps", "completed")
    records = {
        "none@x.com": rec(base),
        "one@x.com": rec(base, ("Computer Vision", "completed")),
        "two@x.com": rec(base, ("Computer Vision", "completed"), ("Domain Analytics", "completed")),
        "three@x.com": rec(base, ("Computer Vision", "completed"), ("Domain Analytics", "completed"),
                           ("Neural Networks", "completed")),
        "base@x.com": rec(base, ("MLOps", "completed")),
    }
    rows = {x["email"]: x for x in log.build_log_rows(
        learners, records, registry, run_id="r", processed_at=NOW, require_curriculum=False)}
    # 0 default modules done -> still gets the form
    for i in ("none", "base"):
        assert rows[f"{i}@x.com"]["form_trigger"] == "SEND_FORM", i
    # 1+ default modules done -> no form (2.0 threshold = 1)
    for i in ("one", "two", "three"):
        assert rows[f"{i}@x.com"]["form_trigger"] == "ALREADY_COMPLETED", i
    assert rows["three@x.com"]["allowed_buckets"] == ""


def test_academy_learner_with_default_bucket_done_gets_no_form(registry):
    base = [("High Level Design", "completed"), ("Backend Project", "completed")]
    learners = [learner("a@x.com"), learner("b@x.com")]
    records = {"a@x.com": rec(*base, ("Data Engineering", "completed")), "b@x.com": rec(*base)}
    rows = {x["email"]: x for x in log.build_log_rows(
        learners, records, registry, run_id="r", processed_at=NOW, require_curriculum=False)}
    assert rows["a@x.com"]["status"] == "ELIGIBLE"
    assert rows["a@x.com"]["form_trigger"] == "ALREADY_COMPLETED"
    assert rows["a@x.com"]["allowed_buckets"] == ""
    assert rows["b@x.com"]["form_trigger"] == "SEND_FORM"
