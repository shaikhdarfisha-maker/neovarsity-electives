"""
Recurring sync: Google Sheets "excluded sheet" (graduated learners, IMPORTRANGE)
-> Supabase excluded_emails. Mirrors ONLY the sheet-sourced graduated list; the
app still unions ALWAYS_EXCLUDE_EMAILS (env) and the local policy file on top in
code. UPSERTs current emails and DELETEs rows no longer present. Wired into
launchd alongside sync_roster.py.

Takes effect on the daily job once ROSTER_SOURCE=supabase (and keys set).

Usage:
    python3 scripts/sync_excluded.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")

from modules.exclusions import _get_excluded_from_sheets  # noqa: E402
from modules.supabase_client import get_client, is_configured  # noqa: E402

_CHUNK = 500


def main() -> int:
    if not is_configured():
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing to sync.")
        return 1
    try:
        client = get_client()
        current = {e for e in _get_excluded_from_sheets() if e}
        now = datetime.now(timezone.utc).isoformat()

        payloads = [
            {"email": e, "source": "graduated_import", "synced_at": now} for e in current
        ]
        for i in range(0, len(payloads), _CHUNK):
            client.table("excluded_emails").upsert(
                payloads[i:i + _CHUNK], on_conflict="email"
            ).execute()

        existing = client.table("excluded_emails").select("email").execute().data or []
        stale = [
            str(r.get("email") or "").strip().lower()
            for r in existing
            if str(r.get("email") or "").strip().lower() not in current
        ]
        for i in range(0, len(stale), _CHUNK):
            client.table("excluded_emails").delete().in_(
                "email", stale[i:i + _CHUNK]
            ).execute()

        print(f"excluded sync OK — upserted {len(payloads)}, deleted {len(stale)} stale.")
        return 0
    except Exception as exc:  # noqa: BLE001 — loud failure by design
        print(f"EXCLUDED SYNC FAILED: {exc!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
