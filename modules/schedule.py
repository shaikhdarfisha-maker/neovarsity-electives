"""
Build a learner-specific elective schedule (modules + dates) for reminder emails.

A learner only sees the buckets relevant to THEIR program + persona. Buckets the
learner can switch to are shown with modules and dates (from the Batch Master);
a default bucket (already on their dashboard) is noted without a schedule. Tracks
with no default (Academy Advanced, DSML Int/Adv) show all their buckets.
"""

from __future__ import annotations

from typing import Optional

import gspread

from modules.batch_master import (
    BATCH_MASTER_TABS,
    SHEET_ID,
    _flavor_of,
    _get_client,
    _is_active,
    _norm_bucket,
    _norm_program,
    _track_base_set,
)
from modules.elective_bucket import get_bucket_options


def _simplify_date(value: object) -> str:
    """'23 Sep 2026, Wed, 9:00 pm' -> '23 Sep 2026'."""
    s = str(value or "").strip()
    return s.split(",")[0].strip() if s else ""


def _when(start: object, end: object) -> str:
    s, e = _simplify_date(start), _simplify_date(end)
    if s and e:
        return f"{s} to {e}"
    if s:
        return s
    return "To be scheduled"


def _group_batch_master_rows_raw() -> list[dict]:
    """Read both Batch Master Sheet tabs; group each header row with its
    module continuation rows, keeping RAW start_date/end_date (not joined
    into a display string yet). Shared by both the display-shaped reader
    below and scripts/backfill_batch_master.py, which needs the real dates
    — not _when()'s collapsed "<start> to <end>" string — to backfill
    without permanently discarding them.

    Each item: {program, track, intake, bucket, batch_name, status,
    modules: [{"module_name", "start_date", "end_date"}, ...]}.
    """
    ss = _get_client().open_by_key(SHEET_ID)
    out: list[dict] = []
    for tab in BATCH_MASTER_TABS.values():
        try:
            ws = ss.worksheet(tab)
        except gspread.WorksheetNotFound:
            continue
        vals = ws.get_all_values()
        if not vals:
            continue
        hdr = [h.strip().lower() for h in vals[0]]

        def idx(name: str) -> Optional[int]:
            return hdr.index(name) if name in hdr else None

        i = {k: idx(k) for k in (
            "program", "persona/track", "intake", "bucket",
            "module name", "start date", "end date", "batch name", "status",
        )}
        cur = None
        for row in vals[1:]:
            def g(key: str) -> str:
                j = i.get(key)
                return row[j].strip() if (j is not None and j < len(row)) else ""

            if g("batch name"):
                cur = {
                    "program": g("program"), "track": g("persona/track"),
                    "intake": g("intake"), "bucket": g("bucket"),
                    "batch_name": g("batch name"), "status": g("status"),
                    "modules": [],
                }
                out.append(cur)
            if cur is not None:
                mod = g("module name")
                if mod:
                    cur["modules"].append({
                        "module_name": mod,
                        "start_date": g("start date"),
                        "end_date": g("end date"),
                    })
    return out


def _get_batches_with_modules_from_sheets() -> list[dict]:
    """Read both Batch Master Sheet tabs; return each batch with its module list.

    Each item: {program, track, intake, bucket, batch_name, status, flavor,
    modules: [(module_name, when_str), ...]} (grouped/forward-filled). This is
    the original, always-worked implementation — kept explicit so
    scripts/backfill_batch_master.py can call it directly regardless of
    whether Supabase is configured yet.
    """
    out = []
    for b in _group_batch_master_rows_raw():
        out.append({
            "program": b["program"], "track": b["track"],
            "intake": b["intake"], "bucket": b["bucket"],
            "batch_name": b["batch_name"], "status": b["status"],
            "flavor": _flavor_of(b["track"]),
            "modules": [
                (m["module_name"], _when(m["start_date"], m["end_date"]))
                for m in b["modules"]
            ],
        })
    return out


