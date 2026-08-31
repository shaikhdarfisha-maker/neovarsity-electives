"""
Dry-run daily runner for the Neovarsity elective flow.

Ties together the pieces already built — WITHOUT sending email or touching V2:

  1. Read the Form Tracking tab (per-learner window state).
  2. Read live Google Form responses (who has responded).
  3. Read eligibility + selected bucket (elective_output.build_output()).
  4. For each learner, decide today's action (elective_schedule.decide()).
  5. For responders, resolve the exact batch name (batch_master.resolve_batch()).
  6. Print a summary + detail table of what WOULD happen.

In dry-run (the default and only mode wired today) nothing is sent, shifted, or
written. The Gmail send and the V2 shift are added later; this runner is how we
watch the whole flow on real data first.

Safety rules honoured:
  - A responder whose selected bucket is missing/invalid is BLOCKED and reported,
    never guessed.
  - No batch mapping / ambiguous mapping -> BLOCKED and reported (never invents a name).
  - Non-responders are never shifted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from modules.batch_master import _norm_bucket, _norm_program, resolve_batch
from modules.elective_schedule import (
    CLOSE,
    REMIND,
    SHIFT,
    SKIP,
    WAIT,
    Decision,
    plan_actions,
    shape_tracking_row,
)

# Extra actions produced by resolving a SHIFT decision:
SHIFT_READY = "SHIFT_READY"      # responder + resolved batch name -> ready for V2
SHIFT_BLOCKED = "SHIFT_BLOCKED"  # responder but cannot proceed (report, do nothing)


@dataclass
class PlanItem:
    email: str
    action: str          # REMIND | CLOSE | WAIT | SKIP | SHIFT_READY | SHIFT_BLOCKED
    reason: str
    batch_name: Optional[str] = None
    selected_bucket: Optional[str] = None
    day_number: Optional[int] = None


def _resolve_shift(
    email: str,
    decision: Decision,
    learner: Optional[dict],
    batch_rows: list[dict],
    intake: str,
) -> PlanItem:
    """Turn a SHIFT decision into SHIFT_READY (with a name) or SHIFT_BLOCKED."""
    if learner is None:
        return PlanItem(
            email, SHIFT_BLOCKED,
            "Learner responded but has no eligibility/selection record — manual review.",
            day_number=decision.day_number,
        )

    program = learner.get("program")
    track = learner.get("track")
    selected = learner.get("selected_bucket")
    available = learner.get("available_buckets") or []

    if not selected:
        return PlanItem(
            email, SHIFT_BLOCKED,
            "Responded but no valid bucket parsed from the form — manual review.",
            day_number=decision.day_number,
        )

    allowed = {_norm_bucket(b) for b in available}
    if _norm_bucket(selected) not in allowed:
        return PlanItem(
            email, SHIFT_BLOCKED,
            f"Selected bucket {selected!r} is not in allowed buckets {available} — manual review.",
            selected_bucket=selected, day_number=decision.day_number,
        )

    # Academy Bucket A splits into Fullstack vs Backend, derived from the
    # learner's LLD progress. A true tie/zero can't be auto-decided.
    flavor = learner.get("academy_flavor")
    if _norm_program(program) == "academy" and _norm_bucket(selected) == "a" and not flavor:
        return PlanItem(
            email, SHIFT_BLOCKED,
            "Responded to Bucket A but Fullstack vs Backend is ambiguous "
            "(equal/zero LLD progress) — manual review.",
            selected_bucket=selected, day_number=decision.day_number,
        )

    res = resolve_batch(
        program=program, track=track, intake=intake,
        bucket=selected, flavor=flavor, rows=batch_rows,
    )
    if res.ok:
        return PlanItem(
            email, SHIFT_READY, res.reason,
            batch_name=res.batch_name, selected_bucket=selected,
            day_number=decision.day_number,
        )
    return PlanItem(
        email, SHIFT_BLOCKED, res.reason,
        selected_bucket=selected, day_number=decision.day_number,
    )


def build_plan(
    *,
    tracking_rows: list[dict],
    learner_index: dict[str, dict],
    responded_emails: set[str],
    batch_rows: list[dict],
    intake: str,
    today: date,
) -> list[PlanItem]:
    """Pure planning: join tracking + responders + Batch Master into PlanItems.

    `learner_index` maps lower-cased email -> {program, track, selected_bucket,
    available_buckets}. Pure — no network, so it is unit-testable offline.
    """
    plan: list[PlanItem] = []
    for email, decision in plan_actions(
        tracking_rows, responded_emails=responded_emails, today=today
    ):
        key = str(email or "").strip().lower()
        if decision.kind == SHIFT:
            plan.append(_resolve_shift(
                email, decision, learner_index.get(key), batch_rows, intake,
            ))
        else:
            plan.append(PlanItem(
                email, decision.kind, decision.reason,
                day_number=decision.day_number,
            ))
    return plan


def summarize_plan(plan: list[PlanItem]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in plan:
        counts[item.action] = counts.get(item.action, 0) + 1
    return counts


def format_plan(plan: list[PlanItem], *, intake: str, today: date) -> str:
    counts = summarize_plan(plan)
    order = [SHIFT_READY, REMIND, CLOSE, SHIFT_BLOCKED, SKIP, WAIT]
    lines = [
        "=" * 66,
        f"ELECTIVE DAILY RUN — DRY RUN (intake={intake}, today={today.isoformat()})",
        "=" * 66,
        f"Learners evaluated: {len(plan)}",
        "Actions: " + ", ".join(
            f"{k}={counts.get(k, 0)}" for k in order if counts.get(k, 0)
        ) or "Actions: none",
        "",
    ]

    def block(title: str, action: str, show_name: bool = False) -> None:
        items = [p for p in plan if p.action == action]
        if not items:
            return
        lines.append(f"{title} ({len(items)}):")
        for p in items:
            extra = f"  -> {p.batch_name}" if show_name and p.batch_name else ""
            lines.append(f"  {p.email}{extra}")
            if action in (SHIFT_BLOCKED, SKIP):
                lines.append(f"      reason: {p.reason}")
        lines.append("")

    block("SHIFT (ready for V2)", SHIFT_READY, show_name=True)
    block("REMIND (reminder email due)", REMIND)
    block("CLOSE (window elapsed, no change)", CLOSE)
    block("SHIFT BLOCKED (needs attention)", SHIFT_BLOCKED)
    block("SKIP (bad tracking data)", SKIP)
    # WAIT is the quiet majority — count only, don't list.
    if counts.get(WAIT):
        lines.append(f"WAIT (nothing today): {counts[WAIT]}")

    lines.append("")
    lines.append("DRY RUN — no emails sent, no shifts performed, nothing written.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Live I/O wrapper
# --------------------------------------------------------------------------- #

def _load_live(intake: str, today: date):
    """Fetch tracking rows, responders, learner index, and batch rows (live)."""
    from datetime import date as _date  # noqa: F401  (kept explicit for clarity)

    from modules.batch_master import get_batch_master_rows
    from modules.elective_output import build_output, _get_form_responses

    # Form Tracking tab lives in the same Elective workbook.
    import os
    import gspread
    from modules.batch_master import _get_client, SHEET_ID

    tracking_tab = os.getenv("FORM_TRACKING_TAB", "Form Tracking")
    client = _get_client()
    ss = client.open_by_key(SHEET_ID)
    ws = ss.worksheet(tracking_tab)
    tracking_rows = [shape_tracking_row(r) for r in ws.get_all_records()]

    responded_emails = set(_get_form_responses().keys())

    learner_index: dict[str, dict] = {}
    for row in build_output():
        email = str(row.get("email") or "").strip().lower()
        if email:
            learner_index[email] = row

    batch_rows = get_batch_master_rows()
    return tracking_rows, learner_index, responded_emails, batch_rows


def run(intake: str, *, today: Optional[date] = None, dry_run: bool = True) -> list[PlanItem]:
    """Fetch live data, build the plan, print it. Dry-run only for now."""
    if today is None:
        raise ValueError(
            "Pass today=date(...) explicitly (Date.now is intentionally not used here)."
        )
    if not dry_run:
        raise NotImplementedError(
            "Live mode (send + shift) is not wired yet — Gmail sender and V2 shift "
            "are the next pieces. Run in dry-run to preview the plan."
        )

    tracking_rows, learner_index, responded_emails, batch_rows = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking_rows,
        learner_index=learner_index,
        responded_emails=responded_emails,
        batch_rows=batch_rows,
        intake=intake,
        today=today,
    )
    print(format_plan(plan, intake=intake, today=today))
    return plan


if __name__ == "__main__":
    import sys
    from datetime import datetime

    if len(sys.argv) < 3:
        print("usage: python3 -m modules.elective_runner <intake> <YYYY-MM-DD>")
        print("example: python3 -m modules.elective_runner Sep26 2026-09-03")
        raise SystemExit(2)

    _intake = sys.argv[1]
    _today = datetime.strptime(sys.argv[2], "%Y-%m-%d").date()
    run(_intake, today=_today, dry_run=True)
