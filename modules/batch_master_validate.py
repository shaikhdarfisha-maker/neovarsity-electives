"""
Batch Master validator for Neovarsity Electives.

READ-ONLY sanity check you run before an elective batch run, updated for the
two-tab grouped structure (Academy / DSML) with combined tracks and the
Academy Bucket-A Fullstack/Backend split.

Flags:
  ERROR   - an active batch is missing a required field (program/track/intake/
            bucket/batch name)
  ERROR   - two active batches would both match some learner (same program +
            intake + bucket + flavor, with overlapping base tracks) -> AMBIGUOUS
  WARNING - unknown program, an unparseable track, or a bucket not configured
            for that track in ELECTIVE_CONFIG
  WARNING - an Academy Bucket-A batch that doesn't specify Fullstack or Backend
  WARNING - an active batch with a blank Status

Valid programs / tracks / buckets are derived from ELECTIVE_CONFIG, so this
stays in sync when the config changes.

Run:
    python3 -m modules.batch_master_validate
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from modules.elective_config import ELECTIVE_CONFIG
from modules.batch_master import (
    _flavor_of,
    _is_active,
    _norm,
    _norm_bucket,
    _norm_intake,
    _norm_program,
    _track_base_set,
    get_batch_master_rows,
)


@dataclass
class Issue:
    severity: str  # "ERROR" | "WARNING"
    label: str     # human-readable identity of the batch (or "" for sheet-wide)
    message: str


# --------------------------------------------------------------------------- #
# Valid buckets per (program, base-track) from ELECTIVE_CONFIG.
# DSML Intermediate and Advanced both use the dsml "intermediate" config
# (the pipeline collapses Int/Adv), so both map to those buckets.
# --------------------------------------------------------------------------- #

def _build_valid_buckets() -> dict[tuple[str, str], set[str]]:
    valid: dict[tuple[str, str], set[str]] = {}
    for track in ("beginner", "intermediate", "advanced"):
        cfg = ELECTIVE_CONFIG.get("academy", {}).get(track)
        if cfg:
            valid[("academy", track)] = {_norm_bucket(b) for b in cfg.get("buckets", {})}

    beg = ELECTIVE_CONFIG.get("dsml", {}).get("beginner")
    if beg:
        valid[("dsml", "beginner")] = {_norm_bucket(b) for b in beg.get("buckets", {})}
    intr = ELECTIVE_CONFIG.get("dsml", {}).get("intermediate")
    if intr:
        buckets = {_norm_bucket(b) for b in intr.get("buckets", {})}
        valid[("dsml", "intermediate")] = buckets
        valid[("dsml", "advanced")] = buckets  # Int/Adv shares the config
    return valid


_VALID_BUCKETS = _build_valid_buckets()
_VALID_PROGRAMS = {"academy", "dsml"}


def _label(row: dict) -> str:
    return (
        f"{row.get('program','')}/{row.get('track','')}/{row.get('intake','')}"
        f"/bkt {row.get('bucket','')} [{row.get('batch_name','')}]"
    )


# --------------------------------------------------------------------------- #
# Pure validation (no network — unit-testable)
# --------------------------------------------------------------------------- #

def validate_rows(rows: list[dict]) -> list[Issue]:
    """Validate shaped Batch Master header rows (from get_batch_master_rows)."""
    issues: list[Issue] = []

    # (program, intake, bucket, flavor) -> list of (label, base_track_set) for
    # active, named rows — used to detect overlapping matches.
    groups: dict[tuple, list[tuple[str, frozenset]]] = defaultdict(list)

    for row in rows:
        if not _is_active(row):
            continue
        label = _label(row)

        program_raw = row.get("program")
        track_raw = row.get("track")
        intake_raw = row.get("intake")
        bucket_raw = row.get("bucket")
        name_raw = row.get("batch_name")

        program = _norm_program(program_raw)
        bases = _track_base_set(track_raw)
        flavor = _flavor_of(track_raw)

        # Required fields
        missing = [
            lbl for lbl, val in (
                ("Program", program_raw), ("Persona/Track", track_raw),
                ("Intake", intake_raw), ("Bucket", bucket_raw), ("Batch Name", name_raw),
            ) if _norm(val) == ""
        ]
        if missing:
            issues.append(Issue("ERROR", label,
                f"Missing required field(s): {', '.join(missing)}."))

        if _norm(row.get("status")) == "":
            issues.append(Issue("WARNING", label,
                "Blank Status — treated as active. Set it to 'active' explicitly."))

        # Program / track / bucket sanity
        if _norm(program_raw) != "" and program not in _VALID_PROGRAMS:
            issues.append(Issue("WARNING", label,
                f"Unknown Program {program_raw!r} (expected Academy or DSML)."))
        elif _norm(track_raw) != "":
            if not bases:
                issues.append(Issue("WARNING", label,
                    f"Could not read any base track (Beginner/Intermediate/Advanced) "
                    f"from {track_raw!r}."))
            elif _norm(bucket_raw) != "":
                allowed = set()
                for b in bases:
                    allowed |= _VALID_BUCKETS.get((program, b), set())
                if _norm_bucket(bucket_raw) not in allowed:
                    issues.append(Issue("WARNING", label,
                        f"Bucket {bucket_raw!r} is not configured for "
                        f"{program_raw}/{track_raw} (configured: {sorted(allowed)})."))

        # Academy Bucket A must declare Fullstack or Backend
        if program == "academy" and _norm_bucket(bucket_raw) == "a" and flavor is None:
            issues.append(Issue("WARNING", label,
                "Academy Bucket A batch should specify Fullstack or Backend in the "
                "Persona/Track (e.g. 'Advanced - Backend')."))

        # Collect for overlap detection (only fully-specified, named rows)
        if _norm(name_raw) != "" and not missing and bases:
            key = (program, _norm_intake(intake_raw), _norm_bucket(bucket_raw), flavor)
            groups[key].append((label, frozenset(bases)))

    # Cross-row: within one (program, intake, bucket, flavor), any two rows whose
    # base-track sets overlap would both match a learner -> AMBIGUOUS.
    for (program, intake, bucket, flavor), members in groups.items():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                if members[i][1] & members[j][1]:
                    issues.append(Issue("ERROR", "",
                        f"Two active batches overlap for program={program}, "
                        f"intake={intake}, bucket={bucket}"
                        + (f", flavor={flavor}" if flavor else "")
                        + f" — a learner would match both, resolving AMBIGUOUS:\n"
                        f"       - {members[i][0]}\n       - {members[j][0]}"))

    return issues


def format_report(rows: list[dict], issues: list[Issue]) -> str:
    lines = [
        "=" * 64,
        "BATCH MASTER VALIDATION",
        "=" * 64,
        f"Active batches: {sum(1 for r in rows if _is_active(r))}   "
        f"(total header rows read: {len(rows)})",
    ]
    counts = Counter(i.severity for i in issues)
    lines.append(f"Issues: {counts.get('ERROR', 0)} error(s), {counts.get('WARNING', 0)} warning(s)")
    lines.append("")
    if not issues:
        lines.append("OK — no problems found.")
        return "\n".join(lines)
    for iss in issues:
        where = f" ({iss.label})" if iss.label else " (sheet-wide)"
        lines.append(f"[{iss.severity}]{where} {iss.message}")
    return "\n".join(lines)


if __name__ == "__main__":
    _rows = get_batch_master_rows()
    _issues = validate_rows(_rows)
    print(format_report(_rows, _issues))
    raise SystemExit(1 if any(i.severity == "ERROR" for i in _issues) else 0)
