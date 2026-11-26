"""
Read a Power BI per-module completion export and answer "has this learner
completed the modules of a given elective bucket?".

Background
----------
The Bucket A/B "already completed their default electives" check has no live
data source wired up (no DB / service-account access to what Power BI reads
from). Instead, an operator exports a granular per-module-per-learner report
from Power BI; it lands in ~/Downloads as `data (NN).xlsx`. MANY different
Power BI reports share that `data (NN).xlsx` name, so this module identifies
the RIGHT export by its columns (a fingerprint), not by filename.

This module is deliberately READ-ONLY and makes NO exclusion decision on its
own. It produces a {email -> set(completed modules)} map plus a name matcher;
the caller (the elective engine, which knows each learner's resolved bucket)
decides who is already done. Exclusions stay review-first by design.

Name matching has two real-world wrinkles, both confirmed against a live
export and handled here:

  * Case differs: config "Basics of GenAI and AI Agents" vs export
    "Basics of GenAI and AI agents" -> matched case-insensitively.
  * A config module name may carry alternative names joined by " / ", e.g.
    "Advance Programming Concepts / Full-stack LLD and Development 1". In the
    export these are SEPARATE module rows ("Advance Programming Concepts" OR
    "Full-stack LLD and Development 1"); completing EITHER counts.
"""

from __future__ import annotations

import os
from datetime import datetime
from glob import glob
from typing import Dict, List, Optional, Set

import pandas as pd

# Columns that uniquely identify the per-module completion export among all the
# other `data (NN).xlsx` Power BI reports that land in the same folder.
_FINGERPRINT_COLUMNS = {"email", "module_name", "module_status"}

# The module_status value that means "done". The live export only ever carries
# 'completed' or 'locked' (plus a few blanks), per the user's chosen rule:
# module_status == 'completed'.
_COMPLETED_STATUS = "completed"

# Where exported files land. Override with POWERBI_EXPORT_DIR in .env if needed.
_DEFAULT_EXPORT_DIR = os.path.expanduser(
    os.getenv("POWERBI_EXPORT_DIR", "~/Downloads")
)


def _normalise(name: object) -> str:
    """Lower-cased, whitespace-trimmed module name for case-insensitive match."""
    return str(name or "").strip().lower()


def alternative_names(config_module_name: str) -> List[str]:
    """
    Split a config module name on " / " into its alternative export names.

    "A / B" -> ["A", "B"]; a plain name -> [name]. Completing ANY alternative
    counts as completing the configured module.
    """
    parts = [p.strip() for p in str(config_module_name).split(" / ")]
    return [p for p in parts if p]


def is_export_file(path: str) -> bool:
    """True if `path` is the per-module completion export (by column fingerprint)."""
    try:
        # Read only the header row — cheap even for the ~8 MB export.
        cols = pd.read_excel(path, sheet_name=0, nrows=0).columns
    except Exception:
        return False
    return _FINGERPRINT_COLUMNS.issubset({str(c).strip() for c in cols})


def find_latest_export(export_dir: Optional[str] = None) -> Optional[str]:
    """
    Return the most-recently-modified Power BI completion export in `export_dir`,
    or None if no matching file is found.

    Scans newest-first and returns the first file whose columns match the
    fingerprint, so unrelated `data (NN).xlsx` reports are skipped.
    """
    directory = export_dir or _DEFAULT_EXPORT_DIR
    candidates = sorted(
        glob(os.path.join(directory, "*.xlsx")),
        key=lambda p: os.path.getmtime(p),
        reverse=True,
    )
    for path in candidates:
        if os.path.basename(path).startswith("~$"):
            continue  # Excel lock/temp file
        if is_export_file(path):
            return path
    return None


def export_date(path: str) -> datetime:
    """
    When this export was last written (i.e. when it was downloaded from Power
    BI) — the best available "how fresh is this data?" signal, since the file
    carries no export timestamp of its own.
    """
    return datetime.fromtimestamp(os.path.getmtime(path))


def load_completed_modules(path: str) -> Dict[str, Set[str]]:
    """
    Read an export into {email (lower) -> set of completed module names (lower)}.

    Only rows with module_status == 'completed' are kept. Names are normalised
    (lower-cased) so lookups via `has_completed` are case-insensitive.
    """
    df = pd.read_excel(path, sheet_name=0)
    missing = _FINGERPRINT_COLUMNS - {str(c).strip() for c in df.columns}
    if missing:
        raise ValueError(
            f"{path} is not a per-module completion export "
            f"(missing columns: {sorted(missing)})."
        )

    completed = df[df["module_status"].map(_normalise) == _COMPLETED_STATUS]

    result: Dict[str, Set[str]] = {}
    for email, module in zip(completed["email"], completed["module_name"]):
        key = _normalise(email)
        if not key:
            continue
        result.setdefault(key, set()).add(_normalise(module))
    return result


def has_completed(completed_modules: Set[str], config_module_name: str) -> bool:
    """True if any alternative name of `config_module_name` is in the set."""
    return any(
        _normalise(alt) in completed_modules
        for alt in alternative_names(config_module_name)
    )


def completed_bucket(completed_modules: Set[str], bucket_modules: List[str]) -> bool:
    """True only if EVERY module in `bucket_modules` has been completed."""
    if not bucket_modules:
        return False
    return all(has_completed(completed_modules, m) for m in bucket_modules)


def missing_from_bucket(
    completed_modules: Set[str], bucket_modules: List[str]
) -> List[str]:
    """Config module names from the bucket the learner has NOT yet completed."""
    return [m for m in bucket_modules if not has_completed(completed_modules, m)]
