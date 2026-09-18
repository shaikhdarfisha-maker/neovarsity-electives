"""
Gmail reminder sender for the Neovarsity elective flow.

DRY-RUN by default: composes each reminder and logs exactly what WOULD be sent,
but sends nothing. Live sending (dry_run=False) goes through the Gmail API using
an OAuth token — suitable for an unattended daily job — and is NOT wired to fire
until the one-time `gmail.send` re-authorization is done.

Safety rails (all active in dry-run too, so the preview matches live behaviour):
  - daily_cap      : never attempt more than N sends in one run (Workspace ~2000/day)
  - dedup          : the same email is never sent twice in one batch
  - throttle       : optional pause between live sends (skipped in dry-run)
  - explicit today : callers pass day/context; no hidden clock

This module composes and sends only. Deciding WHO gets a reminder is the job of
elective_schedule / elective_runner; that keeps the "never remind a responder /
never shift a non-responder" rules in one place.
"""

from __future__ import annotations

import base64
import os
import time
from dataclasses import dataclass, field
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

# Global HOLD switch: when active, NO comms go out on any path (scheduled job,
# manual CLI run, or dashboard "Send" buttons). Toggle via the sentinel file
# data/HOLD_COMMS (create = hold, delete = resume) or ELECTIVE_SEND_PAUSED=1.
HOLD_FILE = Path(os.getenv("COMMS_HOLD_FILE", "data/HOLD_COMMS"))


def comms_held() -> bool:
    """True if all outbound comms are on hold."""
    if str(os.getenv("ELECTIVE_SEND_PAUSED", "")).strip().lower() in {"1", "true", "yes", "on"}:
        return True
    try:
        return HOLD_FILE.exists()
    except Exception:  # noqa: BLE001
        return False


GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
# Separate token for the sending identity (independent of the Forms token).
OAUTH_TOKEN = os.getenv("GMAIL_OAUTH_TOKEN", "data/gmail_token.json")
# Optional explicit From header; if unset, Gmail uses the authenticated account.
DEFAULT_SENDER = os.getenv("GMAIL_SENDER") or None

# Workspace accounts allow ~2000/day; stay under it by default.
DEFAULT_DAILY_CAP = int(os.getenv("GMAIL_DAILY_CAP", "1500"))
DEFAULT_THROTTLE_SECONDS = float(os.getenv("GMAIL_THROTTLE_SECONDS", "0.4"))

DEFAULT_SUBJECT = "Reminder: Choose your Neovarsity elective bucket"
DEFAULT_INITIAL_SUBJECT = "Choose your Neovarsity elective bucket"


def _schedule_block(schedule_text: Optional[str]) -> str:
    if schedule_text and schedule_text.strip():
        return (
            "Your elective bucket options and module schedule:\n"
            "------------------------------------------------\n"
            f"{schedule_text.strip()}\n"
            "------------------------------------------------\n\n"
        )
    return ""


@dataclass
class Message:
    to: str
    subject: str
    body: str


@dataclass
class SendReport:
    attempted: int = 0
    sent: int = 0
    skipped_duplicate: int = 0
    skipped_over_cap: int = 0
    skipped_no_recipient: int = 0
    failed: int = 0
    dry_run: bool = True
    log: list[tuple[str, str]] = field(default_factory=list)  # (email, status)

    def summary(self) -> str:
        mode = "DRY RUN — nothing sent" if self.dry_run else "LIVE"
        return (
            f"[{mode}] attempted={self.attempted} sent={self.sent} "
            f"dupe={self.skipped_duplicate} over_cap={self.skipped_over_cap} "
            f"no_recipient={self.skipped_no_recipient} failed={self.failed}"
        )


# --------------------------------------------------------------------------- #
# Composition (pure — no network)
# --------------------------------------------------------------------------- #

def build_reminder_message(
    to_email: str,
    *,
    form_url: str,
    days_left: Optional[int] = None,
    learner_name: Optional[str] = None,
    subject: str = DEFAULT_SUBJECT,
    schedule_text: Optional[str] = None,
) -> Message:
    """Compose one plain-text reminder. Pure — safe to unit test.

    `schedule_text`, if given, is the learner's own program+persona bucket
    schedule (from modules.schedule.schedule_for_learner).
    """
    greeting = f"Hi {learner_name}," if learner_name else "Hi,"

    if days_left is not None and days_left > 0:
        deadline_line = (
            f"You have {days_left} day(s) left to make your selection. "
            "Note: once you submit, your bucket choice is FINAL and cannot be changed. "
            "If you don't respond in time, your current default elective stays as is."
        )
    else:
        deadline_line = (
            "Please make your selection soon. Once you submit, your bucket choice is "
            "FINAL and cannot be changed. If you don't respond in time, your current "
            "default elective stays as is."
        )

    body = (
        f"{greeting}\n\n"
        "This is a reminder to choose your elective bucket for the upcoming "
        "Neovarsity term.\n\n"
        f"{_schedule_block(schedule_text)}"
        f"Please fill out the form here:\n{form_url}\n\n"
        f"{deadline_line}\n\n"
        "Thanks,\n"
        "The Neovarsity Team"
    )
    return Message(to=to_email, subject=subject, body=body)


