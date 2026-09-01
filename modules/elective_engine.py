"""
Eligibility engine for Neovarsity Electives.

Important:
- This module only determines eligibility.
- It does NOT send forms.
- It does NOT assign buckets.
- It fails closed when required information is missing or ambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from modules.elective_config import ELECTIVE_CONFIG


@dataclass
class EligibilityResult:
    eligible: bool
    status: str
    program: str
    track: str
    reason: str
    default_bucket: Optional[str] = None


def _normalise_program(program: str) -> Optional[str]:
    value = str(program or "").strip().lower()

    if value in {"academy", "dsml"}:
        return value

    return None


def _normalise_track(program: str, track: str) -> Optional[str]:
    value = str(track or "").strip().lower()

    if program == "academy":
        mapping = {
            "beg": "beginner",
            "beginner": "beginner",
            "intermediate": "intermediate",
            "advanced": "advanced",
        }
        return mapping.get(value)

    if program == "dsml":
        mapping = {
            "beg": "beginner",
            "beginner": "beginner",
            "int/adv": "intermediate_advanced",
        }
        return mapping.get(value)

    return None


def _get_config_track(program: str, track: str) -> Optional[dict]:
    if program == "academy":
        return ELECTIVE_CONFIG["academy"].get(track)

    if program == "dsml":
        if track == "beginner":
            return ELECTIVE_CONFIG["dsml"]["beginner"]

        if track == "intermediate_advanced":
            # DSML Intermediate and Advanced currently use the same buckets.
            return ELECTIVE_CONFIG["dsml"]["intermediate"]

    return None


def _is_completed(value: object) -> bool:
    return str(value or "").strip().lower() == "completed"


def check_eligibility(learner: dict) -> EligibilityResult:
    """
    Determine whether one learner is ready for elective selection.

    Core-completion rules:

    Academy:
      - backend_lld_1
      - backend_lld_2
      - backend_lld_3

    DSML:
      - base_module_completed = 1

    If required information is missing or ambiguous, the learner is sent
    to manual review rather than being auto-processed.
    """

    program = _normalise_program(learner.get("_program"))

    if not program:
        return EligibilityResult(
            eligible=False,
            status="NEEDS_REVIEW",
            program=str(learner.get("_program") or ""),
            track=str(learner.get("batch_persona") or ""),
            reason="Unknown or missing program.",
        )

    raw_track = str(learner.get("batch_persona") or "").strip()
    track = _normalise_track(program, raw_track)

    if not track:
        return EligibilityResult(
            eligible=False,
            status="NEEDS_REVIEW",
            program=program,
            track=raw_track,
            reason="Unknown or unsupported track.",
        )

    config = _get_config_track(program, track)

    if not config:
        return EligibilityResult(
            eligible=False,
            status="NEEDS_REVIEW",
            program=program,
            track=raw_track,
            reason="No elective configuration exists for this program/track.",
        )

    # ---------------------------------------------------------------
    # Already in an NV elective batch -> already placed, exclude.
    # NV elective batches are named "Nv academy ... elective ..." /
    # "Nv DSML ... Elective ...".
    # ---------------------------------------------------------------

    current_batch = str(learner.get("current_batch") or "").strip().lower()
    if current_batch.startswith("nv"):
        return EligibilityResult(
            eligible=False,
            status="IN_ELECTIVE_BATCH",
            program=program,
            track=raw_track,
            reason=f"Already in an NV elective batch ({learner.get('current_batch')}).",
        )

    # ---------------------------------------------------------------
    # DSML core completion
    # ---------------------------------------------------------------

    if program == "dsml":
        if "base_module_completed" not in learner:
            return EligibilityResult(
                eligible=False,
                status="NEEDS_REVIEW",
                program=program,
                track=raw_track,
                reason="DSML base_module_completed field is missing.",
            )

        base_val = str(learner.get("base_module_completed")).strip()
        if base_val not in ("0", "1"):
            return EligibilityResult(
                eligible=False,
                status="NEEDS_REVIEW",
                program=program,
                track=raw_track,
                reason=f"DSML base_module_completed is not 0 or 1 ({base_val!r}).",
            )

        # base_module_completed == 1 -> already done, exclude from the form.
        if base_val == "1":
            return EligibilityResult(
                eligible=False,
                status="COMPLETED_ELECTIVES",
                program=program,
                track=raw_track,
                reason="DSML base_module_completed = 1 (already done) — excluded.",
            )
        # base_val == "0" -> eligible (still needs to choose).

    # ---------------------------------------------------------------
    # Academy core completion
    # ---------------------------------------------------------------

    else:
        backend = ["backend_lld_1", "backend_lld_2", "backend_lld_3"]
        fullstack = ["fullstack_lld_1", "fullstack_lld_2", "fullstack_lld_3"]

        missing_fields = [m for m in (backend + fullstack + ["hld"]) if m not in learner]

        if missing_fields:
            return EligibilityResult(
                eligible=False,
                status="NEEDS_REVIEW",
                program=program,
                track=raw_track,
                reason=(
                    "Required completion fields missing: "
                    + ", ".join(missing_fields)
                    + "."
                ),
            )

        # Core-complete once the learner finishes their track's LLD 1-3
        # (Backend OR Fullstack) AND High Level Design.
        lld_done = (
            all(_is_completed(learner.get(m)) for m in backend)
            or all(_is_completed(learner.get(m)) for m in fullstack)
        )
        hld_done = _is_completed(learner.get("hld"))

        if not (lld_done and hld_done):
            missing_bits = []
            if not lld_done:
                missing_bits.append("LLD (Backend or Fullstack 1/2/3)")
            if not hld_done:
                missing_bits.append("HLD")
            return EligibilityResult(
                eligible=False,
                status="NOT_READY",
                program=program,
                track=raw_track,
                reason="Core modules incomplete: " + ", ".join(missing_bits) + ".",
            )

    # ---------------------------------------------------------------
    # Academy Beg/Int: already completed the default electives?
    # Default bucket B = DSA for Competitive Programming, Data Engineering,
    # Product Management. If all three are done, they don't need the form.
    # ---------------------------------------------------------------

    if program == "academy" and track in ("beginner", "intermediate"):
        default_modules = ("dsa_for_cp", "data_eng", "product_manager")
        if all(_is_completed(learner.get(m)) for m in default_modules):
            return EligibilityResult(
                eligible=False,
                status="COMPLETED_ELECTIVES",
                program=program,
                track=raw_track,
                reason="Already completed the default electives (DSA, Data Engineering, PM).",
            )

    # ---------------------------------------------------------------
    # Eligible
    # ---------------------------------------------------------------

    return EligibilityResult(
        eligible=True,
        status="ELIGIBLE",
        program=program,
        track=raw_track,
        reason="Required core modules are completed.",
        default_bucket=config.get("default_bucket"),
    )


def classify_academy_flavor(learner: dict) -> Optional[str]:
    """Decide an Academy learner's Bucket-A flavor from LLD progress.

    Compares how many `fullstack_lld_1..4` vs `backend_lld_1..4` modules are
    "completed": more fullstack -> 'fullstack', more backend -> 'backend',
    tie or neither -> None (ambiguous; caller must flag for manual review).

    Only meaningful for Academy Bucket A; other buckets/programs ignore it.
    """
    def _done(value: object) -> bool:
        return str(value or "").strip().lower() == "completed"

    backend = sum(_done(learner.get(f"backend_lld_{i}")) for i in range(1, 5))
    fullstack = sum(_done(learner.get(f"fullstack_lld_{i}")) for i in range(1, 5))
    if fullstack > backend:
        return "fullstack"
    if backend > fullstack:
        return "backend"
    return None