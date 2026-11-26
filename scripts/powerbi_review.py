#!/usr/bin/env python3
"""
Power BI elective-completion review  —  exact, roster-joined (review-first).

Finds the latest per-module completion export in ~/Downloads (by column
fingerprint, not filename), joins it with the live roster (build_output(), which
knows each learner's real program / track / default bucket / form_status), and
lists the learners who are awaiting an invite AND have already completed EVERY
module of their OWN default bucket.

Two modes:

  Report (default) — read, list candidates, write a review CSV. MARKS NO ONE.
      python3 scripts/powerbi_review.py

  Apply            — after you've reviewed the CSV, exclude those learners by
      marking them 'no_change' (a terminal status) in Form Tracking, so the
      daily job never invites them. Asks for confirmation first.
      python3 scripts/powerbi_review.py --apply            (prompts y/n)
      python3 scripts/powerbi_review.py --apply --yes      (no prompt)

The exact candidate list replaces the earlier program-only guess, which
over-counted because the export has no track column. Here the track (and hence
the correct default bucket) comes from the roster, per learner.
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.elective_output import build_output  # noqa: E402
from modules.powerbi_completion import (  # noqa: E402
    export_date,
    find_latest_export,
    load_completed_modules,
)
from modules.powerbi_exclusions import find_already_completed  # noqa: E402

CSV_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "powerbi_completion_review.csv",
)
EXCLUDE_STATUS = "no_change"  # a terminal status in elective_schedule.TERMINAL_STATUSES


def _load_export():
    path = find_latest_export()
    if not path:
        print("No Power BI per-module completion export found in ~/Downloads.")
        print("Export the report from Power BI, then re-run this.")
        return None, None, None
    fetched = export_date(path)
    age = (datetime.now() - fetched).days
    stale = " (over a week old — consider re-exporting)" if age > 7 else ""
    print(f"Using export: {path}")
    print(f"Power BI data last fetched: {fetched:%Y-%m-%d %H:%M} ({age} day(s) ago){stale}\n")
    return path, fetched, load_completed_modules(path)


def report() -> int:
    path, fetched, completed = _load_export()
    if completed is None:
        return 1

    print("Reading the live roster (build_output)…")
    rows = build_output()
    candidates = find_already_completed(rows, completed)

    if not candidates:
        print("\nNo awaiting-invite learner has completed their full default bucket.")
        print("Nothing to review.")
        return 0

    for c in candidates:
        c["powerbi_fetched"] = f"{fetched:%Y-%m-%d %H:%M}"

    out = pd.DataFrame(candidates)[
        ["powerbi_fetched", "email", "program", "track", "default_bucket", "modules"]
    ]
    print(f"\n{len(out)} learner(s) already completed their default-bucket electives:\n")
    print(
        out.groupby(["program", "track", "default_bucket"])
        .size()
        .reset_index(name="learners")
        .to_string(index=False)
    )
    out.to_csv(CSV_PATH, index=False)
    print(f"\nFull list written to: {CSV_PATH}")
    print("REVIEW this list. No learner has been excluded yet.")
    print("To exclude them from invites:  python3 scripts/powerbi_review.py --apply")
    return 0


def apply(assume_yes: bool) -> int:
    if not os.path.exists(CSV_PATH):
        print(f"No review list found at {CSV_PATH}.")
        print("Run the report first:  python3 scripts/powerbi_review.py")
        return 1

    with open(CSV_PATH, newline="") as fh:
        emails = [r["email"].strip() for r in csv.DictReader(fh) if r.get("email", "").strip()]
    emails = sorted(set(emails))
    if not emails:
        print("Review list is empty — nothing to apply.")
        return 0

    print(f"About to mark {len(emails)} learner(s) as '{EXCLUDE_STATUS}' in Form")
    print("Tracking, so the daily job will NOT invite them:")
    for e in emails[:10]:
        print(f"  {e}")
    if len(emails) > 10:
        print(f"  … and {len(emails) - 10} more (see {CSV_PATH})")

    if not assume_yes:
        if input("\nProceed? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Aborted. No changes made.")
            return 0

    from modules import form_tracking

    added = form_tracking.add_learners(emails)  # ensure each has a row (idempotent)
    res = form_tracking.apply_updates({e: {"status": EXCLUDE_STATUS} for e in emails})
    print(
        f"\nDone. Enrolled {added} new row(s); set status on "
        f"{res['updated']} learner(s), {res['cells']} cell(s)."
    )
    if res.get("missing"):
        print(f"  {len(res['missing'])} email(s) not found in Form Tracking.")
    return 0


def main(argv: list[str]) -> int:
    if "--apply" in argv:
        return apply(assume_yes="--yes" in argv)
    return report()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
