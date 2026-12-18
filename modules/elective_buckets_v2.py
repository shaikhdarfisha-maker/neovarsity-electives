"""
Numbered elective buckets by program (phase 5). NOT wired into the daily run.

Final rules from the design doc:
  * Rules are by program only. No Beginner / Intermediate / Advanced split.
  * Every learner of a program sees the same buckets.
  * Bucket 1 is the default for both programs.
  * Academy has 3 active buckets (Bucket 4 is not active). DSML has 2.
  * Nothing here recommends or assigns a bucket. The learner chooses.

The old A/B/C config (modules/elective_config.py) is left untouched, because the
live form, the form parser and Batch Master still use it.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Set

from modules.module_mapping import load_mapping, normalise_name

DEFAULT_BUCKET = "1"

BUCKETS: Dict[str, Dict[str, List[str]]] = {
    "academy": {
        "1": [
            "Data Engineering",
            "DSA Edge: Advanced Patterns & Interview Techniques",
            "Product Management for Engineers",
        ],
        "2": [
            "Advanced Analytics with Python, Pandas & AI Workflows",
            "Statistics, Experimentation & AI for Data-Driven Decisions",
            "Advanced Product Analytics",
            "Mathematical Foundations for AI",
            "Machine Learning with AI Workflows",
        ],
        "3": [
            "Linux and Shell Scripting 1",
            "Linux and Shell Scripting 2",
            "DevOps Tools 1",
            "DevOps Tools 2",
            "AWS 1",
        ],
    },
    "dsml": {
        "1": [
            "Domain Analytics",
            "AI For everyone",
            "Supervised Machine Learning with AI",
            "Un-supervised Machine Learning with AI",
            "Time Series and Recommender Systems with AI Workflows",
            "MLOps & AI Deployment",
            "Deep Learning & Neural Networks",
            "AI for Computer Vision",
            "AI for Natural Language Processing",
        ],
        "2": [
            "Distributed System Design & AI-Integrated Architectures",
            "Data Engineering",
            "Product Management for Engineers",
        ],
    },
}


@dataclass
class BucketPlan:
    allowed_buckets: List[str]
    default_bucket: Optional[str]
    form_trigger: str   # "SEND_FORM" or "NO_FORM"
    reason: str


def allowed_buckets(program: str) -> List[str]:
    return list(BUCKETS.get(str(program or "").lower(), {}).keys())


def bucket_modules(program: str, bucket: str) -> List[str]:
    return list(BUCKETS.get(str(program or "").lower(), {}).get(str(bucket), []))


def plan_for(program: str, status: str) -> BucketPlan:
    """
    Form trigger and bucket options for one decided learner.

    Only ELIGIBLE learners get the form. Everyone sees every active bucket of
    their program, with Bucket 1 as the fallback default.
    """
    buckets = allowed_buckets(program)
    if status != "ELIGIBLE":
        return BucketPlan([], None, "NO_FORM", f"Status is {status}, no form.")
    if not buckets:
        return BucketPlan([], None, "NO_FORM", f"No buckets configured for program {program!r}.")
    return BucketPlan(buckets, DEFAULT_BUCKET, "SEND_FORM",
                      f"Eligible. Buckets {', '.join(buckets)}, default {DEFAULT_BUCKET}.")


# --------------------------------------------------------------------------- #
# Default bucket already done -> no form (DSML and Academy)
# --------------------------------------------------------------------------- #

# In DSML 2.0 these old modules were CORE, not electives, so they never count as
# Bucket 1 evidence, even though the mapping file links them to new Bucket 1 names:
#   MLOps (the base module), ML : Supervised Algorithms,
#   ML : Adv Supervised Algorithms, ML : Unsupervised and RecSys.
# Only their new 3.0 names count. Old Neural Networks, Computer Vision, NLP and
# Domain Analytics were electives and still count.
_NOT_BUCKET_EVIDENCE = {
    normalise_name(name)
    for name in (
        "MLOps",
        "ML : Supervised Algorithms",
        "ML : Adv Supervised Algorithms",
        "ML : Unsupervised and RecSys",
    )
}


@lru_cache(maxsize=None)
def _default_bucket_keys(program: str) -> Dict[str, str]:
    """name key -> canonical bucket module name, old and new spellings."""
    keys: Dict[str, str] = {}
    modules = BUCKETS.get(program, {}).get(DEFAULT_BUCKET, [])
    for module in modules:
        keys[normalise_name(module)] = module
    for row in load_mapping():
        new_key = normalise_name(row.new_name)
        old_key = normalise_name(row.old_name)
        for module in modules:
            if normalise_name(module) == new_key and old_key:
                keys[old_key] = module
    # old Academy default bucket B: "DSA for Competitive Programming" is the old DSA Edge
    if program == "academy":
        keys[normalise_name("DSA for Competitive Programming")] = (
            "DSA Edge: Advanced Patterns & Interview Techniques")
    # old Academy bucket B name of DSA Edge (confirmed by the team)
    if program == "academy":
        keys[normalise_name("DSA for Competitive Programming")] = (
            "DSA Edge: Advanced Patterns & Interview Techniques")
    # old default bucket A of DSML beginners
    if program == "dsml":
        for old, new in (("Neural Networks", "Deep Learning & Neural Networks"),
                         ("Computer Vision", "AI for Computer Vision"),
                         ("Natural Language Processing", "AI for Natural Language Processing")):
            keys[normalise_name(old)] = new
    for key in _NOT_BUCKET_EVIDENCE:
        keys.pop(key, None)
    return keys


# A learner with this many (or more) COMPLETED default bucket modules gets no
# form. Academy: 1 or more. DSML depends on the curriculum version (operator
# decision 2026-12-18): 2.0 default bucket counts as done at 1 module, 3.0 at 3.
NO_FORM_AT_LEAST = {"academy": 1}
NO_FORM_AT_LEAST_DSML = {"2.0": 1, "3.0": 3}
# Unknown/blank DSML curriculum: fall back to the 2.0 rule (the live cohort).
_DSML_DEFAULT_LIMIT = 1


def no_form_limit(program: str, curriculum_version: str = "") -> int:
    """How many completed default-bucket modules mean 'no form' for this learner."""
    program = str(program).lower()
    if program == "dsml":
        return NO_FORM_AT_LEAST_DSML.get(
            str(curriculum_version or "").strip(), _DSML_DEFAULT_LIMIT
        )
    return NO_FORM_AT_LEAST.get(program, 1)


def completed_default_modules(program: str, records: Iterable) -> List[str]:
    """
    Default (Bucket 1) modules the learner has COMPLETED, old or new name.
    A learner with at least one needs no form. In progress ("locked") does not count.
    DSML and Academy.
    """
    program = str(program).lower()
    if program not in BUCKETS:
        return []
    keys = _default_bucket_keys(program)
    done: Set[str] = set()
    for record in records or []:
        if str(record.status).strip().lower() == "completed":
            module = keys.get(normalise_name(record.name))
            if module:
                done.add(module)
    return sorted(done)


def plan_with_history(
    program: str, status: str, records: Iterable, curriculum_version: str = ""
) -> tuple:
    """
    plan_for() plus the default bucket rule. Returns (plan, completed_default_modules).

    An ELIGIBLE learner with enough completed default bucket modules
    (no_form_limit — DSML threshold depends on curriculum_version) gets
    form_trigger "ALREADY_COMPLETED" and no buckets.
    """
    plan = plan_for(program, status)
    done = completed_default_modules(program, records) if status == "ELIGIBLE" else []
    limit = no_form_limit(program, curriculum_version)
    if done and len(done) >= limit:
        plan.form_trigger, plan.allowed_buckets = "ALREADY_COMPLETED", []
        plan.reason = (f"Completed {len(done)} default bucket modules "
                       f"(no form at {limit} or more).")
    return plan, done
