"""
Daily decision engine for the Neovarsity elective 7-day response window.

Given, per learner: when the form was sent (day 0), whether they have responded,
whether they've already been shifted, their last-reminder date, and today's
date — decide exactly ONE action for today:

    SHIFT   - learner responded and hasn't been shifted yet -> resolve batch + V2 shift
    REMIND  - learner hasn't responded and a reminder is due today
    CLOSE   - 7-day window elapsed with no response -> make NO change (default stays)
    WAIT    - nothing to do today
    SKIP    - row can't be evaluated (missing/invalid form_sent_date) -> report

This module is PURE: no Google, no browser, no I/O. It is the testable heart of
the flow. The daily runner calls decide()/plan_actions() and then performs the
side effects (send email, do the V2 shift, update the Form Tracking tab).

Rules (see project design):
  - A NON-RESPONDER is NEVER shifted. On day 7 we CLOSE and leave the default
    elective on the learner's dashboard untouched.
  - ONE reminder goes out, on the day in REMINDER_DAYS (day 4 = the 5th),
    self-healing across missed job runs.
  - A response is honoured whenever detected (any day), unless the row is
    already in a terminal state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

# Cadence: form goes out on the 1st (day 0), one reminder on the 5th (day 4),
# form closes at the end of the 7th — i.e. day 7 onward (the 8th) with no
# response -> CLOSE. Day-numbers are offsets from form_sent_date.
WINDOW_DAYS = 7           # day 7 onward with no response -> CLOSE (closed end of the 7th)
REMINDER_DAYS = (4,)      # one reminder, on day 4 (the 5th)

# Statuses that mean the learner is finished — no further action.
# 'no_change' = responded but chose their default bucket (already on it).
TERMINAL_STATUSES = {"done", "closed", "complete", "completed", "shifted", "no_change"}

# Decision kinds
SHIFT = "SHIFT"
REMIND = "REMIND"
CLOSE = "CLOSE"
WAIT = "WAIT"
SKIP = "SKIP"
HANDED_OFF = "HANDED_OFF"  # responded + resolved + handed to a human; awaiting manual shift

# Status value used while a learner waits for the manual admin-UI shift.
PENDING_SHIFT_STATUS = "pending_shift"


@dataclass
class Decision:
    kind: str
    reason: str
    day_number: Optional[int] = None


def _parse_date(value: object) -> Optional[date]:
    """Parse a sheet date cell to a date. Accepts date/datetime or common strings."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def decide(
    *,
    form_sent_date: object,
    responded: bool,
    shifted: bool,
    status: object,
    last_reminder_date: object,
    today: date,
    window_days: int = WINDOW_DAYS,
    reminder_days: tuple = REMINDER_DAYS,
) -> Decision:
    """Decide today's single action for one learner. Pure function."""

    st = str(status or "").strip().lower()

    # Already finished — leave it alone.
    if st in TERMINAL_STATUSES:
        return Decision(WAIT, f"Already terminal (status={status!r}).")

    sent = _parse_date(form_sent_date)
    if sent is None:
        return Decision(
            SKIP,
            "Missing/invalid form_sent_date — cannot evaluate the window.",
        )

    day_number = (today - sent).days

    if day_number < 0:
        return Decision(
            WAIT,
            f"Form sent in the future ({sent.isoformat()}); nothing today.",
            day_number,
        )

    # A response is honoured whenever we detect it (any day within reason),
    # as long as we haven't already shifted this learner.
    if responded:
        # "Shifted" is marked via the status column (terminal, handled above).
        if st == PENDING_SHIFT_STATUS:
            # Already resolved and handed to a human — awaiting the manual shift.
            # Don't re-list as a fresh SHIFT; surface as a stable pending item.
            return Decision(HANDED_OFF, "Handed off — awaiting manual shift.", day_number)
        return Decision(SHIFT, "Learner responded — resolve batch and shift.", day_number)

    # Non-responder past the window: CLOSE, make no change.
    if day_number >= window_days:
        return Decision(
            CLOSE,
            f"Day {day_number} >= {window_days} with no response — "
            "close, keep default elective (no shift).",
            day_number,
        )

    # Non-responder inside the window: reminders go out ONLY on the milestone
    # days (day 7 and day 14). Self-healing across missed runs: infer how many
    # milestones already got a reminder from the last reminder's day-offset, and
    # send if a newer milestone has since passed. Multiple runs on the same day
    # never double-send (once sent, already == passed).
    milestones = tuple(sorted(reminder_days))
    passed = sum(1 for d in milestones if day_number >= d)
    if passed == 0:
        return Decision(
            WAIT,
            f"Day {day_number} — before the first reminder day (day {milestones[0]}).",
            day_number,
        )
    last = _parse_date(last_reminder_date)
    already = 0
    if last is not None:
        last_offset = (last - sent).days
        already = sum(1 for d in milestones if last_offset >= d)
    if passed > already:
        return Decision(
            REMIND,
            f"Day {day_number} — reminder {already + 1} of {len(milestones)} due "
            f"(reminder days {milestones}).",
            day_number,
        )
    return Decision(
        WAIT,
        f"Day {day_number} — reminders up to date ({already}/{len(milestones)} sent).",
        day_number,
    )


