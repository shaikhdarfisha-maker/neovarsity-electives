"""
Offline tests for the phase 1 mapping layer. Run:  python3 -m pytest tests -q
No Google, Supabase or network access is used.
"""

import json

import pandas as pd
import pytest

from modules.module_mapping import (
    MappingRow,
    load_mapping,
    load_registry,
    normalise_name,
)
from modules.module_mapping_validate import check_export, validate


@pytest.fixture(scope="module")
def registry():
    return load_registry()


@pytest.fixture(scope="module")
def rows():
    return load_mapping()


# --- normaliser -------------------------------------------------------------

def test_brackets_and_spacing_drift_match():
    assert normalise_name("Introduction to Programming (Beginner) 1") == normalise_name(
        "Introduction to Programming Beginner 1"
    )
    assert normalise_name("ML Coding:  Supervised Learning") == normalise_name(
        "ML Coding: Supervised Learning"
    )


def test_case_ampersand_and_dash_drift_match():
    assert normalise_name("high level design") == normalise_name("High Level Design")
    assert normalise_name("Cloud & Data Analytics on AWS") == normalise_name(
        "cloud and data analytics on aws"
    )
    assert normalise_name("Backend Product Systems – Deep Dive") == normalise_name(
        "Backend Product Systems - Deep Dive"
    )


def test_blank_names():
    assert normalise_name(None) == ""
    assert normalise_name("  ") == ""


# --- mapping CSV ------------------------------------------------------------

def test_csv_loads_with_original_text(rows):
    assert len(rows) >= 95
    row28 = next(r for r in rows if r.csv_row == 28)
    assert row28.old_name == "Backend Project" and row28.new_name == ""
    row38 = next(r for r in rows if r.csv_row == 38)
    assert row38.old_name == "High Level Design"
    assert row38.new_name.startswith("Distributed System Design")