def build_initial_message(
    to_email: str,
    *,
    form_url: str,
    days_total: int = 15,
    learner_name: Optional[str] = None,
    subject: str = DEFAULT_INITIAL_SUBJECT,
    schedule_text: Optional[str] = None,
) -> Message:
    """Compose the FIRST-TIME invitation to choose an elective bucket."""
    greeting = f"Hi {learner_name}," if learner_name else "Hi,"
    body = (
        f"{greeting}\n\n"
        "You are now eligible to choose your elective bucket for the upcoming "
        "Neovarsity term. Please review the options and their module schedule "
        "below, then make your selection using the form.\n\n"
        f"{_schedule_block(schedule_text)}"
        f"Make your selection here:\n{form_url}\n\n"
        f"You have {days_total} days to choose. Once you submit, your bucket "
        "choice is FINAL and cannot be changed. If you don't respond in time, "
        "your current default elective stays as is.\n\n"
        "Thanks,\n"
        "The Neovarsity Team"
    )
    return Message(to=to_email, subject=subject, body=body)


# --------------------------------------------------------------------------- #
# Sender
# --------------------------------------------------------------------------- #

class Mailer:
    """Sends (or, in dry-run, pretends to send) reminder messages."""

    def __init__(
        self,
        *,
        dry_run: bool = True,
        daily_cap: int = DEFAULT_DAILY_CAP,
        throttle_seconds: float = DEFAULT_THROTTLE_SECONDS,
        sender: Optional[str] = None,
    ) -> None:
        # A hold forces no-send on every path, regardless of dry_run.
        self.held = comms_held()
        self.dry_run = dry_run or self.held
        self.daily_cap = daily_cap
        self.throttle_seconds = throttle_seconds
        # Explicit From; falls back to GMAIL_SENDER, else the authenticated account.
        self.sender = sender if sender is not None else (os.getenv("GMAIL_SENDER") or DEFAULT_SENDER)
        self._service = None  # lazily built only for live sends

    # -- live Gmail service (only touched when dry_run=False) ------------- #
    def _get_service(self):
        if self._service is not None:
            return self._service
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        token_path = Path(OAUTH_TOKEN)
        if not token_path.exists():
            raise FileNotFoundError(
                f"OAuth token not found: {token_path}. Run the gmail.send "
                "re-authorization first."
            )
        creds = Credentials.from_authorized_user_file(token_path, [GMAIL_SEND_SCOPE])
        if not creds.has_scopes([GMAIL_SEND_SCOPE]):
            raise PermissionError(
                "OAuth token is missing the gmail.send scope. Re-authorize to add it "
                "before sending live."
            )
        self._service = build("gmail", "v1", credentials=creds)
        return self._service

    def _raw(self, message: Message) -> dict:
        mime = MIMEText(message.body, "plain", "utf-8")
        mime["To"] = message.to
        mime["Subject"] = message.subject
        if self.sender:
            mime["From"] = self.sender
        encoded = base64.urlsafe_b64encode(mime.as_bytes()).decode()
        return {"raw": encoded}

    def _send_one_live(self, message: Message) -> None:
        service = self._get_service()
        service.users().messages().send(userId="me", body=self._raw(message)).execute()

    # -- batch ----------------------------------------------------------- #
    def send_batch(self, messages: list[Message]) -> SendReport:
        """Attempt to send each message, applying dedup + daily cap (+ throttle live)."""
        if self.held:
            print("⛔ COMMS ON HOLD — nothing sent. "
                  f"(remove {HOLD_FILE} or unset ELECTIVE_SEND_PAUSED to resume)")
        report = SendReport(dry_run=self.dry_run)
        seen: set[str] = set()

        for message in messages:
            report.attempted += 1
            to = (message.to or "").strip()

            if not to:
                report.skipped_no_recipient += 1
                report.log.append((message.to or "", "SKIP_NO_RECIPIENT"))
                continue

            key = to.lower()
            if key in seen:
                report.skipped_duplicate += 1
                report.log.append((to, "SKIP_DUPLICATE"))
                continue
            seen.add(key)

            if report.sent >= self.daily_cap:
                report.skipped_over_cap += 1
                report.log.append((to, "SKIP_OVER_CAP"))
                continue

            if self.dry_run:
                report.sent += 1
                report.log.append((to, "WOULD_SEND"))
                continue

            try:
                self._send_one_live(message)
                report.sent += 1
                report.log.append((to, "SENT"))
                if self.throttle_seconds > 0:
                    time.sleep(self.throttle_seconds)
            except Exception as exc:  # noqa: BLE001
                report.failed += 1
                report.log.append((to, f"FAILED: {type(exc).__name__}: {exc}"))

        return report


# --------------------------------------------------------------------------- #
# Bridge from runner REMIND items -> messages
# --------------------------------------------------------------------------- #

def messages_for_remind_items(
    remind_items,
    *,
    form_url: str,
    window_days: int = 15,
    subject: str = DEFAULT_SUBJECT,
) -> list[Message]:
    """Build reminder Messages from elective_runner PlanItems whose action is REMIND.

    `remind_items` is any iterable of objects with `.email` and `.day_number`.
    days_left = window_days - day_number.
    """
    out: list[Message] = []
    for item in remind_items:
        day = getattr(item, "day_number", None)
        days_left = (window_days - day) if isinstance(day, int) else None
        out.append(build_reminder_message(
            getattr(item, "email", ""),
            form_url=form_url,
            days_left=days_left,
            subject=subject,
        ))
    return out
