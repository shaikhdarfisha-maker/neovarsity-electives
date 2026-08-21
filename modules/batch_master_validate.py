"""
Batch Master validator for Neovarsity Electives.

READ-ONLY sanity check you run before an elective batch run. It flags problems
that would otherwise cause a silent wrong-batch or a mid-run STOP:

  ERROR   - an active row is missing a required field (program/track/intake/
            bucket/batch name)
  ERROR   - two or more active rows share one lookup key (would resolve to
            AMBIGUOUS and STOP at runtime — see resolve_batch)
  WARNING - unknown program, or a track/bucket not present in ELECTIVE_CONFIG
            for that program (likely a typo)
  WARNING - an active row has a blank Status (it still counts as active, but
            being explicit is safer)

Valid programs / tracks / buckets are derived from ELECTIVE_CONFIG, so this
stays in sync automatically when the config changes — no second list to keep.

Run:
    python3 -m modules.batch_master_validate
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from modules.elective_config import ELECTIVE_CONFIG
from modules.batch_master import (
    _is_active,
    _norm,
    _norm_bucket,
    _norm_intake,
    _norm_program,
    _norm_track,
    get_batch_master_rows,
)


@dataclass
class Issue:
    severity: str  # "ERROR" | "WARNING"
    row_index: int  # 1-based data row (row 2 in the sheet = index 1), 0 = whole sheet
    message: str


# --------------------------------------------------------------------------- #
# Valid (program, canonical-track) -> set of valid normalised bucket tokens,
# built straight from ELECTIVE_CONFIG so there's no second source of truth.
# --------------------------------------------------------------------------- #

def _build_valid_buckets() -> dict[tuple[str, str], set[str]]:
    valid: dict[tuple[str, str], set[str]] = {}

    for track in ("beginner", "intermediate", "advanced"):
        cfg = ELECTIVE_CONFIG.get("academy", {}).get(track)
        if cfg:
            valid[("academy", track)] = {
                _norm_bucket(b) for b in cfg.get("buckets", {})
            }

    # DSML: pipeline collapses Intermediate/Advanced into one track that uses
    # the dsml "intermediate" config (see elective_engine._get_config_track).
    beg = ELECTIVE_CONFIG.get("dsml", {}).get("beginner")
    if beg:
        valid[("dsml", "beginner")] = {_norm_bucket(b) for b in beg.get("buckets", {})}

    int_cfg = ELECTIVE_CONFIG.get("dsml", {}).get("intermediate")
    if int_cfg:
        valid[("dsml", "intermediate_advanced")] = {
            _norm_bucket(b) for b in int_cfg.get("buckets", {})
        }

    return valid


_VALID_BUCKETS = _build_valid_buckets()
_VALID_PROGRAMS = {"academy", "dsml"}


# --------------------------------------------------------------------------- #
# Pure validation (no network — unit-testable)
# --------------------------------------------------------------------------- #

def validate_rows(rows: list[dict]) -> list[Issue]:
    """Validate shaped Batch Master rows (from batch_master._shape_row).

    Returns issues in row order, ERRORs and WARNINGs interleaved by row, with
    cross-row duplicate-key issues appended at the end.
    """
    issues: list[Issue] = []

    # key -> list of 1-based row indexes (active, named rows only)
    active_keys: dict[tuple, list[int]] = defaultdict(list)

    for i, row in enumerate(rows, start=1):
        active = _is_active(row)

        program_raw = row.get("program")
        track_raw = row.get("track")
        intake_raw = row.get("intake")
        bucket_raw = row.get("bucket")
        name_raw = row.get("batch_name")

        program = _norm_program(program_raw)
        track = _norm_track(track_raw)

        # Required-field checks apply to active rows (historical rows may be
        # partially filled and are intentionally left alone).
        if active:
            missing = [
                label
                for label, val in (
                    ("Program", program_raw),
                    ("Persona/Track", track_raw),
                    ("Intake", intake_raw),
                    ("Bucket", bucket_raw),
                    ("Batch Name", name_raw),
                )
                if _norm(val) == ""
            ]
            if missing:
                issues.append(Issue(
                    "ERROR", i,
                    f"Active row missing required field(s): {', '.join(missing)}.",
                ))

            if _norm(row.get("status")) == "":
                issues.append(Issue(
                    "WARNING", i,
                    "Blank Status — treated as active. Set it to 'active' explicitly.",
                ))

            # Program / track / bucket sanity against ELECTIVE_CONFIG.
            if _norm(program_raw) != "" and program not in _VALID_PROGRAMS:
                issues.append(Issue(
                    "WARNING", i,
                    f"Unknown Program {program_raw!r} (expected Academy or DSML).",
                ))
            elif _norm(track_raw) != "":
                if (program, track) not in _VALID_BUCKETS:
                    issues.append(Issue(
                        "WARNING", i,
                        f"Track {track_raw!r} is not configured for program "
                        f"{program_raw!r}.",
                    ))
                elif _norm(bucket_raw) != "" and \
                        _norm_bucket(bucket_raw) not in _VALID_BUCKETS[(program, track)]:
                    valid = sorted(_VALID_BUCKETS[(program, track)])
                    issues.append(Issue(
                        "WARNING", i,
                        f"Bucket {bucket_raw!r} is not configured for "
                        f"{program_raw}/{track_raw} (configured: {valid}).",
                    ))

            # Only rows that could actually resolve contribute to a key clash.
            if _norm(name_raw) != "" and not missing:
                key = (program, track, _norm_intake(intake_raw), _norm_bucket(bucket_raw))
                active_keys[key].append(i)

    # Cross-row: duplicate active lookup keys -> would be AMBIGUOUS at runtime.
    for key, indexes in active_keys.items():
        if len(indexes) > 1:
            program, track, intake, bucket = key
            sheet_rows = [idx + 1 for idx in indexes]  # +1: header is row 1
            issues.append(Issue(
                "ERROR", 0,
                f"Duplicate active key program={program}, track={track}, "
                f"intake={intake}, bucket={bucket} on sheet rows {sheet_rows} — "
                "resolution would STOP as AMBIGUOUS. Deactivate the stale row(s).",
            ))

    return issues


def format_report(rows: list[dict], issues: list[Issue]) -> str:
    active = sum(1 for r in rows if _is_active(r))
    lines = [
        "=" * 60,
        "BATCH MASTER VALIDATION",
        "=" * 60,
        f"Total rows: {len(rows)}   Active: {active}   Inactive/historical: {len(rows) - active}",
    ]

    counts = Counter(iss.severity for iss in issues)
    lines.append(f"Issues: {counts.get('ERROR', 0)} error(s), {counts.get('WARNING', 0)} warning(s)")
    lines.append("")

    if not issues:
        lines.append("OK — no problems found.")
        return "\n".join(lines)

    for iss in issues:
        where = "sheet-wide" if iss.row_index == 0 else f"row {iss.row_index + 1}"  # +1: header is row 1
        lines.append(f"[{iss.severity}] ({where}) {iss.message}")

    return "\n".join(lines)


if __name__ == "__main__":
    _rows = get_batch_master_rows()
    _issues = validate_rows(_rows)
    print(format_report(_rows, _issues))
    # Non-zero exit if any ERROR, so this can gate a run in a script/CI.
    raise SystemExit(1 if any(i.severity == "ERROR" for i in _issues) else 0)
