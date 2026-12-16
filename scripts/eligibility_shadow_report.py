"""
Compare today's eligibility engine with the Power BI based one (phase 2).
READ-ONLY: reads the roster and one Power BI export, writes one local CSV.
Nothing is sent, shifted or written back to any sheet.

    python3 scripts/eligibility_shadow_report.py                  # latest export in ~/Downloads
    python3 scripts/eligibility_shadow_report.py --export "~/Downloads/data (57).xlsx"

Output: data/eligibility_shadow_report.csv (git-ignored, contains learner emails).
Look at the rows where differs is True before trusting the new check.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.elective_data import get_all_learners  # noqa: E402
from modules.elective_eligibility_v2 import compare_engines, load_module_records  # noqa: E402
from modules.module_mapping_validate import check_export  # noqa: E402
from modules.module_mapping import load_registry  # noqa: E402
from modules.powerbi_completion import find_latest_export  # noqa: E402

OUT = os.path.join("data", "eligibility_shadow_report.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", help="Power BI export (default: newest matching file)")
    args = parser.parse_args()

    path = os.path.expanduser(args.export) if args.export else find_latest_export()
    if not path:
        print("No Power BI export found. Pass --export.")
        return 1

    registry = load_registry()
    for issue in check_export(path, registry):
        print(f"{issue.severity}: {issue.message}")

    records = load_module_records(path)
    rows = compare_engines(get_all_learners(), records, registry)

    os.makedirs("data", exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()) if rows else ["email"])
        writer.writeheader()
        writer.writerows(rows)

    pairs = Counter((r["old_status"], r["new_status"]) for r in rows)
    print(f"{len(rows)} learners, {sum(r['differs'] for r in rows)} differ. Export: {path}")
    for (old, new), count in sorted(pairs.items(), key=lambda kv: -kv[1]):
        print(f"  {old:20} -> {new:20} {count}")
    curricula = Counter(r["new_curriculum"] for r in rows)
    print("Curriculum reading: " + ", ".join(f"{k or 'n/a'} {v}" for k, v in curricula.most_common()))
    triggers = Counter((r["program"], r["new_form_trigger"]) for r in rows)
    print("New form decision by program (SEND_FORM = would be invited, "
          "ALREADY_COMPLETED = default bucket done):")
    for (program, trigger), count in sorted(triggers.items()):
        print(f"  {program or 'n/a':10} {trigger:18} {count}")
    print(f"Written: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
