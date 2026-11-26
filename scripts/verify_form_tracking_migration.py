"""
Verify the Form Tracking Supabase backfill matches Google Sheets exactly,
BEFORE the daily job starts reading/writing Supabase live (modules/form_tracking.py
auto-switches the moment SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY are set).

Checks:
  1. Row counts match (keyed by lower-cased email; reports any email present in
     one source but not the other).
  2. For every shared email, the shaped canonical fields match field-by-field
     (both sources run through shape_tracking_row, so header/column naming is
     normalised away).

Usage (after backfilling and setting SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY):
    python3 scripts/verify_form_tracking_migration.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.elective_schedule import shape_tracking_row  # noqa: E402
from modules.form_tracking import (  # noqa: E402
    _get_tracking_rows_from_sheets,
    _get_tracking_rows_from_supabase,
)
from modules.supabase_client import is_configured  # noqa: E402

# Shaped fields to compare (email is the key, _raw is source-specific).
_FIELDS = (
    "form_sent_date", "last_reminder_date", "status", "resolved_batch",
    "enrolled_date", "chosen_bucket", "reminder_count", "reminder_dates",
    "shift_not_done_reason", "responded", "shifted",
)


def _by_email(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for raw in rows:
        shaped = shape_tracking_row(raw)
        email = str(shaped.get("email") or "").strip().lower()
        if email:
            out[email] = shaped
    return out


def main() -> int:
    if not is_configured():
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing to verify against yet.")
        return 1

    sheets = _by_email(_get_tracking_rows_from_sheets())
    supa = _by_email(_get_tracking_rows_from_supabase())

    print(f"Sheets rows:   {len(sheets)}")
    print(f"Supabase rows: {len(supa)}")

    only_sheets = sorted(set(sheets) - set(supa))
    only_supa = sorted(set(supa) - set(sheets))
    if only_sheets:
        print(f"\n{len(only_sheets)} email(s) in Sheets but NOT Supabase (first 10): {only_sheets[:10]}")
    if only_supa:
        print(f"\n{len(only_supa)} email(s) in Supabase but NOT Sheets (first 10): {only_supa[:10]}")

    print("\n--- field-by-field comparison (shared emails) ---")
    mismatches = 0
    for email in sorted(set(sheets) & set(supa)):
        s, u = sheets[email], supa[email]
        diffs = {
            f: (str(s.get(f, "")).strip(), str(u.get(f, "")).strip())
            for f in _FIELDS
            if str(s.get(f, "")).strip() != str(u.get(f, "")).strip()
        }
        if diffs:
            mismatches += 1
            if mismatches <= 20:
                print(f"  MISMATCH {email}: {diffs}")

    print(f"\n{mismatches} learner(s) with differing fields.")
    ok = not only_sheets and not only_supa and mismatches == 0
    if ok:
        print("\nALL CHECKS PASSED. Safe to rely on the Supabase Form Tracking path.")
        return 0
    print("\nDO NOT rely on the Supabase path yet — fix the mismatch(es) above first.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