def test_bad_csv_header_is_refused(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        load_mapping(bad)


# --- requirements -----------------------------------------------------------

@pytest.mark.parametrize(
    "name",
    [
        "High Level Design",
        "Distributed System Design & AI-Integrated Architectures",
        "System Design",
        "  high level design ",
    ],
)
def test_hld_accepts_old_and_both_new_names(registry, name):
    assert registry.matches("ACAD_HLD", name)


@pytest.mark.parametrize(
    "name",
    [
        "Backend Capstone Project",
        "Backend Project",
        "AI-First Backend Capstone Project - Advance",
        "Backend LLD and Development 4",
    ],
)
def test_backend_capstone_accepts_confirmed_names(registry, name):
    assert registry.matches("ACAD_BACKEND_CAPSTONE", name)


def test_primer_alone_does_not_count(registry):
    primer = "AI-First Backend Capstone Project - Primer"
    assert not registry.matches("ACAD_BACKEND_CAPSTONE", primer)
    assert registry.requirements_for(primer) == []


@pytest.mark.parametrize(
    "name",
    [
        "Full-Stack LLD and Development 4",
        "Backend Product Systems, APIs and Production Engineering",
        "Backend Product Systems - Deep Dive",
    ],
)
def test_fullstack_lld4_accepts_old_and_both_new_names(registry, name):
    assert registry.matches("ACAD_FULLSTACK_LLD4", name)


def test_dsml_base_is_the_aws_module(registry):
    assert registry.matches("DSML_BASE", "Cloud & Data Analytics on AWS")
    assert registry.requirements_for("Cloud & Data Analytics on AWS", program="academy") == []


def test_dsml_2_0_base_is_mlops(registry):
    assert registry.matches("DSML_BASE", "MLOps")
    assert registry.matches("DSML_BASE", "mlops")
    # the new names MLOps maps to are not the base module
    assert not registry.matches("DSML_BASE", "MLOps & AI Deployment")
    assert not registry.matches("DSML_BASE", "ML Systems, MLOps & DataOps")
    # the AIML module is a different module
    assert not registry.matches("DSML_BASE", "MLOPS (AIML)")
    assert registry.requirements_for("MLOps", program="academy") == []


def test_number_four_trap(registry):
    # Data Structure Algorithms 4 must never meet a qualifier on its own
    assert registry.requirements_for("Data Structure Algorithms 4") == []
    assert registry.requirements_for("Advanced DSA: DP, Heaps & Graphs — Crack It with AI Edge") == []


def test_one_name_never_meets_two_academy_requirements(registry):
    for name in [
        "High Level Design",
        "Backend Project",
        "Full-Stack LLD and Development 4",
        "System Design",
    ]:
        assert len(registry.requirements_for(name, program="academy")) == 1


def test_alias_expansion_is_one_hop(registry):
    # LLD 2 alias group does not leak into the LLD 1 or LLD 3 groups
    keys = registry.expand("Low Level Design")
    assert normalise_name("Full-Stack LLD and Development 2") in keys
    assert normalise_name("Full-Stack LLD and Development 1") not in keys
    assert normalise_name("Advance Software Engineering") not in keys


def test_spreadsheets_alias(registry):
    assert normalise_name("Excel & Dashboarding with AI Storytelling") in registry.expand(
        "Spreadsheets & Dashboarding with AI Storytelling"
    )


# --- validator --------------------------------------------------------------

def test_shipped_files_have_no_errors(registry, rows):
    issues = validate(registry, rows)
    assert [i for i in issues if i.severity == "ERROR"] == []


def _registry_from(tmp_path, data):
    path = tmp_path / "req.json"
    path.write_text(json.dumps(data))
    return load_registry(path)


def _req(req_id, names, **extra):
    return {
        "id": req_id,
        "program": "academy",
        "label": req_id,
        "accepted": [
            {"name": n, "version": "2.0", "csv_row": None, "confirmed": True} for n in names
        ],
        "rejected": extra.get("rejected", []),
    }


FAKE_ROWS = [MappingRow(2, "New A", "Old A"), MappingRow(3, "New B", "Old B")]


def test_validator_flags_name_in_two_requirements(tmp_path):
    reg = _registry_from(
        tmp_path,
        {"requirements": [_req("R1", ["Old A"]), _req("R2", ["old  a", "Old B"])], "aliases": []},
    )
    errors = [i for i in validate(reg, FAKE_ROWS) if i.severity == "ERROR"]
    assert any("count twice" in e.message for e in errors)


def test_validator_flags_alias_that_bridges_requirements(tmp_path):
    reg = _registry_from(
        tmp_path,
        {
            "requirements": [_req("R1", ["Old A"]), _req("R2", ["Old B"])],
            "aliases": [{"names": ["Old A", "Old B"], "csv_rows": [], "confirmed": True}],
        },
    )
    errors = [i for i in validate(reg, FAKE_ROWS) if i.severity == "ERROR"]
    assert any("alias links" in e.message for e in errors)


def test_validator_flags_wrong_csv_row(tmp_path):
    data = {"requirements": [_req("R1", ["Old A"])], "aliases": []}
    data["requirements"][0]["accepted"][0]["csv_row"] = 3
    errors = [i for i in validate(_registry_from(tmp_path, data), FAKE_ROWS) if i.severity == "ERROR"]
    assert any("not on CSV line 3" in e.message for e in errors)


def test_validator_flags_accepted_and_rejected(tmp_path):
    data = {
        "requirements": [_req("R1", ["Old A"], rejected=[{"name": "old a", "reason": "x"}])],
        "aliases": [],
    }
    errors = [i for i in validate(_registry_from(tmp_path, data), FAKE_ROWS) if i.severity == "ERROR"]
    assert any("both accepted and rejected" in e.message for e in errors)


def test_validator_warns_on_unresolved_and_unknown_name(tmp_path):
    data = {
        "requirements": [
            {"id": "R1", "program": "dsml", "label": "R1", "accepted": [], "rejected": [], "unresolved": "no 2.0 name"},
            _req("R2", ["Not In Csv"]),
        ],
        "aliases": [],
    }
    issues = validate(_registry_from(tmp_path, data), FAKE_ROWS)
    messages = [i.message for i in issues if i.severity == "WARNING"]
    assert any("unresolved" in m for m in messages)
    assert any("not in the mapping CSV" in m for m in messages)


# --- export check -----------------------------------------------------------

def _export(tmp_path, records, footer=True):
    cols = ["email", "program", "module_name", "module_status"]
    df = pd.DataFrame(records, columns=cols)
    if footer:
        df = pd.concat(
            [
                df,
                pd.DataFrame(
                    [["Total", None, None, None], [None, None, None, None],
                     ["Applied filters:\nemail is x", None, None, None]],
                    columns=cols,
                ),
            ]
        )
    path = tmp_path / "data.xlsx"
    df.to_excel(path, index=False)
    return str(path)


def test_export_without_capstone_warns(tmp_path, registry):
    path = _export(
        tmp_path,
        [["a@x.com", "Academy", "High Level Design", "completed"]],
    )
    issues = check_export(path, registry)
    assert any("no Backend Capstone rows" in i.message for i in issues)


def test_export_with_capstone_is_clean_and_footer_is_skipped(tmp_path, registry):
    path = _export(
        tmp_path,
        [
            ["a@x.com", "Academy", "High Level Design", "completed"],
            ["a@x.com", "Academy", "Backend Project", "locked"],
        ],
    )
    assert check_export(path, registry) == []


def test_export_missing_columns_is_an_error(tmp_path, registry):
    path = tmp_path / "bad.xlsx"
    pd.DataFrame({"email": ["a@x.com"]}).to_excel(path, index=False)
    issues = check_export(str(path), registry)
    assert [i.severity for i in issues] == ["ERROR"]


def test_export_unknown_status_warns(tmp_path, registry):
    path = _export(
        tmp_path,
        [["a@x.com", "DSML", "Cloud & Data Analytics on AWS", "enrolled"]],
    )
    assert any("unexpected module_status" in i.message for i in check_export(path, registry))
