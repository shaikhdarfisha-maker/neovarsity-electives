#!/usr/bin/env python3
"""
Auto-refresh the Power BI elective-completion review when a NEW export lands.

Triggered by a launchd WatchPaths agent on ~/Downloads (fires on any change
there). To avoid re-running the heavy roster read on every unrelated download,
it compares the latest valid export against a small state file and only
regenerates the review CSV when a genuinely new export appears — then posts a
macOS notification so the operator knows a fresh list is ready to review.

It is review-first: it regenerates the review list only. It NEVER excludes
anyone — that stays the explicit `powerbi_review.py --apply` step.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.powerbi_completion import export_date, find_latest_export  # noqa: E402

STATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    ".powerbi_last_seen",
)
# A file still downloading churns its mtime; wait until it has settled so we
# don't read a half-written workbook. The next WatchPaths fire will catch it.
SETTLE_SECONDS = 15


def _notify(title: str, message: str) -> None:
    """Best-effort macOS banner. Never fail the run over a notification."""
    try:
        import subprocess

        subprocess.run(
            ["osascript", "-e",
             f'display notification "{message}" with title "{title}"'],
            check=False,
        )
    except Exception:  # noqa: BLE001
        pass


def _read_state() -> str:
    try:
        with open(STATE_PATH) as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return ""


def _write_state(token: str) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w") as fh:
        fh.write(token)


def main() -> int:
    path = find_latest_export()
    if not path:
        return 0  # no valid export in Downloads yet — nothing to do

    mtime = os.path.getmtime(path)
    if (datetime.now().timestamp() - mtime) < SETTLE_SECONDS:
        return 0  # still downloading; let the next fire handle it

    token = f"{os.path.abspath(path)}\t{mtime}"
    if token == _read_state():
        return 0  # already processed this exact export — quiet exit

    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] New Power BI export: {path}")
    from scripts.powerbi_review import report

    rc = report()
    _write_state(token)

    fetched = export_date(path)
    _notify(
        "Elective review refreshed",
        f"New Power BI data ({fetched:%d %b %H:%M}). Review list updated.",
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
