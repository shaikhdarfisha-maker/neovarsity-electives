"""
Verify the learner_roster Supabase sync matches Google Sheets — by the invariant
that actually matters: identical ELIGIBILITY DECISIONS. The roster's whole job is
to feed modules.elective_engine, so for every learner we run check_eligibility()
+ classify_academy_flavor() over both sources and assert the results match.

Run after scripts/sync_roster.py, with SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY set.

Usage:
    python3 scripts/verify_roster_migration.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from modules.elective_data import (  # noqa: E402
    _get_learners_from_sheets,
    _get_learners_from_supabase,
)
from modules.elective_engine import check_eligibility, classify_academy_flavor  # noqa: E402
from modules.supabase_client import is_configured  # noqa: E402


def _email_of(row: dict) -> str:
    for k, v in row.items():
        if str(k).strip().lower() in ("email", "learner email", "e-mail"):
            return str(v or "").strip().lower()
    return ""


def _decisions(rows: list[dict], program: str) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for row in rows:
        row = {**row, "_program": program}
        email = _email_of(row)
        if not email:
            continue
        elig = check_eligibility(row)
        flavor = classify_academy_flavor(row) if program == "academy" else None
        out[email] = (
            elig.eligible, elig.status, elig.reason, elig.program, elig.track,
            elig.default_bucket, flavor,
        )
    return out


def main() -> int:
    if not is_configured():
        print("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are not set — nothing to verify.")
        return 1

    mismatches = 0
    missing = 0
    for program in ("academy", "dsml"):
        sheets = _decisions(_get_learners_from_sheets(program), program)
        supa = _decisions(_get_learners_from_supabase(program), program)
        print(f"{program}: Sheets {len(sheets)} learner(s), Supabase {len(supa)}")

        for email in sorted(set(sheets) - set(supa)):
            missing += 1
            if missing <= 10:
                print(f"  MISSING in Supabase: {email}")
        for email in sorted(set(supa) - set(sheets)):
            missing += 1
            if missing <= 10:
                print(f"  EXTRA in Supabase: {email}")

        for email in sorted(set(sheets) & set(supa)):
            if sheets[email] != supa[email]:
                mismatches += 1
                if mismatches <= 20:
                    print(f"  DECISION DIFFERS {email}:\n    sheets={sheets[email]}\n    supa  ={supa[email]}")

    print(f"\n{missing} membership diff(s), {mismatches} eligibility-decision mismatch(es).")
    if missing == 0 and mismatches == 0:
        print("ALL CHECKS PASSED. Safe to set ROSTER_SOURCE=supabase.")
        return 0
    print("DO NOT set ROSTER_SOURCE=supabase yet — fix the diffs above (re-run sync_roster.py).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
