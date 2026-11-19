"""
Verify the Batch Master Supabase backfill matches Google Sheets exactly,
BEFORE the app starts reading from Supabase live (see modules/batch_master.py
and modules/schedule.py — they auto-switch to Supabase the moment
SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY are set, so run this verification
with those env vars temporarily set to a test/throwaway shell session, or
just run it after setting them for real since the migration plan treats
this as the final gate before relying on the new read path).

Checks:
  1. modules.batch_master_validate.format_report() produces identical issue
     counts/content from both sources.
  2. modules.batch_master.resolve_batch() returns the same RESOLVED /
     AMBIGUOUS / NO_MAPPING result for a representative sample of
     (program, track, intake, bucket[, flavor]) lookups, built from the
     Sheets-sourced rows themselves so it covers every real active batch.

Usage (after backfilling and setting SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY):
    python3 scripts/verify_batch_master_migration.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.batch_master import (  # noqa: E402
    _get_batch_master_rows_from_sheets,
    _get_batch_master_rows_from_supabase,
    _flavor_of,
    _resolve_from_rows,
)
from modules.batch_master_validate import format_report, validate_rows  # noqa: E402
from modules.supabase_client import is_configured  # noqa: E402


def main() -> int:
    if not is_configured():
        print(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing "
            "to verify against yet."
        )
        return 1

    sheets_rows = _get_batch_master_rows_from_sheets()
    supabase_rows = _get_batch_master_rows_from_supabase()

    print(f"Sheets rows:   {len(sheets_rows)}")
    print(f"Supabase rows: {len(supabase_rows)}")
    if len(sheets_rows) != len(supabase_rows):
        print("MISMATCH in row count — backfill may be incomplete or ran twice.")

    print("\n--- validate_rows() comparison ---")
    sheets_issues = validate_rows(sheets_rows)
    supabase_issues = validate_rows(supabase_rows)
    sheets_report = format_report(sheets_rows, sheets_issues)
    supabase_report = format_report(supabase_rows, supabase_issues)
    if sheets_report == supabase_report:
        print("MATCH — identical validation report from both sources.")
    else:
        print("MISMATCH — reports differ:\n")
        print("SHEETS:\n" + sheets_report)
        print("\nSUPABASE:\n" + supabase_report)

    print("\n--- resolve_batch() comparison (every active Sheets row as a lookup) ---")
    mismatches = 0
    checked = 0
    for r in sheets_rows:
        if str(r.get("status", "")).strip().lower() not in ("", "active", "live", "current", "enabled"):
            continue
        flavor = _flavor_of(r.get("track", "")) if r.get("program", "").strip().lower() == "academy" else None
        checked += 1
        sheets_res = _resolve_from_rows(
            sheets_rows, program=r["program"], track=r["track"],
            intake=r["intake"], bucket=r["bucket"], flavor=flavor,
        )
        supabase_res = _resolve_from_rows(
            supabase_rows, program=r["program"], track=r["track"],
            intake=r["intake"], bucket=r["bucket"], flavor=flavor,
        )
        if (sheets_res.status, sheets_res.batch_name) != (supabase_res.status, supabase_res.batch_name):
            mismatches += 1
            print(
                f"  MISMATCH for program={r['program']!r} track={r['track']!r} "
                f"intake={r['intake']!r} bucket={r['bucket']!r}: "
                f"sheets={sheets_res.status}/{sheets_res.batch_name!r} "
                f"supabase={supabase_res.status}/{supabase_res.batch_name!r}"
            )

    print(f"\nChecked {checked} active batch(es) as lookups. {mismatches} mismatch(es).")
    if mismatches == 0 and sheets_report == supabase_report and len(sheets_rows) == len(supabase_rows):
        print("\nALL CHECKS PASSED. Safe to rely on the Supabase read path.")
        return 0
    print("\nDO NOT rely on the Supabase read path yet — fix the mismatch(es) above first.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
