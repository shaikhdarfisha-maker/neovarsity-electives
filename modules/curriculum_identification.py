"""
Curriculum identification (phase 3): is this learner on Scaler 2.0 or 3.0?

Kept separate from eligibility. It never decides eligibility on its own. It reads
a learner's module history (from the Power BI export) and reports 2.0, 3.0 or
UNDETERMINED, with the evidence it used, so a person can see why.

Evidence rules (from the design doc):
  * Evidence comes from module names only, never from batch names or a manual
    version field.
  * A name is 2.0-only if it is an old name in the mapping CSV and not also a new
    name. It is 3.0-only if it is a new name and not also an old name, including
    the new-only rows. A name in both columns (unchanged in 3.0) is neutral and
    proves nothing.
  * Names that are not in the CSV are ignored.
  * Elective bucket modules are excluded: ELECTIVE_CONFIG lists them under old
    names for every learner, so they would always look like 2.0.
  * Completed and in-progress (Locked) records both count. Other statuses do not.
  * Several names for one module count once. Rows of the CSV that share a name
    are one logical module (for example the two new names that replace HLD), and
    alias spellings are joined to it.
  * 2.0 needs at least N 2.0-only modules and no 3.0-only module. 3.0 needs at
    least N 3.0-only modules; because migration only goes forward (2.0 -> 3.0),
    3.0-only modules outweigh any leftover 2.0-only ones, so a learner with >= N
    3.0-only modules reads 3.0 even if 2.0-only modules are also present (the old
    ones are migration residue). Everything else is UNDETERMINED. N is 2: one
    version-only module is never enough on its own.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

from modules.elective_config import ELECTIVE_CONFIG
from modules.module_mapping import (
    DEFAULT_MAPPING_PATH,
    DEFAULT_REQUIREMENTS_PATH,
    MappingRow,
    Registry,
    load_mapping,
    load_registry,
    normalise_name,
)

V2_0 = "2.0"
V3_0 = "3.0"
UNDETERMINED = "UNDETERMINED"

MIN_EVIDENCE = 2  # N: distinct version-only modules needed

# module_status values that count as evidence the learner is on the module
EVIDENCE_STATUSES = {"completed", "locked"}


@dataclass
class CurriculumReading:
    version: str                                   # "2.0" | "3.0" | "UNDETERMINED"
    reason: str
    old_only: List[str] = field(default_factory=list)   # one example name per logical module
    new_only: List[str] = field(default_factory=list)
    neutral: int = 0                                # distinct neutral names seen
    ignored_electives: int = 0
    unmapped: int = 0                               # names not in the CSV

    def as_evidence(self) -> dict:
        return {
            "version": self.version,
            "reason": self.reason,
            "old_only": self.old_only,
            "new_only": self.new_only,
            "neutral": self.neutral,
            "ignored_electives": self.ignored_electives,
            "unmapped": self.unmapped,
        }


class _Groups:
    """Union-find over name keys, so names that stand for one module share a root."""

    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, key: str) -> str:
        self.parent.setdefault(key, key)
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _elective_keys(requirements_path: Path) -> Set[str]:
    """
    Normalised names of every elective bucket module, old and new.

    Old names come from ELECTIVE_CONFIG (a name like "A / B" gives both). New
    names come from the "elective_modules_3_0" list in the requirements file.
    """
    keys: Set[str] = set()
    for program in ELECTIVE_CONFIG.values():
        for track in program.values():
            for modules in track.get("buckets", {}).values():
                for module in modules:
                    for part in str(module).split(" / "):
                        key = normalise_name(part)
                        if key:
                            keys.add(key)
    with open(requirements_path, encoding="utf-8") as handle:
        raw = json.load(handle)
    for name in raw.get("elective_modules_3_0", []):
        key = normalise_name(name)
        if key:
            keys.add(key)
    return keys


class CurriculumIdentifier:
    def __init__(
        self,
        rows: List[MappingRow],
        registry: Registry,
        elective_keys: Set[str],
        min_evidence: int = MIN_EVIDENCE,
    ) -> None:
        self.min_evidence = min_evidence
        self.elective_keys = set(elective_keys)

        old_keys: Set[str] = set()
        new_keys: Set[str] = set()
        groups = _Groups()
        for row in rows:
            old = normalise_name(row.old_name)
            new = normalise_name(row.new_name)
            if old:
                old_keys.add(old)
            if new:
                new_keys.add(new)
            if old and new:
                groups.union(old, new)
            elif old:
                groups.find(old)
            elif new:
                groups.find(new)
        # Rows that share a name are one module: the union above joins them
        # (HLD appears in two rows, so HLD and both of its new names share a root).
        for alias in registry.aliases:
            keys = sorted(alias.keys)
            for other in keys[1:]:
                groups.union(keys[0], other)

        self.old_only = old_keys - new_keys
        self.new_only = new_keys - old_keys
        self.neutral = old_keys & new_keys

        # An alias spelling takes the version of the name it stands for, so
        # "Spreadsheets & Dashboarding..." reads as the 3.0 "Excel & Dashboarding..."
        # module. Groups that span two classes are left alone.
        for alias in registry.aliases:
            for bucket in (self.old_only, self.new_only, self.neutral):
                if alias.keys & bucket and not (alias.keys & (self._others(bucket))):
                    bucket |= set(alias.keys)

        self.known = self.old_only | self.new_only | self.neutral
        self._groups = groups

    def _others(self, bucket: Set[str]) -> Set[str]:
        sets = (self.old_only, self.new_only, self.neutral)
        merged: Set[str] = set()
        for other in sets:
            if other is not bucket:
                merged |= other
        return merged

    def identify(self, records: Iterable) -> CurriculumReading:
        """`records` are ModuleRecord-like objects with .name and .status."""
        old_modules: Dict[str, str] = {}
        new_modules: Dict[str, str] = {}
        neutral: Set[str] = set()
        electives = 0
        unmapped = 0
        seen: Set[str] = set()

        for record in records:
            if str(record.status).strip().lower() not in EVIDENCE_STATUSES:
                continue
            key = normalise_name(record.name)
            if not key or key in seen:
                continue
            seen.add(key)

            if key in self.elective_keys:
                electives += 1
                continue
            if key not in self.known:
                unmapped += 1
                continue
            root = self._groups.find(key)
            if key in self.neutral:
                neutral.add(root)
            elif key in self.old_only:
                old_modules.setdefault(root, record.name)
            elif key in self.new_only:
                new_modules.setdefault(root, record.name)

        old_examples = sorted(old_modules.values())
        new_examples = sorted(new_modules.values())
        reading = CurriculumReading(
            version=UNDETERMINED,
            reason="",
            old_only=old_examples,
            new_only=new_examples,
            neutral=len(neutral),
            ignored_electives=electives,
            unmapped=unmapped,
        )

        n_old, n_new, n = len(old_examples), len(new_examples), self.min_evidence
        if n_old >= n and n_new == 0:
            reading.version = V2_0
            reading.reason = f"{n_old} modules exist only in 2.0 and none only in 3.0."
        elif n_new >= n and n_old == 0:
            reading.version = V3_0
            reading.reason = f"{n_new} modules exist only in 3.0 and none only in 2.0."
        elif n_new >= n:
            # Both curricula appear, but there is solid 3.0 evidence. Curriculum
            # migration only goes forward (2.0 -> 3.0), so the 2.0-only modules are
            # residue from before the switch — classify as 3.0. Eligibility still
            # separately requires the 3.0 base module to be completed, so a learner
            # here who hasn't finished the base just reads NOT_READY, not eligible.
            reading.version = V3_0
            reading.reason = (
                f"Both curricula appear ({n_old} 2.0-only, {n_new} 3.0-only); "
                f">= {n} 3.0-only modules means the learner has moved to 3.0 (migration)."
            )
        elif n_old and n_new:
            reading.reason = (
                f"Both curricula appear: {n_old} 2.0-only and {n_new} 3.0-only modules "
                f"(only {n_new} 3.0-only; need {n} to call it 3.0)."
            )
        elif n_old or n_new:
            reading.reason = (
                f"Not enough evidence: {n_old} 2.0-only and {n_new} 3.0-only modules "
                f"(need at least {n})."
            )
        else:
            reading.reason = "No 2.0-only or 3.0-only modules in the history."
        return reading


@lru_cache(maxsize=1)
def default_identifier() -> CurriculumIdentifier:
    """Identifier built from the committed config files (loaded once)."""
    return CurriculumIdentifier(
        rows=load_mapping(DEFAULT_MAPPING_PATH),
        registry=load_registry(DEFAULT_REQUIREMENTS_PATH),
        elective_keys=_elective_keys(DEFAULT_REQUIREMENTS_PATH),
    )
