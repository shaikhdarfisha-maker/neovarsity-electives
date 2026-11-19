"""
One-time backfill: Google Sheets Batch Master -> Supabase.

Run this ONCE after:
  1. Creating a Supabase project.
  2. Running supabase/schema.sql in its SQL editor.
  3. Adding SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY to .env.

Safe to re-run: it's INSERT-only against empty tables, but it does not
de-duplicate against existing Supabase rows, so re-running after the tables
already have data would create duplicates. If you need to re-run (e.g. the
Sheet was edited again before cutover), truncate both tables first:

    delete from batch_modules;
    delete from batches;

Usage:
    python3 scripts/backfill_batch_master.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.batch_master import _get_batch_master_rows_from_sheets  # noqa: E402
from modules.schedule import _group_batch_master_rows_raw  # noqa: E402
from modules.supabase_client import get_client, is_configured  # noqa: E402


def main() -> int:
    if not is_configured():
        print(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set in .env — "
            "nothing to do. See supabase/schema.sql for setup steps."
        )
        return 1

    client = get_client()

    existing = client.table("batches").select("id").limit(1).execute().data
    if existing:
        print(
            "batches table already has rows. Re-running would create "
            "duplicates. If you intend to re-backfill, truncate both tables "
            "first (see this script's docstring), then re-run."
        )
        return 1

    # _group_batch_master_rows_raw() groups header rows with their module
    # continuation rows AND keeps the real start_date/end_date cell values
    # (not collapsed through _when() into a display string) — using the
    # display-shaped get_batches_with_modules() here would permanently
    # discard the actual dates on backfill.
    batches = _group_batch_master_rows_raw()
    header_rows = _get_batch_master_rows_from_sheets()
    notes_by_key: dict[tuple, str] = {
        (r["program"], r["track"], r["intake"], r["bucket"], r["batch_name"]): r.get("notes", "")
        for r in header_rows
    }

    print(f"Read {len(batches)} batch(es) from Sheets. Inserting into Supabase...")

    inserted = 0
    for b in batches:
        key = (b["program"], b["track"], b["intake"], b["bucket"], b["batch_name"])
        row = {
            "program": b["program"].strip().lower(),
            "track": b["track"].strip(),
            "intake": b["intake"].strip(),
            "bucket": b["bucket"].strip().upper(),
            "batch_name": b["batch_name"].strip(),
            "status": b["status"].strip() or "active",
            "notes": notes_by_key.get(key, ""),
            "created_by": "backfill_batch_master.py",
        }
        if not row["program"] or row["program"] not in ("academy", "dsml"):
            print(f"  SKIPPED (unrecognized program {row['program']!r}): {row['batch_name']!r}")
            continue
        batch_result = client.table("batches").insert(row).execute().data
        batch_id = batch_result[0]["id"]

        mod_rows = [
            {
                "batch_id": batch_id,
                "module_name": m["module_name"].strip(),
                "start_date": m["start_date"].strip(),
                "end_date": m["end_date"].strip(),
                "sort_order": i,
            }
            for i, m in enumerate(b["modules"])
            if m["module_name"].strip()
        ]
        if mod_rows:
            client.table("batch_modules").insert(mod_rows).execute()

        inserted += 1
        print(f"  inserted: {row['batch_name']!r} ({len(mod_rows)} module(s))")

    print(f"\nDone. Inserted {inserted} batch(es).")
    print("Next: run scripts/verify_batch_master_migration.py to confirm it matches Sheets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
