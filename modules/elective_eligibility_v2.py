"""
Eligibility check on Power BI module history (phase 2). NOT wired into the
daily run yet.

This sits beside modules/elective_engine.py and changes nothing in it. It
answers the same question ("is this learner ready for an elective?") from the
Power BI per-module export instead of the one-column-per-module roster fields,
and it matches old (2.0) and new (3.0) module names through modules.module_mapping.

Rules (the final ones from the design doc, by program only):

  Academy  HLD completed
           AND at least one of Backend Capstone (covers Backend LLD 4) or
               Fullstack LLD 4 (covers Full-stack Capstone) completed
           AND electives_started_or_completed <= 1
  DSML     base module completed
           (2.0: MLOps, 3.0: Cloud & Data Analytics on AWS)

Statuses reuse the existing vocabulary: ELIGIBLE, NOT_READY,
COMPLETED_ELECTIVES, IN_ELECTIVE_BATCH, NEEDS_REVIEW, NOT_ENROLLED. It fails
closed on ambiguity: an unreadable curriculum/elective count goes to NEEDS_REVIEW.
A learner missing from the export (no module activity yet) goes to NOT_ENROLLED —
not eligible, not a review case; they re-enter normally once they start modules.

Power BI module_status: "completed" = classes completed, "locked" = classes in
progress. Only "completed" meets a requirement. "locked" is kept in the evidence
for the later curriculum identification step.

Known gaps, on purpose (later phases):
  * Curriculum 2.0 / 3.0 identification is not done here. It does not change the
    result, because both curricula use the same requirements on canonical names.
  * The elective count now comes from the export (modules.elective_count), not
    the roster column. The roster value is kept in the evidence for comparison.
  * Bucket options and the default bucket are not set here.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from modules.curriculum_identification import (
    UNDETERMINED,
    CurriculumIdentifier,
    default_identifier,
)
from modules.elective_count import count_electives
from modules.elective_engine import EligibilityResult, _normalise_program
from modules.module_mapping import Registry, load_registry, normalise_name

# Learners whose batch year is this or older are too old for electives -> no form
# (operator decision 2026-12-18; default 2022). Override with ELECTIVE_BATCH_TOO_OLD_YEAR.
BATCH_TOO_OLD_YEAR = int(os.getenv("ELECTIVE_BATCH_TOO_OLD_YEAR", "2022"))

_BATCH_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"


def batch_year(batch: object) -> Optional[int]:
    """Parse the 4-digit year from a batch name like 'DSML Apr22 Beginner' -> 2022."""
    m = re.search(_BATCH_MONTH + r"\s*([0-9]{2})", str(batch or "").lower())
    return 2000 + int(m.group(1)) if m else None


# Having any Classical ML module in the history disqualifies a learner from the
# elective form (operator decision 2026-12-18).
_CLASSICAL_ML_KEYS = {normalise_name("Classical ML 1"), normalise_name("Classical ML 2")}


def _has_classical_ml(records: Iterable) -> bool:
    return any(normalise_name(r.name) in _CLASSICAL_ML_KEYS for r in (records or []))

COMPLETED = "completed"
LOCKED = "locked"

# requirement ids that make up each rule
ACADEMY_HLD = "ACAD_HLD"
ACADEMY_QUALIFIERS = ("ACAD_BACKEND_CAPSTONE", "ACAD_FULLSTACK_LLD4")
DSML_BASE = "DSML_BASE"

_EXPORT_COLUMNS = {"email", "module_name", "module_status"}


@dataclass(frozen=True)
class ModuleRecord:
    name: str       # original text from the export
    status: str     # lower-cased module_status ("completed", "locked", ...)


@dataclass
class Decision:
    result: EligibilityResult
    evidence: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Reading the export
# --------------------------------------------------------------------------- #

def load_module_records(path: str) -> Dict[str, List[ModuleRecord]]:
    """
    Read a Power BI export into {email (lower) -> [ModuleRecord, ...]}.

    Footer rows (Total, a blank row, Applied filters) carry no real email and are
    skipped. Every status is kept, so callers can tell in-progress from done.
    """
    import pandas as pd

    df = pd.read_excel(path, sheet_name=0)
    missing = _EXPORT_COLUMNS - {str(c).strip() for c in df.columns}
    if missing:
        raise ValueError(
            f"{path} is not a per-module completion export "
            f"(missing columns: {sorted(missing)})."
        )

    records: Dict[str, List[ModuleRecord]] = {}
    for email, name, status in zip(df["email"], df["module_name"], df["module_status"]):
        key = str(email or "").strip().lower()
        if "@" not in key or not str(name or "").strip() or str(name) == "nan":
            continue
        status_text = "" if str(status) == "nan" else str(status or "").strip().lower()
        records.setdefault(key, []).append(ModuleRecord(str(name).strip(), status_text))
    return records


# --------------------------------------------------------------------------- #
# Requirement status
# --------------------------------------------------------------------------- #

def requirement_state(
    registry: Registry, records: Iterable[ModuleRecord], requirement_id: str
) -> dict:
    """
    {"status": "completed" | "in_progress" | "none", "matched": [...]}

    A requirement counts once however many records match. Completed wins over
    in progress. Every matched record is listed for the audit log.
    """
    keys = registry.accepted_keys(requirement_id)
    matched = [
        {"name": r.name, "status": r.status}
        for r in records
        if normalise_name(r.name) in keys
    ]
    if any(m["status"] == COMPLETED for m in matched):
        status = "completed"
    elif any(m["status"] == LOCKED for m in matched):
        status = "in_progress"
    else:
        status = "none"
    return {"status": status, "matched": matched}


# --------------------------------------------------------------------------- #
# The check
# --------------------------------------------------------------------------- #

def _result(learner: dict, program: str, status: str, reason: str) -> EligibilityResult:
    return EligibilityResult(
        eligible=status == "ELIGIBLE",
        status=status,
        program=program,
        track=str(learner.get("batch_persona") or ""),
        reason=reason,
    )


def check_eligibility_v2(
    learner: dict,
    records: Optional[List[ModuleRecord]],
    registry: Optional[Registry] = None,
    identifier: Optional[CurriculumIdentifier] = None,
    require_curriculum: bool = False,
) -> Decision:
    """
    Decide eligibility for one learner.

    `records` is that learner's list from load_module_records(), or None when the
    learner is not in the export (or no export was loaded).

    The curriculum reading (2.0 / 3.0 / UNDETERMINED) is always added to the
    evidence. With require_curriculum=True an UNDETERMINED reading sends the
    learner to NEEDS_REVIEW. It is off by default because both curricula use the
    same requirements, so the reading does not change the result unless asked.
    """
    registry = registry or load_registry()
    raw_program = learner.get("_program")
    program = _normalise_program(raw_program)

    if not program:
        return Decision(_result(learner, str(raw_program or ""), "NEEDS_REVIEW",
                                "Unknown or missing program."))

    # Already placed in an NV elective batch: exclude first, as the current
    # engine does. No mapping lookup needed.
    current_batch = str(learner.get("current_batch") or "").strip().lower()
    if current_batch.startswith("nv"):
        return Decision(_result(
            learner, program, "IN_ELECTIVE_BATCH",
            f"Already in an NV elective batch ({learner.get('current_batch')}).",
        ))

    # Too-old batch: learners from a batch year <= BATCH_TOO_OLD_YEAR are past the
    # elective window — no form. (An unparseable batch year is left to proceed.)
    year = batch_year(learner.get("current_batch"))
    if year is not None and year <= BATCH_TOO_OLD_YEAR:
        return Decision(_result(
            learner, program, "BATCH_TOO_OLD",
            f"Batch {learner.get('current_batch')!r} (year {year}) is too old for electives — no form.",
        ))

    if records is None:
        # Not in the Power BI export = no module activity (e.g. enrolled but 0
        # credits / not started). With no data they can't be eligible and there's
        # nothing to review — classify NOT_ENROLLED (out of the review queue) so it
        # doesn't drown real review cases. They re-enter normally once they start.
        return Decision(_result(
            learner, program, "NOT_ENROLLED",
            "Not in the Power BI export (no module activity yet / not started).",
        ))

    # Learners who have a Classical ML module are not offered the elective form
    # (operator decision 2026-12-18).
    if _has_classical_ml(records):
        return Decision(_result(
            learner, program, "HAS_CLASSICAL_ML",
            "Has a Classical ML module — not offered the elective form.",
        ))

    reading = (identifier or default_identifier()).identify(records)
    evidence: dict = {"requirements": {}, "curriculum": reading.as_evidence()}

    # A learner whose curriculum (2.0/3.0) can't be read only needs a human if
    # they are OTHERWISE eligible — the curriculum decides their buckets. If they
    # are NOT_READY on their core modules anyway, the curriculum is irrelevant, so
    # don't clog the review queue. So the check is applied at the ELIGIBLE outcome
    # (via eligible()), not up front.
    curriculum_unknown = require_curriculum and reading.version == UNDETERMINED

    def eligible() -> Decision:
        if curriculum_unknown:
            return Decision(
                _result(learner, program, "NEEDS_REVIEW",
                        "Eligible on core modules, but the curriculum (2.0 or 3.0) is "
                        "unreadable. " + reading.reason),
                evidence,
            )
        return Decision(
            _result(learner, program, "ELIGIBLE", "Required core modules are completed."),
            evidence,
        )

    def state(requirement_id: str) -> dict:
        found = requirement_state(registry, records, requirement_id)
        evidence["requirements"][requirement_id] = found
        return found

    # ----------------------------- DSML ----------------------------------- #
    if program == "dsml":
        base = state(DSML_BASE)
        if base["status"] == "completed":
            return eligible()
        detail = (
            "base module is still in progress"
            if base["status"] == "in_progress"
            else "base module not found in the learner's history"
        )
        return Decision(
            _result(learner, program, "NOT_READY", f"Core modules incomplete: {detail}."),
            evidence,
        )

    # ---------------------------- Academy --------------------------------- #
    hld = state(ACADEMY_HLD)
    qualifier_states = {rid: state(rid) for rid in ACADEMY_QUALIFIERS}
    qualifier_done = any(s["status"] == "completed" for s in qualifier_states.values())

    if not (hld["status"] == "completed" and qualifier_done):
        missing = []
        if hld["status"] != "completed":
            missing.append("HLD")
        if not qualifier_done:
            missing.append("Backend Capstone or Fullstack LLD 4 (at least one)")
        return Decision(
            _result(learner, program, "NOT_READY",
                    "Core modules incomplete: " + ", ".join(missing) + "."),
            evidence,
        )

    # Elective count gate. Source: the Power BI export (started or completed
    # elective modules). The roster value is kept only as a cross-check.
    counted = count_electives(records)
    roster_raw = str(learner.get("electives_started_or_completed")).strip()
    evidence["electives"] = {
        "source": "powerbi",
        "count": counted["count"],
        "modules": counted["modules"],
        "roster_value": roster_raw,
    }
    if counted["count"] > 1:
        return Decision(
            _result(learner, program, "COMPLETED_ELECTIVES",
                    f"{counted['count']} elective modules started or completed (more than 1), excluded."),
            evidence,
        )

    return eligible()


# --------------------------------------------------------------------------- #
# Old vs new comparison (used by the shadow report)
# --------------------------------------------------------------------------- #

def compare_engines(
    learners: Iterable[dict],
    records_by_email: Dict[str, List[ModuleRecord]],
    registry: Optional[Registry] = None,
) -> List[dict]:
    """
    Run the current engine and the new one on the same learners.

    Returns one row per learner: email, program, old status, new status, whether
    they differ, and both reasons. Read-only. Nothing is written or sent.
    """
    from modules.elective_buckets_v2 import plan_with_history
    from modules.elective_engine import check_eligibility

    registry = registry or load_registry()
    rows = []
    for learner in learners:
        email = str(learner.get("email") or "").strip().lower()
        old = check_eligibility(learner)
        decision = check_eligibility_v2(learner, records_by_email.get(email), registry)
        new = decision.result
        _cv = decision.evidence.get("curriculum", {}).get("version", "")
        plan, done = plan_with_history(
            new.program, new.status, records_by_email.get(email), _cv
        )
        rows.append({
            "email": email,
            "program": new.program or old.program,
            "old_status": old.status,
            "new_status": new.status,
            "new_curriculum": decision.evidence.get("curriculum", {}).get("version", ""),
            "roster_electives": decision.evidence.get("electives", {}).get("roster_value", ""),
            "powerbi_electives": decision.evidence.get("electives", {}).get("count", ""),
            "already_completed": plan.form_trigger == "ALREADY_COMPLETED",
            "default_modules_done": "; ".join(done),
            "default_bucket_done": len(done),
            "new_form_trigger": plan.form_trigger,
            "differs": old.status != new.status,
            "old_reason": old.reason,
            "new_reason": new.reason,
        })
    return rows
