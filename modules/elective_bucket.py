"""
Elective bucket options for Neovarsity.

This module:
- Gets all configured bucket options for an eligible learner.
- Does NOT recommend a bucket.
- Does NOT assign a bucket.
- Does NOT send forms.

Flow:
1. Eligible learner receives Google Form.
2. All configured buckets for their track are shown.
3. Learner selects a bucket.
4. Selected bucket is assigned later.
5. If there is no valid selection, the configured default bucket
   is used as the fallback.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from modules.elective_config import ELECTIVE_CONFIG


@dataclass
class BucketOptions:
    buckets: list[str]
    default_bucket: Optional[str]
    status: str
    reason: str


def get_bucket_modules(
    *,
    program: str,
    track: str,
    bucket: str,
) -> list[str]:
    """Return the elective modules mapped to a selected bucket."""
    if program == "academy":
        config = ELECTIVE_CONFIG["academy"].get(track)
    elif program == "dsml":
        config = ELECTIVE_CONFIG["dsml"].get(track)
    else:
        config = None

    if not config:
        return []

    return list(config.get("buckets", {}).get(bucket, []))


def get_bucket_options(
    *,
    program: str,
    track: str,
    default_bucket: Optional[str] = None,
) -> BucketOptions:
    """
    Return all configured bucket options for an eligible learner.

    No bucket is recommended here.

    The learner gets to choose from all configured buckets.
    The default bucket is only used later as a fallback if the
    learner does not provide a valid selection.
    """

    if program == "academy":
        config = ELECTIVE_CONFIG["academy"].get(track)

    elif program == "dsml":
        if track == "beginner":
            config = ELECTIVE_CONFIG["dsml"].get("beginner")
        elif track == "intermediate_advanced":
            config = ELECTIVE_CONFIG["dsml"].get("intermediate")
        else:
            config = None

    else:
        config = None

    if not config:
        return BucketOptions(
            buckets=[],
            default_bucket=default_bucket,
            status="NEEDS_REVIEW",
            reason="No bucket configuration exists for this program/track.",
        )

    buckets = list(config.get("buckets", {}).keys())

    if not buckets:
        return BucketOptions(
            buckets=[],
            default_bucket=default_bucket,
            status="NEEDS_REVIEW",
            reason="No buckets are configured for this program/track.",
        )

    configured_default = config.get("default_bucket")

    return BucketOptions(
        buckets=buckets,
        default_bucket=(
            default_bucket
            if default_bucket in buckets
            else configured_default
        ),
        status="FORM_REQUIRED",
        reason="All configured buckets are available for learner selection.",
    )
