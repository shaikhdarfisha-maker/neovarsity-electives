"""
Academy elective count from the Power BI export (phase 4b).

Replaces the roster column `electives_started_or_completed` as the source for the
"more than 1 elective" gate. A module counts when its status is "completed" or
"locked" (classes in progress), so started and completed are both counted, as the
roster column did.

Unit: DISTINCT ELECTIVE MODULES, with an old name and its new name counted once.
The roster column's unit was never written down, so the shadow report keeps both
numbers side by side. Check them before switching on.

The elective list is Academy only: the 13 modules of Academy buckets 1 to 3 plus
their old names (from the mapping CSV and the old ELECTIVE_CONFIG). The old
Full-stack LLD 1 to 3 names are NOT electives here, they are core modules.
Distributed System Design is HLD for Academy, so it is not counted either.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Dict, Iterable, Set

from modules.elective_config import ELECTIVE_CONFIG
from modules.module_mapping import load_mapping, normalise_name

COUNTED_STATUSES = {"completed", "locked"}

ACADEMY_ELECTIVES_3_0 = [
    "Data Engineering",
    "DSA Edge: Advanced Patterns & Interview Techniques",
    "Product Management for Engineers",
    "Advanced Analytics with Python, Pandas & AI Workflows",
    "Statistics, Experimentation & AI for Data-Driven Decisions",
    "Advanced Product Analytics",
    "Mathematical Foundations for AI",
    "Machine Learning with AI Workflows",
    "Linux and Shell Scripting 1",
    "Linux and Shell Scripting 2",
    "DevOps Tools 1",
    "DevOps Tools 2",
    "AWS 1",
]

# old bucket A names that are really the core Full-stack LLD modules
_CORE_NOT_ELECTIVE = {
    normalise_name(n)
    for n in (
        "Advance Programming Concepts", "Full-stack LLD and Development 1",
        "Low Level Design", "Full-stack LLD and Development 2",
        "Advance Software Engineering", "Full-stack LLD and Development 3",
    )
}


@lru_cache(maxsize=1)
def _groups() -> Dict[str, str]:
    """name key -> logical module id (an old name and its new name share one id)."""
    pair_of: Dict[str, str] = {}
    new_keys = {normalise_name(n): n for n in ACADEMY_ELECTIVES_3_0}
    for key in new_keys:
        pair_of[key] = key
    for row in load_mapping():
        new_key = normalise_name(row.new_name)
        old_key = normalise_name(row.old_name)
        if new_key in new_keys and old_key:
            pair_of[old_key] = new_key
    # old ELECTIVE_CONFIG academy names that are real electives
    for track in ELECTIVE_CONFIG.get("academy", {}).values():
        for modules in track.get("buckets", {}).values():
            for module in modules:
                for part in str(module).split(" / "):
                    key = normalise_name(part)
                    if key and key not in _CORE_NOT_ELECTIVE:
                        pair_of.setdefault(key, key)
    return pair_of


def count_electives(records: Iterable) -> dict:
    """{"count": int, "modules": [names]} from ModuleRecord-like items."""
    groups = _groups()
    found: Dict[str, str] = {}
    for record in records:
        if str(record.status).strip().lower() not in COUNTED_STATUSES:
            continue
        key = normalise_name(record.name)
        if key in groups:
            found.setdefault(groups[key], record.name)
    return {"count": len(found), "modules": sorted(found.values())}
