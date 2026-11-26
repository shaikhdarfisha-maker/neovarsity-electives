"""
Recurring sync: Google Sheets learner roster ("Academy"/"DSML") -> Supabase
learner_roster. The roster is maintained live by staff, so a one-time backfill
would go stale — this UPSERTs the current sheet contents and DELETEs rows no
longer present, and is wired into launchd to run on a cadence (see
launchd/com.neovarsity.electives.sync.plist).

Only takes effect on the daily job once ROSTER_SOURCE=supabase (and
SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY are set). Until then the job keeps
reading Sheets, so running this sync early is harmless.

Logs loudly on failure — a silently-stale cache is the main risk of Option (b).

Usage:
    python3 scripts/sync_roster.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")

from modules.elective_data import _get_learners_from_sheets  # noqa: E402
from modules.supabase_client import get_client, is_configured  # noqa: E402

_CHUNK = 500


def _email_of(row: dict) -> str:
    """Case-insensitive email extraction from a roster row."""
    for k, v in row.items():
        if str(k).strip().lower() in ("email", "learner email", "e-mail"):
            return str(v or "").strip().lower()
    return ""


def _sync_program(client, program: str) -> tuple[int, int]:
    rows = _get_learners_from_sheets(program)
    now = datetime.now(timezone.utc).isoformat()

    payloads = []
    current: set[str] = set()
    for row in rows:
        email = _email_of(row)
        if not email or email in current:
            continue
        current.add(email)
        payloads.append({"program": program, "email": email, "data": row, "synced_at": now})

    for i in range(0, len(payloads), _CHUNK):
        client.table("learner_roster").upsert(
            payloads[i:i + _CHUNK], on_conflict="program,email"
        ).execute()

    # Delete rows for this program whose email is no longer in the sheet.
    existing = (
        client.table("learner_roster").select("email").eq("program", program).execute().data or []
    )
    stale = [str(r.get("email") or "").strip().lower() for r in existing]
    stale = [e for e in stale if e and e not in current]
    for i in range(0, len(stale), _CHUNK):
        client.table("learner_roster").delete().eq("program", program).in_(
            "email", stale[i:i + _CHUNK]
        ).execute()

    return len(payloads), len(stale)


def main() -> int:
    if not is_configured():
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing to sync.")
        return 1
    try:
        client = get_client()
        total_up = total_del = 0
        for program in ("academy", "dsml"):
            up, dl = _sync_program(client, program)
            total_up += up
            total_del += dl
            print(f"  {program}: upserted {up}, deleted {dl} stale")
        print(f"roster sync OK — upserted {total_up}, deleted {total_del}.")
        return 0
    except Exception as exc:  # noqa: BLE001 — loud failure by design
        print(f"ROSTER SYNC FAILED: {exc!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
