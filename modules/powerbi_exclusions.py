"""
Exact "already completed their default electives" check (Power BI x roster).

Pairs the Power BI per-module completion export (modules.powerbi_completion)
with the authoritative per-learner roster join (modules.elective_output.
build_output), which knows each learner's real program, track, default bucket,
and form_status. That removes the guesswork of the standalone review: only
learners who are genuinely awaiting an invite (form_status == FORM_REQUIRED)
AND who have completed EVERY module of their OWN default bucket are flagged.

READ-ONLY and decision-free on its own. `find_already_completed()` returns a
review list; applying the exclusion (marking them terminal in Form Tracking)
is a separate, explicitly-confirmed step — the flow stays review-first.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from modules.elective_config import ELECTIVE_CONFIG
from modules.powerbi_completion import (
    completed_bucket,
    has_completed,
    missing_from_bucket,
)

# build_output()'s track labels -> ELECTIVE_CONFIG track keys. Only tracks that
# actually have a default bucket matter here (academy beginner/intermediate -> B,
# dsml beginner -> A); Int/Adv and advanced carry no default and are skipped.
_TRACK_KEY = {
    "beg": "beginner",
    "beginner": "beginner",
    "intermediate": "intermediate",
    "advanced": "advanced",
}


def default_bucket_modules(
    program: Optional[str], track: Optional[str], default_bucket: Optional[str]
) -> Optional[List[str]]:
    """
    The configured module list for a learner's default bucket, or None if the
    program/track/bucket can't be resolved (fail closed -> not flagged).
    """
    if not program or not track or not default_bucket:
        return None
    track_key = _TRACK_KEY.get(str(track).strip().lower())
    if not track_key:
        return None
    try:
        return ELECTIVE_CONFIG[str(program).strip().lower()][track_key]["buckets"][
            str(default_bucket).strip().upper()
        ]
    except KeyError:
        return None


def load_completion_map():
    """
    Best-effort (completed_by_email, export_path) from the latest Power BI
    export in ~/Downloads. Returns ({}, None) when no export is present or it
    can't be read — callers then FAIL OPEN (invite normally) rather than
    withhold invites on missing data.
    """
    from modules.powerbi_completion import find_latest_export, load_completed_modules

    try:
        path = find_latest_export()
        if not path:
            return {}, None
        return load_completed_modules(path), path
    except Exception:  # noqa: BLE001
        return {}, None


def skip_invite_powerbi(
    row: Dict[str, Any], completed_by_email: Dict[str, Set[str]]
) -> bool:
    """
    Power BI rule for "don't invite this learner": a DSML beginner who has
    completed AT LEAST ONE module of their default bucket (bucket A = Neural
    Networks / Computer Vision / Natural Language Processing).

    Scoped to DSML on purpose. Only DSML beginners have a default bucket, so
    this naturally targets them; Academy is left untouched, because an
    "at least one" rule there would wrongly drop learners who merely finished
    one common core module (e.g. Product Management).

    False when: not DSML, no default bucket, absent from the export, or none
    of the bucket modules completed.
    """
    if str(row.get("program") or "").strip().lower() != "dsml":
        return False
    modules = default_bucket_modules(
        row.get("program"), row.get("track"), row.get("default_bucket")
    )
    if not modules:
        return False
    done = completed_by_email.get(str(row.get("email") or "").strip().lower())
    if not done:
        return False
    return any(has_completed(done, m) for m in modules)


def find_already_completed(
    output_rows: List[Dict[str, Any]],
    completed_by_email: Dict[str, Set[str]],
) -> List[Dict[str, Any]]:
    """
    The learners the live invite path actually withholds — exactly the rows
    build_output() marked ALREADY_COMPLETED (DSML beginners who, under the
    Power BI rule, completed AT LEAST ONE default-bucket module and would
    otherwise have been invited). Learners who completed a module but were never
    invite-eligible anyway (NOT_ELIGIBLE / EXCLUDED / NEEDS_REVIEW) are NOT
    listed, so this count matches the live effect.

    `output_rows` is modules.elective_output.build_output(); `completed_by_email`
    is modules.powerbi_completion.load_completed_modules(). Each dict lists which
    bucket modules the learner actually completed.
    """
    candidates: List[Dict[str, Any]] = []
    for row in output_rows:
        if row.get("form_status") != "ALREADY_COMPLETED":
            continue
        modules = default_bucket_modules(
            row.get("program"), row.get("track"), row.get("default_bucket")
        ) or []
        done = completed_by_email.get(str(row.get("email") or "").strip().lower(), set())
        completed_here = [m for m in modules if has_completed(done, m)]
        candidates.append(
            {
                "email": str(row.get("email") or "").strip().lower(),
                "program": row.get("program"),
                "track": row.get("track"),
                "default_bucket": row.get("default_bucket"),
                "modules": " | ".join(completed_here),
            }
        )
    return candidates


def unflagged_debug(
    row: Dict[str, Any], completed_by_email: Dict[str, Set[str]]
) -> Optional[List[str]]:
    """
    For one FORM_REQUIRED row, which default-bucket modules are still missing
    (why they were NOT flagged). None if they have no default bucket. Handy for
    spot-checking a specific learner during review.
    """
    modules = default_bucket_modules(
        row.get("program"), row.get("track"), row.get("default_bucket")
    )
    if not modules:
        return None
    done = completed_by_email.get(str(row.get("email") or "").strip().lower(), set())
    return missing_from_bucket(done, modules)
