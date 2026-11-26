"""
Verify the excluded_emails Supabase sync matches the Google Sheets "excluded
sheet" exactly — a straight set diff of the graduated-list emails.

Run after scripts/sync_excluded.py, with SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY set.

Usage:
    python3 scripts/verify_excluded_migration.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.exclusions import (  # noqa: E402
    _get_excluded_from_sheets,
    _get_excluded_from_supabase,
)
from modules.supabase_client import is_configured  # noqa: E402


def main() -> int:
    if not is_configured():
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing to verify.")
        return 1

    sheets = _get_excluded_from_sheets()
    supa = _get_excluded_from_supabase()
    print(f"Sheets excluded:   {len(sheets)}")
    print(f"Supabase excluded: {len(supa)}")

    only_sheets = sorted(sheets - supa)
    only_supa = sorted(supa - sheets)
    if only_sheets:
        print(f"\n{len(only_sheets)} in Sheets but NOT Supabase (first 10): {only_sheets[:10]}")
    if only_supa:
        print(f"\n{len(only_supa)} in Supabase but NOT Sheets (first 10): {only_supa[:10]}")

    if not only_sheets and not only_supa:
        print("\nALL CHECKS PASSED. Safe to set ROSTER_SOURCE=supabase.")
        return 0
    print("\nDO NOT set ROSTER_SOURCE=supabase yet — re-run scripts/sync_excluded.py.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
