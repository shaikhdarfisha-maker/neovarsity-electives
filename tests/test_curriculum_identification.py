"""
Offline tests for curriculum identification (phase 3).
Run:  python3 -m pytest tests -q
"""

import pytest

from modules.curriculum_identification import (
    UNDETERMINED,
    V2_0,
    V3_0,
    default_identifier,
)
from modules.elective_eligibility_v2 import ModuleRecord, check_eligibility_v2
from modules.module_mapping import load_registry


@pytest.fixture(scope="module")
def ide():
    return default_identifier()


@pytest.fixture(scope="module")
def registry():
    return load_registry()


def rec(*pairs):
    return [ModuleRecord(n, s) for n, s in pairs]


OLD = ["Backend Project", "Data Structure Algorithms 1", "Low Level Design", "Advance Software Engineering"]
NEW = [
    "Foundations of Object-Oriented Design & Scalable Systems",
    "Applied Design & Machine Coding",
    "Web Platform Foundations & UI Systems",
]


def done(*names):
    return rec(*[(n, "completed") for n in names])


def test_two_old_only_modules_read_as_2_0(ide):
    reading = ide.identify(done(OLD[0], OLD[1]))
    assert reading.version == V2_0 and len(reading.old_only) == 2


def test_two_new_only_modules_read_as_3_0(ide):
    reading = ide.identify(done(NEW[0], NEW[1]))
    assert reading.version == V3_0 and len(reading.new_only) == 2


def test_one_module_is_never_enough(ide):
    reading = ide.identify(done(OLD[0]))
    assert reading.version == UNDETERMINED and "Not enough evidence" in reading.reason


def test_no_modules_is_undetermined(ide):
    assert ide.identify([]).version == UNDETERMINED


def test_mixed_with_enough_3_0_reads_as_3_0_migration(ide):
    # Both curricula present, but >= 2 3.0-only modules -> learner migrated to 3.0;
    # the 2.0-only modules are residue. (Eligibility still needs the 3.0 base.)
    reading = ide.identify(done(OLD[0], OLD[1], NEW[0], NEW[1]))
    assert reading.version == V3_0 and "migration" in reading.reason


def test_mixed_with_one_new_is_undetermined(ide):
    # Only one 3.0-only module alongside 2.0 ones is too weak to call it 3.0.
    reading = ide.identify(done(OLD[0], OLD[1], NEW[0]))
    assert reading.version == UNDETERMINED and "Both curricula appear" in reading.reason


def test_unchanged_names_are_neutral(ide):
    reading = ide.identify(done("Databases & SQL", "Databases & SQL "))
    assert reading.version == UNDETERMINED and reading.neutral == 1
    # neutral modules add nothing next to real evidence
    assert ide.identify(done("Databases & SQL", OLD[0], OLD[1])).version == V2_0


def test_locked_counts_but_other_statuses_do_not(ide):
    assert ide.identify(rec((OLD[0], "locked"), (OLD[1], "locked"))).version == V2_0
    assert ide.identify(rec((OLD[0], "enrolled"), (OLD[1], ""))).version == UNDETERMINED


def test_elective_modules_are_not_evidence(ide):
    # old elective names (ELECTIVE_CONFIG) and new bucket names are both ignored
    electives = done("DSA for Competitive Programming", "Product Analytics", "Linux and Shell Scripting 1", "AWS 1")
    reading = ide.identify(electives)
    assert reading.version == UNDETERMINED and reading.ignored_electives == 4


def test_names_not_in_the_csv_are_ignored(ide):
    reading = ide.identify(done("A Brand New Module", OLD[0], OLD[1]))
    assert reading.version == V2_0 and reading.unmapped == 1


def test_one_module_with_two_new_names_counts_once(ide):
    # HLD has two new names. A learner showing both is one logical module of evidence.
    reading = ide.identify(done("Distributed System Design & AI-Integrated Architectures", "System Design"))
    assert reading.version == UNDETERMINED and len(reading.new_only) == 1


def test_alias_spelling_takes_the_version_of_its_partner(ide):
    reading = ide.identify(done("Spreadsheets & Dashboarding with AI Storytelling", NEW[0]))
    assert reading.version == V3_0 and reading.unmapped == 0


def test_case_and_bracket_drift(ide):
    reading = ide.identify(done("introduction to programming beginner 1", "INTRODUCTION TO PROGRAMMING (BEGINNER) 2"))
    assert reading.version == V2_0


def test_evidence_is_readable(ide):
    ev = ide.identify(done(OLD[0], OLD[1])).as_evidence()
    assert ev["version"] == V2_0 and ev["old_only"] and ev["new_only"] == []


# --- link to eligibility ----------------------------------------------------

LEARNER = {
    "_program": "academy", "batch_persona": "Beginner", "current_batch": "Academy Oct25",
    "electives_started_or_completed": "0",
}


def test_curriculum_is_in_the_evidence(registry):
    records = done("High Level Design", "Backend Project", "Data Structure Algorithms 1")
    decision = check_eligibility_v2(LEARNER, records, registry)
    assert decision.result.status == "ELIGIBLE"
    assert decision.evidence["curriculum"]["version"] == V2_0


def test_undetermined_does_not_change_status_by_default(registry):
    records = done("High Level Design", "Backend Project")  # HLD + capstone only
    decision = check_eligibility_v2(LEARNER, records, registry)
    assert decision.evidence["curriculum"]["version"] == UNDETERMINED
    assert decision.result.status == "ELIGIBLE"


def test_undetermined_goes_to_review_when_required(registry):
    records = done("High Level Design", "Backend Project")
    decision = check_eligibility_v2(LEARNER, records, registry, require_curriculum=True)
    assert decision.result.status == "NEEDS_REVIEW"
    assert "Eligible on core modules" in decision.result.reason


def test_not_ready_with_unknown_curriculum_stays_not_ready(registry):
    # Core modules incomplete (HLD only, no capstone/qualifier) -> the curriculum
    # is irrelevant, so an unreadable curriculum must NOT send them to review.
    records = done("High Level Design")
    decision = check_eligibility_v2(LEARNER, records, registry, require_curriculum=True)
    assert decision.evidence["curriculum"]["version"] == UNDETERMINED
    assert decision.result.status == "NOT_READY"


def test_required_curriculum_passes_when_clear(registry):
    records = done("High Level Design", "Backend Project", "Data Structure Algorithms 1")
    decision = check_eligibility_v2(LEARNER, records, registry, require_curriculum=True)
    assert decision.result.status == "ELIGIBLE"


def test_nv_batch_and_missing_export_come_before_curriculum(registry):
    nv = dict(LEARNER, current_batch="Nv academy Dec25 elective bucket C")
    assert check_eligibility_v2(nv, [], registry, require_curriculum=True).result.status == "IN_ELECTIVE_BATCH"
    assert check_eligibility_v2(LEARNER, None, registry, require_curriculum=True).result.status == "NOT_ENROLLED"
