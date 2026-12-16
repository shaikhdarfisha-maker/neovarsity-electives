"""Offline tests for the phase 5 numbered buckets and form trigger."""

import json
from pathlib import Path

from modules.elective_buckets_v2 import BUCKETS, DEFAULT_BUCKET, allowed_buckets, bucket_modules, plan_for
from modules.elective_count import ACADEMY_ELECTIVES_3_0
from modules.module_mapping import normalise_name


def test_active_bucket_counts():
    assert allowed_buckets("academy") == ["1", "2", "3"]
    assert allowed_buckets("dsml") == ["1", "2"]
    assert allowed_buckets("aiml") == []


def test_same_buckets_for_every_learner_and_bucket_1_default():
    plan = plan_for("academy", "ELIGIBLE")
    assert plan.form_trigger == "SEND_FORM"
    assert plan.allowed_buckets == ["1", "2", "3"]
    assert plan.default_bucket == DEFAULT_BUCKET == "1"
    assert plan_for("dsml", "ELIGIBLE").default_bucket == "1"


def test_only_eligible_learners_get_the_form():
    for status in ("NOT_READY", "NEEDS_REVIEW", "COMPLETED_ELECTIVES", "IN_ELECTIVE_BATCH"):
        plan = plan_for("academy", status)
        assert plan.form_trigger == "NO_FORM" and plan.allowed_buckets == []


def test_unknown_program_gets_no_form():
    assert plan_for("aiml", "ELIGIBLE").form_trigger == "NO_FORM"


def test_academy_buckets_match_the_elective_count_list():
    listed = {normalise_name(m) for b in BUCKETS["academy"].values() for m in b}
    assert listed == {normalise_name(m) for m in ACADEMY_ELECTIVES_3_0}


def test_bucket_modules_are_in_the_3_0_elective_list():
    raw = json.loads(Path("config/eligibility_requirements.json").read_text(encoding="utf-8"))
    known = {normalise_name(m) for m in raw["elective_modules_3_0"]}
    for program in BUCKETS.values():
        for modules in program.values():
            assert {normalise_name(m) for m in modules} <= known


def test_bucket_modules_lookup():
    assert "Data Engineering" in bucket_modules("academy", "1")
    assert bucket_modules("dsml", "3") == []


from modules.elective_buckets_v2 import completed_default_modules
from modules.elective_eligibility_v2 import ModuleRecord


def r(name, status="completed"):
    return ModuleRecord(name, status)


def test_dsml_default_bucket_done_with_new_or_old_name():
    assert completed_default_modules("dsml", [r("Domain Analytics")]) == ["Domain Analytics"]
    assert completed_default_modules("dsml", [r("Neural Networks")]) == ["Deep Learning & Neural Networks"]
    assert completed_default_modules("dsml", [r("Supervised Machine Learning with AI")]) == [
        "Supervised Machine Learning with AI"]


def test_in_progress_does_not_count():
    assert completed_default_modules("dsml", [r("Neural Networks", "locked")]) == []


def test_old_mlops_base_module_is_not_a_default_bucket_module():
    assert completed_default_modules("dsml", [r("MLOps")]) == []
    assert completed_default_modules("dsml", [r("MLOps & AI Deployment")]) == ["MLOps & AI Deployment"]


def test_academy_default_bucket_done_with_new_or_old_name():
    assert completed_default_modules("academy", [r("Data Engineering")]) == ["Data Engineering"]
    assert completed_default_modules("academy", [r("DSA 4.2")]) == [
        "DSA Edge: Advanced Patterns & Interview Techniques"]
    assert completed_default_modules("academy", [r("Product Management for Software Engineers")]) == [
        "Product Management for Engineers"]


def test_academy_other_buckets_and_in_progress_do_not_count():
    assert completed_default_modules("academy", [r("AWS 1"), r("Advanced Product Analytics")]) == []
    assert completed_default_modules("academy", [r("Data Engineering", "locked")]) == []


def test_unknown_program_is_not_affected():
    assert completed_default_modules("aiml", [r("Data Engineering")]) == []


def test_old_dsa_for_competitive_programming_counts_for_academy():
    assert completed_default_modules("academy", [r("DSA for Competitive Programming")]) == [
        "DSA Edge: Advanced Patterns & Interview Techniques"]


def test_old_dsa_for_competitive_programming_counts_for_academy():
    assert completed_default_modules("academy", [r("DSA for Competitive Programming")]) == [
        "DSA Edge: Advanced Patterns & Interview Techniques"]


def test_old_core_ml_modules_do_not_count_as_bucket_1():
    core = [r("ML : Supervised Algorithms"), r("ML : Adv Supervised Algorithms"),
            r("ML : Unsupervised and RecSys"), r("MLOps")]
    assert completed_default_modules("dsml", core) == []


def test_new_names_of_those_modules_do_count():
    new = [r("Supervised Machine Learning with AI"), r("Un-supervised Machine Learning with AI"),
           r("Time Series and Recommender Systems with AI Workflows")]
    assert len(completed_default_modules("dsml", new)) == 3
