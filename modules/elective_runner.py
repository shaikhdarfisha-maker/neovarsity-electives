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

import os
from dataclasses import dataclass
from datetime import date
from typing import Optional

from modules.batch_master import _norm_bucket, _norm_program, resolve_batch
from modules.elective_mailer import (
    DEFAULT_DAILY_CAP,
    Mailer,
    build_initial_message,
    build_reminder_message,
)
from modules.schedule import get_batches_with_modules, schedule_for_learner
from modules.elective_schedule import (
    CLOSE,
    HANDED_OFF,
    PENDING_SHIFT_STATUS,
    REMIND,
    SHIFT,
    SKIP,
    TERMINAL_STATUSES,
    WAIT,
    WINDOW_DAYS,
    Decision,
    _parse_date,
    _truthy,
    decide,
    shape_tracking_row,
)

# Extra actions produced by resolving a SHIFT decision:
SHIFT_READY = "SHIFT_READY"      # responder + resolved batch name -> ready for V2
SHIFT_BLOCKED = "SHIFT_BLOCKED"  # responder but cannot proceed (report, do nothing)
ON_DEFAULT = "ON_DEFAULT"        # responder chose their default bucket -> already on it, no shift
INVITE = "INVITE"                # eligible, not yet invited -> send initial form invitation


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

    # Chose the default bucket -> already on it, no movement needed.
    default = learner.get("default_bucket")
    if default and _norm_bucket(selected) == _norm_bucket(default):
        return PlanItem(
            email, ON_DEFAULT,
            f"Selected the default bucket {selected!r} — already on it, no shift needed.",
            selected_bucket=selected, day_number=decision.day_number,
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
    shifted_emails: Optional[set[str]] = None,
) -> list[PlanItem]:
    """Pure planning: join tracking + responders + Batch Master into PlanItems.

    `learner_index` maps lower-cased email -> {program, track, selected_bucket,
    available_buckets}. Pure — no network, so it is unit-testable offline.
    """
    responded_norm = {e.strip().lower() for e in responded_emails}
    shifted_norm = {e.strip().lower() for e in (shifted_emails or set())}
    # email -> the batch name we recorded when the learner was handed off.
    handed_off_batch = {
        str(r.get("email") or "").strip().lower(): r.get("resolved_batch")
        for r in tracking_rows
    }

    plan: list[PlanItem] = []
    for row in tracking_rows:
        email = row.get("email")
        key = str(email or "").strip().lower()
        responded = key in responded_norm or _truthy(row.get("responded"))

        sent_blank = str(row.get("form_sent_date") or "").strip() == ""

        # A stored terminal status (e.g. no_change, closed) always wins,
        # even for a learner who was never actually sent the form —
        # historically unreachable (terminal statuses only ever resulted
        # from the normal post-invite flow below), but now reachable via a
        # manual one-off correction (e.g. discovering after the fact that
        # someone already completed their default electives outside the
        # form). Without this check, such a learner would fall straight
        # into the sent_blank/not-responded branch below and be re-invited,
        # silently ignoring the status that was deliberately set to stop that.
        if sent_blank and str(row.get("status") or "").strip().lower() in TERMINAL_STATUSES:
            continue

        # Exclusion rules only gate NOT-YET-INVITED learners. Anyone we've
        # already sent the form to (day 0 recorded) stays in the flow to the
        # end — reminders + shift/close if they respond — even if a newer
        # exclusion rule would now drop them. We never pull back an invitation
        # already sent. Newly-added exclusions apply going forward, to learners
        # not yet invited.
        lr = learner_index.get(key)
        # No current Academy/DSML roster record at all (e.g. they've left the
        # program, a typo'd email, or a stale pre-automation row) — there is
        # nothing to check eligibility against, so fail closed and don't
        # invite, rather than silently falling through to "not yet invited,
        # not responded -> invite" with zero verification. Matches this
        # codebase's existing never-guess principle everywhere else (batch
        # resolution, bucket parsing, etc.).
        if sent_blank and lr is None:
            continue
        if sent_blank and lr.get("form_status") != "FORM_REQUIRED":
            continue

        # Not yet invited (no day 0 recorded) and hasn't responded -> send the
        # initial invitation.
        if sent_blank and not responded:
            plan.append(PlanItem(email, INVITE,
                "Eligible, not yet invited — send initial form invitation.",
                day_number=None))
            continue

        # A response is honoured even if it arrived before a formal invite:
        # use today as a day-0 stand-in so it isn't skipped for a blank date.
        eff_sent = today.isoformat() if sent_blank else row.get("form_sent_date")
        # Form Tracking's `status` is the ONLY shifted-signal now — set via the
        # dashboard's "Mark shifted" button (modules/form_tracking.apply_updates).
        # Previously this also checked "Shifted or not?" in the raw Form
        # Responses sheet as an independent override; that's been collapsed
        # into this one source since a real UI write path now exists for it
        # (two sources that could silently disagree was never actually needed).
        decision = decide(
            form_sent_date=eff_sent,
            responded=responded,
            shifted=_truthy(row.get("shifted")),
            status=row.get("status"),
            last_reminder_date=row.get("last_reminder_date"),
            today=today,
        )
        if decision.kind == SHIFT:
            plan.append(_resolve_shift(
                email, decision, learner_index.get(key), batch_rows, intake,
            ))
        elif decision.kind == HANDED_OFF:
            plan.append(PlanItem(
                email, HANDED_OFF, decision.reason,
                batch_name=handed_off_batch.get(key),
                day_number=decision.day_number,
            ))
        else:
            plan.append(PlanItem(
                email, decision.kind, decision.reason,
                day_number=decision.day_number,
            ))

    # Rolling enrolment: learners who became eligible since the last run aren't
    # in Form Tracking yet — invite them too. (run() persists them on live send.)
    tracked = {str(r.get("email") or "").strip().lower() for r in tracking_rows}
    for email_l, lr in learner_index.items():
        if email_l in tracked:
            continue
        if lr.get("form_status") == "FORM_REQUIRED":
            plan.append(PlanItem(
                lr.get("email"), INVITE,
                "Newly eligible — not yet tracked; send initial invitation.",
                day_number=None,
            ))
    return plan


