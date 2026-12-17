"""
Run the Power BI based eligibility check and log every decision (phase 4).

Default is a DRY RUN: it writes a local preview CSV and touches no sheet.

    python3 scripts/eligibility_log_run.py
    python3 scripts/eligibility_log_run.py --export "~/Downloads/data (57).xlsx"
    python3 scripts/eligibility_log_run.py --write          # append to the log (asks first)
    python3 scripts/eligibility_log_run.py --write --yes    # no prompt
    python3 scripts/eligibility_log_run.py --skip-curriculum-check

--write APPENDS rows to the "Eligibility Log" tab (or Supabase once configured).
It never edits or deletes old rows, never sends an email and never changes Form
Tracking. Preview file: data/eligibility_log_preview.csv (git-ignored, has emails).
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.eligibility_log import (  # noqa: E402
    DuplicateRun,
    append_rows,
    build_log_rows,
    needs_review,
    record_run,
    summarise,
    write_csv,
)
from modules.elective_data import get_all_learners  # noqa: E402
from modules.elective_eligibility_v2 import load_module_records  # noqa: E402
from modules.module_mapping import load_registry  # noqa: E402
from modules.module_mapping_validate import check_export  # noqa: E402
from modules.powerbi_completion import export_date, find_latest_export  # noqa: E402

PREVIEW = os.path.join("data", "eligibility_log_preview.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", help="Power BI export (default: newest matching file)")
    parser.add_argument("--write", action="store_true", help="append to the Eligibility Log")
    parser.add_argument("--yes", action="store_true", help="do not ask before --write")
    parser.add_argument("--skip-curriculum-check", action="store_true",
                        help="do not send an unreadable curriculum (2.0 or 3.0) to NEEDS_REVIEW")
    args = parser.parse_args()

    path = os.path.expanduser(args.export) if args.export else find_latest_export()
    if not path:
        print("No Power BI export found. Pass --export.")
        return 1

    registry = load_registry()
    problems = check_export(path, registry)
    for issue in problems:
        print(f"{issue.severity}: {issue.message}")
    if any(i.severity == "ERROR" for i in problems):
        return 1

    now = datetime.now()
    rows = build_log_rows(
        get_all_learners(),
        load_module_records(path),
        registry,
        processed_at=now,
        require_curriculum=not args.skip_curriculum_check,
    )
    write_csv(rows, PREVIEW)

    print(f"Export: {path} (downloaded {export_date(path):%Y-%m-%d %H:%M})")
    print(f"{len(rows)} learners, run {rows[0]['run_id'] if rows else '-'}")
    for status, count in sorted(summarise(rows).items(), key=lambda kv: -kv[1]):
        print(f"  {status:22} {count}")
    print(f"  of which in the review queue: {len(needs_review(rows))}")
    print(f"Preview: {PREVIEW}")

    if not args.write:
        print("Dry run. Nothing was written to any sheet. Add --write to append.")
        return 0
    if not args.yes and input("Append these rows to the Eligibility Log? [y/N] ").strip().lower() != "y":
        print("Cancelled.")
        return 0
    try:
        result = append_rows(rows)
    except DuplicateRun as exc:
        print(f"Refused: {exc}")
        return 1
    print(f"Appended {result['written']} rows to {result['backend']}.")

    # Record run-level metadata (engine + export age) for the web UI. Supabase
    # only; a no-op/failure here never affects the per-learner log just written.
    meta = record_run(
        run_id=rows[0]["run_id"],
        processed_at=rows[0]["processed_at"],
        engine=os.getenv("ELIGIBILITY_ENGINE", "v2").strip().lower(),
        counts=summarise(rows),
        export_file=os.path.basename(path),
        export_at=export_date(path).strftime("%Y-%m-%d %H:%M:%S"),
    )
    if meta["backend"] == "supabase":
        print(f"Recorded run metadata for {meta['run_id']}.")
    elif meta["backend"] == "error":
        print("Note: could not record run metadata (per-learner log is unaffected).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