def _get_batches_with_modules_from_supabase() -> list[dict]:
    """Read `batches` + `batch_modules`; return the same shape
    _get_batches_with_modules_from_sheets() does.
    """
    from modules.supabase_client import get_client as _get_supabase_client, select_all

    client = _get_supabase_client()
    batch_rows = select_all("batches", "*")  # paged for consistency (small table today)
    out: list[dict] = []
    for b in batch_rows:
        mod_rows = (
            client.table("batch_modules")
            .select("*")
            .eq("batch_id", b["id"])
            .order("sort_order")
            .execute()
            .data
            or []
        )
        out.append({
            "program": b.get("program", ""), "track": b.get("track", ""),
            "intake": b.get("intake", ""), "bucket": b.get("bucket", ""),
            "batch_name": b.get("batch_name", ""), "status": b.get("status", ""),
            "flavor": _flavor_of(b.get("track", "")),
            "modules": [
                (m.get("module_name", ""), _when(m.get("start_date"), m.get("end_date")))
                for m in mod_rows
            ],
        })
    return out


def get_batches_with_modules() -> list[dict]:
    """Read both Batch Master tabs; return each batch with its module list.

    Each item: {program, track, intake, bucket, batch_name, status, flavor,
    modules: [(module_name, when_str), ...]} (grouped/forward-filled).

    Reads from Supabase once SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY are set
    (see modules/supabase_client.py) AND scripts/backfill_batch_master.py has
    been run; otherwise falls back to the original Google Sheets read.
    """
    from modules.supabase_client import is_configured as _supabase_configured

    if _supabase_configured():
        return _get_batches_with_modules_from_supabase()
    return _get_batches_with_modules_from_sheets()


# Map a learner's raw track to the get_bucket_options track key.
_OPTS_TRACK = {
    ("academy", "beg"): "beginner",
    ("academy", "beginner"): "beginner",
    ("academy", "intermediate"): "intermediate",
    ("academy", "advanced"): "advanced",
    ("dsml", "beg"): "beginner",
    ("dsml", "beginner"): "beginner",
    ("dsml", "int/adv"): "intermediate_advanced",
    ("dsml", "intermediate_advanced"): "intermediate_advanced",
}


def _flavor_label(flavor: Optional[str]) -> str:
    return {"fullstack": " — Full-stack", "backend": " — Backend"}.get(flavor or "", "")


def schedule_for_learner(
    *,
    program: str,
    track: str,
    batches: Optional[list[dict]] = None,
    flavor: Optional[str] = None,
) -> str:
    """Return a formatted schedule for one learner's program + persona.

    Shows switch-to buckets with modules/dates; a default bucket is noted
    without a schedule. Empty string if program/track can't be mapped.

    `flavor` ('fullstack'/'backend'): for Academy Bucket A, which splits by
    flavor, show ONLY the learner's flavor when it's known. When None
    (ambiguous), both flavors are shown.
    """
    if batches is None:
        batches = get_batches_with_modules()

    prog = _norm_program(program)
    tkey = _OPTS_TRACK.get((prog, str(track).strip().lower()))
    if not tkey:
        return ""

    opts = get_bucket_options(program=prog, track=tkey)
    default = opts.default_bucket or ""
    learner_bases = _track_base_set(track)

    def matching(bucket: str) -> list[dict]:
        res = []
        for b in batches:
            if not _is_active(b):
                continue
            if _norm_program(b["program"]) != prog:
                continue
            if _norm_bucket(b["bucket"]) != _norm_bucket(bucket):
                continue
            if not (learner_bases & _track_base_set(b["track"])):
                continue
            res.append(b)
        return res

    lines: list[str] = []
    for bucket in opts.buckets:
        if default and _norm_bucket(bucket) == _norm_bucket(default):
            lines.append(
                f"Bucket {bucket} — your CURRENT default elective (already on your "
                "dashboard). Keep it if you don't want to change."
            )
            continue
        matches = matching(bucket)
        # For a flavour-split bucket, when we know the learner's flavour, show
        # only that variant (both if flavour is unknown/ambiguous).
        if flavor and any(b.get("flavor") for b in matches):
            only = [b for b in matches if b.get("flavor") == flavor]
            if only:
                matches = only
        if not matches:
            lines.append(f"Bucket {bucket}: schedule to be announced.")
            continue
        for b in matches:
            lines.append(f"Bucket {bucket}{_flavor_label(b.get('flavor'))}:")
            for name, when in b["modules"]:
                lines.append(f"   • {name}: {when}")
    return "\n".join(lines)
