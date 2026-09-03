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


def get_batches_with_modules() -> list[dict]:
    """Read both Batch Master tabs; return each batch with its module list.

    Each item: {program, track, intake, bucket, batch_name, status, flavor,
    modules: [(module_name, when_str), ...]} (grouped/forward-filled).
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
                    "flavor": _flavor_of(g("persona/track")), "modules": [],
                }
                out.append(cur)
            if cur is not None:
                mod = g("module name")
                if mod:
                    cur["modules"].append((mod, _when(g("start date"), g("end date"))))
    return out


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