def summarize_plan(plan: list[PlanItem]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in plan:
        counts[item.action] = counts.get(item.action, 0) + 1
    return counts


def format_plan(plan: list[PlanItem], *, intake: str, today: date, dry_run: bool = True) -> str:
    counts = summarize_plan(plan)
    order = [INVITE, SHIFT_READY, REMIND, HANDED_OFF, CLOSE, SHIFT_BLOCKED, ON_DEFAULT, SKIP, WAIT]
    mode = "DRY RUN" if dry_run else "LIVE"
    lines = [
        "=" * 66,
        f"ELECTIVE DAILY RUN — {mode} (intake={intake}, today={today.isoformat()})",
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

    block("SHIFT — newly ready, hand off now", SHIFT_READY, show_name=True)
    block("PENDING MANUAL SHIFT — awaiting you (already handed off)", HANDED_OFF, show_name=True)
    block("REMIND (reminder email due)", REMIND)
    block("CLOSE (window elapsed, no change)", CLOSE)
    block("SHIFT BLOCKED (needs attention)", SHIFT_BLOCKED)
    block("SKIP (bad tracking data)", SKIP)
    # These are the quiet majority — count only, don't list.
    if counts.get(INVITE):
        lines.append(f"INVITE (send initial form invitation): {counts[INVITE]}")
    if counts.get(ON_DEFAULT):
        lines.append(f"ON DEFAULT (chose default bucket, no shift needed): {counts[ON_DEFAULT]}")
    if counts.get(WAIT):
        lines.append(f"WAIT (nothing today): {counts[WAIT]}")

    lines.append("")
    if dry_run:
        lines.append("DRY RUN — no emails sent, no shifts performed, nothing written.")
    else:
        lines.append("LIVE — sending emails and writing Form Tracking below.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Live I/O wrapper
# --------------------------------------------------------------------------- #

def _load_live(intake: str, today: date):
    """Fetch tracking rows, responders, learner index, and batch rows (live)."""
    from datetime import date as _date  # noqa: F401  (kept explicit for clarity)

    from modules.batch_master import get_batch_master_rows
    from modules.elective_output import build_output, _get_form_responses
    from modules.form_tracking import get_tracking_rows

    # Form Tracking is read source-agnostically (Sheets or Supabase, chosen by
    # is_configured()); the shaping layer is unchanged.
    tracking_rows = [shape_tracking_row(r) for r in get_tracking_rows()]

    responded_emails = set(_get_form_responses().keys())

    from modules.elective_output import get_shifted_emails
    shifted_emails = get_shifted_emails()

    learner_index: dict[str, dict] = {}
    for row in build_output():
        email = str(row.get("email") or "").strip().lower()
        if email:
            learner_index[email] = row

    batch_rows = get_batch_master_rows()
    return tracking_rows, learner_index, responded_emails, batch_rows, shifted_emails


def _get_form_url() -> str:
    """The form's public responder URL (env override, else fetched from the API)."""
    url = os.getenv("ELECTIVE_FORM_URL", "").strip()
    if url:
        return url
    from modules.elective_form import get_form, get_forms_service
    return get_form(get_forms_service()).get("responderUri", "")


def _reminder_fields(cur: dict, today: date) -> dict:
    """Fields to write when a reminder is sent: bump the count, append the date,
    and update last_reminder_date. `cur` is the learner's shaped tracking row."""
    raw = str(cur.get("reminder_count") or "").strip()
    count = (int(raw) if raw.isdigit() else 0) + 1
    dates = str(cur.get("reminder_dates") or "").strip()
    dates = f"{dates}, {today.isoformat()}" if dates else today.isoformat()
    return {
        "last_reminder_date": today.isoformat(),
        "reminder_count": str(count),
        "reminder_dates": dates,
    }


def _write_heartbeat(**info) -> None:
    """Record when the job last ran + what it sent, for the dashboard indicator.
    Best-effort: never let a heartbeat failure break a run."""
    try:
        import json
        from datetime import datetime
        os.makedirs("logs", exist_ok=True)
        info["at"] = datetime.now().isoformat(timespec="seconds")
        with open(os.path.join("logs", "last_run.txt"), "w") as fh:
            json.dump(info, fh)
    except Exception:  # noqa: BLE001
        pass


def run(
    intake: str,
    *,
    today: Optional[date] = None,
    dry_run: bool = True,
    daily_cap: Optional[int] = None,
    form_url: Optional[str] = None,
) -> list[PlanItem]:
    """Fetch live data, build the day's plan, print it, then handle reminders.

    dry_run=True (default): nothing is sent or written — the mailer composes and
    reports what it WOULD send, and Form Tracking is left untouched.

    dry_run=False (live): reminders are sent via Gmail (needs gmail.send — run
    reauth_gmail.py first), and Form Tracking is updated (last_reminder_date for
    each sent reminder, status=closed for day-15 closures). The actual V2 shift
    stays MANUAL in v1 — SHIFT_READY learners are listed as a hand-off, not moved.
    """
    if today is None:
        raise ValueError("Pass today=date(...) explicitly.")

    tracking_rows, learner_index, responded_emails, batch_rows, shifted_emails = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking_rows,
        learner_index=learner_index,
        responded_emails=responded_emails,
        batch_rows=batch_rows,
        intake=intake,
        today=today,
        shifted_emails=shifted_emails,
    )
    print(format_plan(plan, intake=intake, today=today, dry_run=dry_run))

    invite = [p for p in plan if p.action == INVITE]

    # MONTHLY BATCH: the initial form goes out only on the 1st of the month.
    # On every other day we still process reminders / closes / shifts, but new
    # invites are held — a learner who becomes eligible on the 10th is invited on
    # the next 1st, not immediately. Override with ELECTIVE_INVITE_DAY_OF_MONTH.
    # (The manual "Send initial invites" button, send_now(), is NOT gated — it is
    # an explicit operator override.)
    invite_day = int(os.getenv("ELECTIVE_INVITE_DAY_OF_MONTH", "1"))
    if today.day != invite_day and invite:
        print(
            f"MONTHLY BATCH: holding {len(invite)} initial invite(s) — they go out "
            f"on day {invite_day} of the month (today is day {today.day})."
        )
        invite = []

    remind = [p for p in plan if p.action == REMIND]
    close = [p for p in plan if p.action == CLOSE]
    shift_ready = [p for p in plan if p.action == SHIFT_READY]
    on_default = [p for p in plan if p.action == ON_DEFAULT]
    blocked = [p for p in plan if p.action == SHIFT_BLOCKED]
    cap = DEFAULT_DAILY_CAP if daily_cap is None else daily_cap

    # Same-day guard: the daily cap is per CALENDAR DAY, not per run. Count
    # emails already sent today (invites stamp form_sent_date, reminders stamp
    # last_reminder_date) and shrink today's remaining allowance, so a second
    # run in one day (e.g. a missed job catching up after a manual run) can
    # never push the day's total past the cap.
    already_today = 0
    for r in tracking_rows:
        if _parse_date(r.get("form_sent_date")) == today:
            already_today += 1
        if _parse_date(r.get("last_reminder_date")) == today:
            already_today += 1
    effective_cap = max(0, cap - already_today)
    if already_today:
        print(
            f"SAME-DAY GUARD: {already_today} email(s) already sent today; "
            f"remaining allowance {effective_cap} of {cap}."
        )

    tracked_now = {str(r.get("email") or "").strip().lower() for r in tracking_rows}
    newly_eligible = [p for p in invite
                      if str(p.email or "").strip().lower() not in tracked_now]

    # Personalized emails: each learner sees only their own program+persona
    # bucket schedule.
    url = form_url or _get_form_url()
    batches = get_batches_with_modules() if (invite or remind) else []

    def _sched(email: str) -> str:
        learner = learner_index.get((email or "").strip().lower(), {})
        return schedule_for_learner(
            program=learner.get("program", ""),
            track=learner.get("track", ""),
            batches=batches,
            flavor=learner.get("academy_flavor"),
        )

    # Reminders first, THEN new invites — so the daily cap never starves
    # time-sensitive alternate-day reminders in favour of (rolling) new invites.
    messages = []
    for p in remind:
        days_left = (WINDOW_DAYS - p.day_number) if isinstance(p.day_number, int) else None
        messages.append(build_reminder_message(
            p.email, form_url=url, days_left=days_left, schedule_text=_sched(p.email),
        ))
    for p in invite:
        messages.append(build_initial_message(
            p.email, form_url=url, days_total=WINDOW_DAYS, schedule_text=_sched(p.email),
        ))

    report = Mailer(dry_run=dry_run, daily_cap=effective_cap).send_batch(messages)
    print()
    print("EMAILS:", report.summary(), f"(invites={len(invite)}, reminders={len(remind)})")

    if dry_run:
        print(
            f"(dry-run) would: enrol {len(newly_eligible)} newly-eligible learner(s), "
            f"send {len(invite)} initial invite(s), {len(remind)} reminder(s); "
            f"mark {len(shift_ready)} pending_shift, {len(on_default)} no_change, "
            f"{len(close)} closed."
        )
        _write_heartbeat(mode="dry-run", invites=0, reminders=0,
                         invites_due=len(invite), reminders_due=len(remind))
        return plan

    # LIVE: write back only what actually happened.
    from modules import form_tracking

    # Rolling enrolment: add newly-eligible learners to Form Tracking first, so
    # their form_sent_date can be stamped below once the invite goes out.
    if newly_eligible:
        added = form_tracking.add_learners([p.email for p in newly_eligible])
        print("ENROLLED:", f"{added} newly-eligible learner(s) added to Form Tracking")

    sent = {email for email, status in report.log if status == "SENT"}
    track_by_email = {str(r.get("email") or "").strip().lower(): r for r in tracking_rows}
    updates: dict[str, dict[str, str]] = {}
    for p in invite:
        if p.email in sent:  # stamp day 0 only once the invite actually went out
            updates.setdefault(p.email, {})["form_sent_date"] = today.isoformat()
    for p in remind:
        if p.email in sent:
            cur = track_by_email.get(str(p.email or "").strip().lower(), {})
            updates.setdefault(p.email, {}).update(_reminder_fields(cur, today))
    for p in shift_ready:
        updates.setdefault(p.email, {})["status"] = PENDING_SHIFT_STATUS
        if p.batch_name:
            updates[p.email]["resolved_batch"] = p.batch_name
    for p in on_default:
        updates.setdefault(p.email, {})["status"] = "no_change"
    for p in close:
        updates.setdefault(p.email, {})["status"] = "closed"
    # Responded but the bucket couldn't be auto-resolved -> mark "responded" so
    # the sheet shows they replied (not still "open"). Non-terminal on purpose:
    # they still need a manual look (they surface in "Needs attention").
    for p in blocked:
        updates.setdefault(p.email, {})["status"] = "responded"

    # Record the bucket each responder chose so the Form Tracking sheet shows
    # who responded with which bucket. Store the FULL option text they picked
    # (e.g. "Elective Bucket A - (Advance Programming Concepts / ...)"), falling
    # back to the A/B/C key if the raw text isn't available.
    responded_norm = {e.strip().lower() for e in responded_emails}
    for p in plan:
        key = str(p.email or "").strip().lower()
        if key not in responded_norm:
            continue
        lr = learner_index.get(key) or {}
        bucket = lr.get("selected_bucket_raw") or p.selected_bucket or lr.get("selected_bucket")
        if bucket:
            updates.setdefault(p.email, {})["chosen_bucket"] = bucket

    res = form_tracking.apply_updates(updates)
    note = f"updated {res['updated']} learner row(s), {res['cells']} cell(s)"
    if res.get("missing"):
        note += f", {len(res['missing'])} email(s) not found in Form Tracking"
    print("FORM TRACKING:", note)
    _write_heartbeat(
        mode="live",
        invites=len([p for p in invite if p.email in sent]),
        reminders=len([p for p in remind if p.email in sent]),
    )
    return plan


def send_now(
    intake: str,
    kind: str,
    *,
    today: date,
    daily_cap: Optional[int] = None,
    form_url: Optional[str] = None,
) -> dict:
    """Send ONLY invites or ONLY reminders, live — for a one-click UI action.

    kind: "invite" or "reminder". Shares the per-calendar-day cap with any other
    sends today, dedups, writes the matching stamp (form_sent_date /
    last_reminder_date), and for invites enrols newly-eligible learners first.
    Returns a small summary dict. Does not touch shift/close statuses.
    """
    if kind not in ("invite", "reminder"):
        raise ValueError("kind must be 'invite' or 'reminder'")

    from modules.elective_mailer import comms_held
    if comms_held():
        return {"kind": kind, "due": 0, "sent": 0, "held": True,
                "cap_remaining_today": 0, "already_sent_today": 0, "enrolled": 0}

    # Pre-existing bug fixed here in passing: _load_live() has always returned
    # a 5-tuple (tracking_rows, learner_index, responded_emails, batch_rows,
    # shifted_emails), but this call site only unpacked 4 — a guaranteed
    # ValueError the moment send_now() actually reached this line. It never
    # surfaced because comms_held() (checked just above) has been true the
    # whole time this code existed, so this line was never actually executed
    # in production. Caught while touching this file for an unrelated change
    # (collapsing the shifted-signal in build_plan(), below).
    tracking_rows, learner_index, responded_emails, batch_rows, _shifted_emails = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking_rows, learner_index=learner_index,
        responded_emails=responded_emails, batch_rows=batch_rows,
        intake=intake, today=today,
    )
    invite = [p for p in plan if p.action == INVITE]
    remind = [p for p in plan if p.action == REMIND]
    targets = invite if kind == "invite" else remind

    cap = DEFAULT_DAILY_CAP if daily_cap is None else daily_cap
    already_today = 0
    for r in tracking_rows:
        if _parse_date(r.get("form_sent_date")) == today:
            already_today += 1
        if _parse_date(r.get("last_reminder_date")) == today:
            already_today += 1
    effective_cap = max(0, cap - already_today)

    url = form_url or _get_form_url()
    batches = get_batches_with_modules() if targets else []

    def _sched(email: str) -> str:
        learner = learner_index.get((email or "").strip().lower(), {})
        return schedule_for_learner(
            program=learner.get("program", ""), track=learner.get("track", ""),
            batches=batches, flavor=learner.get("academy_flavor"),
        )

    messages = []
    if kind == "reminder":
        for p in remind:
            days_left = (WINDOW_DAYS - p.day_number) if isinstance(p.day_number, int) else None
            messages.append(build_reminder_message(
                p.email, form_url=url, days_left=days_left, schedule_text=_sched(p.email),
            ))
    else:
        for p in invite:
            messages.append(build_initial_message(
                p.email, form_url=url, days_total=WINDOW_DAYS, schedule_text=_sched(p.email),
            ))

    report = Mailer(dry_run=False, daily_cap=effective_cap).send_batch(messages)
    sent = {email for email, status in report.log if status == "SENT"}

    from modules import form_tracking
    enrolled = 0
    if kind == "invite":
        tracked_now = {str(r.get("email") or "").strip().lower() for r in tracking_rows}
        newly = [p.email for p in invite
                 if str(p.email or "").strip().lower() not in tracked_now]
        if newly:
            enrolled = form_tracking.add_learners(newly)

    track_by_email = {str(r.get("email") or "").strip().lower(): r for r in tracking_rows}
    updates: dict[str, dict[str, str]] = {}
    for p in targets:
        if p.email not in sent:
            continue
        if kind == "invite":
            updates.setdefault(p.email, {})["form_sent_date"] = today.isoformat()
        else:
            cur = track_by_email.get(str(p.email or "").strip().lower(), {})
            updates.setdefault(p.email, {}).update(_reminder_fields(cur, today))
    if updates:
        form_tracking.apply_updates(updates)

    _write_heartbeat(
        mode="manual",
        invites=len(sent) if kind == "invite" else 0,
        reminders=len(sent) if kind == "reminder" else 0,
    )
    return {
        "kind": kind,
        "due": len(targets),
        "sent": len(sent),
        "cap_remaining_today": effective_cap,
        "already_sent_today": already_today,
        "enrolled": enrolled,
    }


if __name__ == "__main__":
    import socket
    import sys
    from datetime import datetime

    # Never let a network call hang forever — a stuck run would block all future
    # scheduled runs (launchd won't overlap a still-"running" job).
    socket.setdefaulttimeout(120)

    if len(sys.argv) < 3:
        print("usage: python3 -m modules.elective_runner <intake> <YYYY-MM-DD> [live] [cap]")
        print("  dry-run:  python3 -m modules.elective_runner Sep26 2026-09-03")
        print("  live:     python3 -m modules.elective_runner Sep26 2026-09-03 live 25")
        raise SystemExit(2)

    _intake = sys.argv[1]
    _today = datetime.strptime(sys.argv[2], "%Y-%m-%d").date()
    _dry = not (len(sys.argv) > 3 and sys.argv[3].lower() in ("live", "send", "go"))
    _cap = int(sys.argv[4]) if len(sys.argv) > 4 else None
    run(_intake, today=_today, dry_run=_dry, daily_cap=_cap)