# --------------------------------------------------------------------------- #
# Row shaping + batch planning (tolerant, but still pure — no network)
# --------------------------------------------------------------------------- #

def _norm(v: object) -> str:
    return str(v if v is not None else "").strip().lower()


def _truthy(v: object) -> bool:
    return _norm(v) in {"1", "true", "yes", "y", "done", "shifted", "complete", "completed"}


_TRACK_HEADER_ALIASES = {
    "email": ("email", "learner email", "e-mail"),
    "form_sent_date": ("form_sent_date", "form sent date", "sent date", "day0", "day 0"),
    "responded": ("responded", "response received", "has responded"),
    "shifted": ("shifted", "batch shifted", "shift done"),
    "last_reminder_date": ("last_reminder_date", "last reminder date", "last reminder"),
    "status": ("status", "state"),
    "resolved_batch": ("resolved_batch", "resolved batch", "shift batch", "batch name"),
    "enrolled_date": ("enrolled_date", "enrolled date", "added_on", "added on", "eligible_since"),
    "chosen_bucket": ("chosen_bucket", "chosen bucket", "responded bucket", "bucket chosen", "selected bucket"),
    "reminder_count": ("reminder_count", "reminder count", "reminders sent", "no of reminders"),
    "reminder_dates": ("reminder_dates", "reminder dates", "reminders sent on", "all reminders"),
    "shift_not_done_reason": ("shift_not_done_reason", "shift not done reason", "not shifted reason", "reason"),
}


def shape_tracking_row(raw: dict) -> dict:
    """Flatten a raw Form Tracking record into canonical field names (tolerant headers)."""
    lowered = {_norm(k): v for k, v in raw.items()}
    shaped: dict = {}
    for field_name, aliases in _TRACK_HEADER_ALIASES.items():
        value = ""
        for alias in aliases:
            if alias in lowered and str(lowered[alias]).strip() != "":
                value = lowered[alias]
                break
        shaped[field_name] = value
    shaped["_raw"] = raw
    return shaped


def plan_actions(
    rows: list[dict],
    *,
    responded_emails: set[str],
    today: date,
    window_days: int = WINDOW_DAYS,
    reminder_days: tuple = REMINDER_DAYS,
) -> list[tuple[str, Decision]]:
    """Decide today's action for every tracking row.

    `rows` are shaped rows (from shape_tracking_row). `responded_emails` is the
    set of lower-cased emails that have a form response (the live source of
    truth for "responded", not the stored flag). Returns [(email, Decision)].
    """
    responded_norm = {e.strip().lower() for e in responded_emails}
    out: list[tuple[str, Decision]] = []
    for row in rows:
        email = _norm(row.get("email"))
        responded = email in responded_norm or _truthy(row.get("responded"))
        decision = decide(
            form_sent_date=row.get("form_sent_date"),
            responded=responded,
            shifted=_truthy(row.get("shifted")),
            status=row.get("status"),
            last_reminder_date=row.get("last_reminder_date"),
            today=today,
            window_days=window_days,
            reminder_days=reminder_days,
        )
        out.append((row.get("email"), decision))
    return out


def summarize(actions: list[tuple[str, Decision]]) -> dict[str, int]:
    """Count actions by kind for a quick pre-run summary."""
    counts: dict[str, int] = {}
    for _, d in actions:
        counts[d.kind] = counts.get(d.kind, 0) + 1
    return counts
