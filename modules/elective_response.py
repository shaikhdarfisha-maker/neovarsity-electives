"""
Parse Google Form responses for Neovarsity elective selection.
"""

from __future__ import annotations

import re
from typing import Any, Optional


EMAIL_QID = "42407829"

BUCKET_QUESTION_IDS = {
    "academy_beginner_intermediate": "72e171b1",
    "academy_advanced": "1244c667",
    "dsml_beginner": "62539de7",
    "dsml_intermediate_advanced": "3f432fb5",
}


def get_answer(response: dict[str, Any], question_id: str) -> Optional[str]:
    """Return the first text answer for a question ID."""
    answer = response.get("answers", {}).get(question_id)

    if not answer:
        return None

    text_answers = answer.get("textAnswers", {}).get("answers", [])

    if not text_answers:
        return None

    return text_answers[0].get("value")


def get_email(response: dict[str, Any]) -> Optional[str]:
    """Extract learner email from the form response."""
    return get_answer(response, EMAIL_QID)


def normalize_bucket_selection(selected: Optional[str]) -> Optional[str]:
    """Convert Google Form bucket label to internal bucket key."""
    if not selected:
        return None

    match = re.match(r"Elective Bucket\s+([A-Z0-9]+)\s*-", selected.strip())
    if match:
        return match.group(1)

    return selected.strip()


def _bucket_question_id(program: str, track: str) -> Optional[str]:
    """The form question ID that holds this program/track's bucket choice."""
    if program == "academy":
        if track in {"Beg", "Intermediate"}:
            return BUCKET_QUESTION_IDS["academy_beginner_intermediate"]
        if track == "Advanced":
            return BUCKET_QUESTION_IDS["academy_advanced"]
        return None

    if program == "dsml":
        if track == "Beg":
            return BUCKET_QUESTION_IDS["dsml_beginner"]
        if track == "Int/Adv":
            return BUCKET_QUESTION_IDS["dsml_intermediate_advanced"]
        return None

    return None


def get_selected_bucket_raw(
    response: dict[str, Any],
    *,
    program: str,
    track: str,
) -> Optional[str]:
    """The full option text the learner picked, e.g.
    'Elective Bucket A - (Advance Programming Concepts / ...)'. Kept verbatim
    for human-readable display; use get_selected_bucket() for the A/B/C key."""
    question_id = _bucket_question_id(program, track)
    if not question_id:
        return None
    answer = get_answer(response, question_id)
    return answer.strip() if answer else None


def get_selected_bucket(
    response: dict[str, Any],
    *,
    program: str,
    track: str,
) -> Optional[str]:
    """Extract the bucket selected for the learner's program/track (A/B/C key)."""
    question_id = _bucket_question_id(program, track)
    if not question_id:
        return None
    return normalize_bucket_selection(get_answer(response, question_id))
