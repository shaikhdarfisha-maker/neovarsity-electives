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
from typing import Dict, List, Optional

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
