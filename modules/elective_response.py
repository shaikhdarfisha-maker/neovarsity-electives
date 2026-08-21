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


def get_selected_bucket(
    response: dict[str, Any],
    *,
    program: str,
    track: str,
) -> Optional[str]:
    """Extract the bucket selected for the learner's program/track."""

    if program == "academy":
        if track in {"Beg", "Intermediate"}:
            question_id = BUCKET_QUESTION_IDS[
                "academy_beginner_intermediate"
            ]
        elif track == "Advanced":
            question_id = BUCKET_QUESTION_IDS[
                "academy_advanced"
            ]
        else:
            return None

    elif program == "dsml":
        if track == "Beg":
            question_id = BUCKET_QUESTION_IDS[
                "dsml_beginner"
            ]
        elif track == "Int/Adv":
            question_id = BUCKET_QUESTION_IDS[
                "dsml_intermediate_advanced"
            ]
        else:
            return None

    else:
        return None

    return normalize_bucket_selection(get_answer(response, question_id))
