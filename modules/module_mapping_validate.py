"""
Validator for the old/new module mapping (phase 1). READ-ONLY.

Run before an elective batch run, like batch_master_validate:

    python3 -m modules.module_mapping_validate
    python3 -m modules.module_mapping_validate --export "~/Downloads/data (57).xlsx"

Checks the mapping files:
  ERROR   - duplicate requirement id, or a requirement with no names and no
            "unresolved" note
  ERROR   - a name accepted twice in one requirement, or both accepted and
            rejected
  ERROR   - one name accepted by two requirements of the same program, or an
            alias spelling that would bridge two requirements
  ERROR   - a cited csv_row that does not contain the name
  WARNING - an accepted name that is not in the CSV, an unconfirmed name or
            alias, a requirement still marked unresolved

Checks a Power BI export (only with --export):
  ERROR   - the file lacks the email, module_name or module_status columns
  WARNING - no Backend Capstone rows for Academy learners (the report filter
            that hides Backend Capstone Project is probably still on)
  WARNING - a module_status other than completed or locked

Exit code is 1 when there is any ERROR, so a wrapper script can stop the run.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from modules.module_mapping import (
    MappingRow,
    Registry,
    csv_name_keys,
    load_mapping,
    load_registry,
    normalise_name,
)

EXPORT_COLUMNS = {"email", "module_name", "module_status"}
KNOWN_STATUSES = {"completed", "locked"}


@dataclass
class Issue:
    severity: str  # "ERROR" | "WARNING"
    label: str     # requirement id, alias group or file
    message: str


def _row_keys(rows: List[MappingRow]) -> dict:
    """csv line number -> set of normalised names on that line."""
    out = {}
    for row in rows:
        keys = {normalise_name(row.new_name), normalise_name(row.old_name)}
        out[row.csv_row] = {k for k in keys if k}
    return out


def validate(registry: Registry, rows: List[MappingRow]) -> List[Issue]:
    issues: List[Issue] = []
    in_csv = csv_name_keys(rows)
    by_row = _row_keys(rows)

    # --- requirement ids ------------------------------------------------- #
    for req_id, count in Counter(r.id for r in registry.requirements).items():
        if count > 1:
            issues.append(Issue("ERROR", req_id, "requirement id is defined more than once"))

    # --- each requirement ------------------------------------------------ #
    for req in registry.requirements:
        if not req.accepted and not req.unresolved:
            issues.append(Issue("ERROR", req.id, "no accepted names and no unresolved note"))
        if req.unresolved:
            issues.append(Issue("WARNING", req.id, f"unresolved: {req.unresolved}"))

        seen = Counter(a.key for a in req.accepted)
        for key, count in seen.items():
            if count > 1:
                issues.append(Issue("ERROR", req.id, f"name accepted twice: {key!r}"))

        for item in req.accepted:
            if item.key in req.rejected:
                issues.append(Issue("ERROR", req.id, f"{item.name!r} is both accepted and rejected"))
            if item.key not in in_csv:
                issues.append(Issue("WARNING", req.id, f"{item.name!r} is not in the mapping CSV"))
            if item.csv_row is not None:
                if item.key not in by_row.get(item.csv_row, set()):
                    issues.append(
                        Issue("ERROR", req.id, f"{item.name!r} is not on CSV line {item.csv_row}")
                    )
            if not item.confirmed:
                issues.append(Issue("WARNING", req.id, f"{item.name!r} is not confirmed yet"))

    # --- same name in two requirements of one program -------------------- #
    for i, a in enumerate(registry.requirements):
        for b in registry.requirements[i + 1:]:
            if a.program != b.program:
                continue
            direct_a = {x.key for x in a.accepted}
            direct_b = {x.key for x in b.accepted}
            shared = direct_a & direct_b
            for key in sorted(shared):
                issues.append(
                    Issue("ERROR", f"{a.id} / {b.id}", f"both accept {key!r}, so it would count twice")
                )
            # an alias spelling must not reach into the other requirement
            for key in sorted(registry.accepted_keys(a.id) & direct_b):
                if key not in shared:
                    issues.append(
                        Issue("ERROR", f"{a.id} / {b.id}", f"an alias links {a.id} to {b.id} through {key!r}")
                    )
            for key in sorted(registry.accepted_keys(b.id) & direct_a):
                if key not in shared:
                    issues.append(
                        Issue("ERROR", f"{a.id} / {b.id}", f"an alias links {b.id} to {a.id} through {key!r}")
                    )

    # --- alias groups ---------------------------------------------------- #
    for group in registry.aliases:
        label = " = ".join(group.names)
        if len(group.names) < 2:
            issues.append(Issue("ERROR", label, "an alias group needs at least two names"))
        for line in group.csv_rows:
            if not (group.keys & by_row.get(line, set())):
                issues.append(Issue("ERROR", label, f"CSV line {line} has none of these names"))
        if not group.confirmed:
            issues.append(Issue("WARNING", label, "alias is not confirmed yet"))

    return issues


def check_export(path: str, registry: Registry) -> List[Issue]:
    """Sanity checks on a Power BI per-module export. Reads the file only."""
    import pandas as pd

    path = os.path.expanduser(path)
    label = os.path.basename(path)
    issues: List[Issue] = []

    df = pd.read_excel(path, sheet_name=0)
    columns = {str(c).strip() for c in df.columns}
    missing = EXPORT_COLUMNS - columns
    if missing:
        issues.append(Issue("ERROR", label, f"missing columns: {sorted(missing)}"))
        return issues

    # footer rows (Total, blank, Applied filters) have no real email
    emails = df["email"].astype(str)
    real = df[emails.str.contains("@", na=False) & df["module_name"].notna()]

    statuses = {
        str(s).strip().lower() for s in real["module_status"].dropna().unique()
    }
    for status in sorted(statuses - KNOWN_STATUSES):
        issues.append(Issue("WARNING", label, f"unexpected module_status {status!r}"))

    if "program" in real.columns:
        academy = real[real["program"].astype(str).str.strip().str.lower() == "academy"]
        if not academy.empty:
            capstone_keys = registry.accepted_keys("ACAD_BACKEND_CAPSTONE")
            names = {normalise_name(n) for n in academy["module_name"]}
            if not (names & capstone_keys):
                issues.append(
                    Issue(
                        "WARNING",
                        label,
                        "no Backend Capstone rows for Academy learners. "
                        "The Power BI filter that hides Backend Capstone Project may still be on.",
                    )
                )
    return issues


def _print(issues: List[Issue]) -> None:
    if not issues:
        print("OK: no issues.")
        return
    for issue in sorted(issues, key=lambda i: (i.severity != "ERROR", i.label)):
        print(f"{issue.severity:7} {issue.label}: {issue.message}")
    errors = sum(1 for i in issues if i.severity == "ERROR")
    warnings = len(issues) - errors
    print(f"\n{errors} error(s), {warnings} warning(s).")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the module mapping files.")
    parser.add_argument("--mapping", help="path to module_mapping.csv")
    parser.add_argument("--requirements", help="path to eligibility_requirements.json")
    parser.add_argument("--export", help="a Power BI export to sanity check as well")
    args = parser.parse_args(argv)

    rows = load_mapping(Path(args.mapping) if args.mapping else None)
    registry = load_registry(Path(args.requirements) if args.requirements else None)

    issues = validate(registry, rows)
    if args.export:
        issues += check_export(args.export, registry)

    _print(issues)
    return 1 if any(i.severity == "ERROR" for i in issues) else 0


if __name__ == "__main__":
    sys.exit(main())
