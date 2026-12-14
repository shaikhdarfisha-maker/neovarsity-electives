"""
Old/new module name mapping for Neovarsity Electives (phase 1, read-only).

Scaler 2.0 and 3.0 use different names for the same module. This module loads
the reviewed mapping and answers one question: "does this module name meet this
eligibility requirement, whichever curriculum name it carries?"

Files (both committed, both edited by hand, never written by code):
  config/module_mapping.csv             new_module_name, old_module_name
  config/eligibility_requirements.json  requirement -> accepted names, aliases

Design rules:
  * The CSV is loaded as is. Original text is kept on every record.
  * Names are compared by a normalised key (case, spacing, brackets, dashes and
    punctuation drift do not matter).
  * Equivalence is explicit. A requirement lists its accepted names, and an
    alias group links two spellings of one module. Groups are never merged into
    each other, so one shared name cannot bridge two requirements.
  * Nothing here makes an eligibility decision and nothing here changes the
    engine. It is a lookup layer for later phases.
"""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MAPPING_PATH = _ROOT / "config" / "module_mapping.csv"
DEFAULT_REQUIREMENTS_PATH = _ROOT / "config" / "eligibility_requirements.json"


def normalise_name(name: object) -> str:
    """
    Comparison key for a module name.

    Lower case, "&" read as "and", dashes and punctuation turned into spaces,
    runs of spaces collapsed. "Introduction to Programming (Beginner) 1" and
    "Introduction to Programming Beginner 1" give the same key.
    """
    text = unicodedata.normalize("NFKC", str(name or ""))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


# --------------------------------------------------------------------------- #
# Mapping CSV
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class MappingRow:
    csv_row: int          # line number in the CSV (header is line 1)
    new_name: str         # original text, "" if the row has no new name
    old_name: str         # original text, "" if the row has no old name


def load_mapping(path: Optional[Path] = None) -> List[MappingRow]:
    """Read the mapping CSV. Rows are returned in file order, text untouched."""
    path = Path(path or DEFAULT_MAPPING_PATH)
    rows: List[MappingRow] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None or [h.strip() for h in header[:2]] != [
            "new_module_name",
            "old_module_name",
        ]:
            raise ValueError(
                f"{path} must start with the header new_module_name,old_module_name"
            )
        for line_no, record in enumerate(reader, start=2):
            if not any(cell.strip() for cell in record):
                continue
            new = record[0].strip() if len(record) > 0 else ""
            old = record[1].strip() if len(record) > 1 else ""
            rows.append(MappingRow(csv_row=line_no, new_name=new, old_name=old))
    return rows


def csv_name_keys(rows: Iterable[MappingRow]) -> Set[str]:
    """Every normalised name that appears anywhere in the CSV."""
    keys: Set[str] = set()
    for row in rows:
        for name in (row.new_name, row.old_name):
            key = normalise_name(name)
            if key:
                keys.add(key)
    return keys


# --------------------------------------------------------------------------- #
# Requirements and aliases
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class AcceptedName:
    name: str
    version: str
    csv_row: Optional[int]
    confirmed: bool
    note: str = ""

    @property
    def key(self) -> str:
        return normalise_name(self.name)


@dataclass(frozen=True)
class Requirement:
    id: str
    program: str
    label: str
    accepted: tuple
    rejected: tuple          # normalised keys that must never count
    rejected_reasons: Dict[str, str] = field(default_factory=dict)
    unresolved: str = ""


@dataclass(frozen=True)
class AliasGroup:
    names: tuple
    csv_rows: tuple
    confirmed: bool
    note: str = ""

    @property
    def keys(self) -> frozenset:
        return frozenset(normalise_name(n) for n in self.names)


@dataclass
class Registry:
    requirements: List[Requirement]
    aliases: List[AliasGroup]

    # -- lookups ---------------------------------------------------------- #

    def requirement(self, requirement_id: str) -> Requirement:
        for req in self.requirements:
            if req.id == requirement_id:
                return req
        raise KeyError(requirement_id)

    def expand(self, name: object) -> Set[str]:
        """
        The name's own key plus the keys of every alias group it belongs to.
        One hop only: groups are not chained into each other.
        """
        key = normalise_name(name)
        if not key:
            return set()
        keys = {key}
        for group in self.aliases:
            if key in group.keys:
                keys |= group.keys
        return keys

    def accepted_keys(self, requirement_id: str) -> Set[str]:
        """Every key that meets the requirement, alias spellings included."""
        req = self.requirement(requirement_id)
        keys: Set[str] = set()
        for item in req.accepted:
            keys |= self.expand(item.name)
        return keys - set(req.rejected)

    def requirements_for(self, name: object, program: Optional[str] = None) -> List[str]:
        """Requirement ids met by a module with this name (optionally one program)."""
        key = normalise_name(name)
        if not key:
            return []
        found = []
        for req in self.requirements:
            if program and req.program != program.strip().lower():
                continue
            if key in req.rejected:
                continue
            if key in self.accepted_keys(req.id):
                found.append(req.id)
        return found

    def matches(self, requirement_id: str, name: object) -> bool:
        return requirement_id in self.requirements_for(name)


def load_registry(path: Optional[Path] = None) -> Registry:
    """Read the reviewed requirements file."""
    path = Path(path or DEFAULT_REQUIREMENTS_PATH)
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)

    requirements: List[Requirement] = []
    for item in raw.get("requirements", []):
        accepted = tuple(
            AcceptedName(
                name=a["name"],
                version=str(a.get("version", "")),
                csv_row=a.get("csv_row"),
                confirmed=bool(a.get("confirmed", False)),
                note=a.get("note", ""),
            )
            for a in item.get("accepted", [])
        )
        rejected_items = item.get("rejected", [])
        requirements.append(
            Requirement(
                id=item["id"],
                program=item["program"].strip().lower(),
                label=item.get("label", item["id"]),
                accepted=accepted,
                rejected=tuple(normalise_name(r["name"]) for r in rejected_items),
                rejected_reasons={
                    normalise_name(r["name"]): r.get("reason", "")
                    for r in rejected_items
                },
                unresolved=item.get("unresolved", ""),
            )
        )

    aliases = [
        AliasGroup(
            names=tuple(a["names"]),
            csv_rows=tuple(a.get("csv_rows", [])),
            confirmed=bool(a.get("confirmed", False)),
            note=a.get("note", ""),
        )
        for a in raw.get("aliases", [])
    ]
    return Registry(requirements=requirements, aliases=aliases)
