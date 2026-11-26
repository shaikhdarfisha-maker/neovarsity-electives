"""
One-time backfill: Google Sheets "Form Tracking" tab -> Supabase form_tracking.

Run ONCE after:
  1. Creating a Supabase project.
  2. Running supabase/schema.sql in its SQL editor.
  3. Adding SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY to .env.

Safe to re-run: it UPSERTs on the email primary key, so re-running after the
sheet changed just refreshes rows (no duplicates). Then run
scripts/verify_form_tracking_migration.py to confirm parity before relying on
the Supabase read/write path.

Usage:
    python3 scripts/backfill_form_tracking.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.elective_schedule import shape_tracking_row  # noqa: E402
from modules.form_tracking import _get_tracking_rows_from_sheets  # noqa: E402
from modules.supabase_client import get_client, is_configured  # noqa: E402

# Columns on the form_tracking table (email is the PK). Mirrors supabase/schema.sql.
_COLUMNS = (
    "form_sent_date", "last_reminder_date", "status", "resolved_batch",
    "enrolled_date", "chosen_bucket", "reminder_count", "reminder_dates",
    "shift_not_done_reason", "responded", "shifted",
)


def main() -> int:
    if not is_configured():
        print(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set in .env — "
            "nothing to do. See supabase/schema.sql for setup steps."
        )
        return 1

    client = get_client()
    sheet_rows = _get_tracking_rows_from_sheets()
    print(f"Read {len(sheet_rows)} Form Tracking row(s) from Sheets. Upserting...")

    payloads = []
    skipped = 0
    for raw in sheet_rows:
        shaped = shape_tracking_row(raw)
        email = str(shaped.get("email") or "").strip().lower()
        if not email:
            skipped += 1
            continue
        row = {"email": email}
        for col in _COLUMNS:
            # store verbatim shaped values (blank -> "") so verify matches exactly
            row[col] = shaped.get(col, "")
        payloads.append(row)

    if payloads:
        # upsert in chunks to stay well under any request-size limit
        CHUNK = 500
        for i in range(0, len(payloads), CHUNK):
            client.table("form_tracking").upsert(
                payloads[i:i + CHUNK], on_conflict="email"
            ).execute()

    print(f"Done. Upserted {len(payloads)} learner(s)" + (f", skipped {skipped} blank-email row(s)." if skipped else "."))
    print("Next: run scripts/verify_form_tracking_migration.py to confirm it matches Sheets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
