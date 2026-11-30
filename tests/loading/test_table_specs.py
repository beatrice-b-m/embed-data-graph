"""C2: the shipped table specs are structurally consistent.

The specs were checked against the full-table constancy audit outside this
repository (a mapped level must be one the column is constant at). These tests
pin the structure that check relies on, without audit data.
"""

import inspect
import re

import pytest

from embed_data_graph import load_embed
from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS
from embed_data_graph.sources.embed.specs import (
    COLUMN_LEVELS,
    EMBED_TABLES,
    LEVEL_KEY_ROLES,
    TABLE_SPECS,
    ColumnRule,
    TableSpec,
)

SPECS = list(TABLE_SPECS.values())


def test_one_spec_per_load_embed_table():
    tables = [name for name, parameter in inspect.signature(load_embed).parameters.items()
              if parameter.default is None and name in DEFAULT_COLUMNS]
    assert set(EMBED_TABLES) == set(tables) == set(TABLE_SPECS) == set(DEFAULT_COLUMNS)
    assert all(TABLE_SPECS[name].table == name for name in TABLE_SPECS)


@pytest.mark.parametrize("spec", SPECS, ids=lambda spec: spec.table)
def test_key_columns_have_exact_rules_with_the_level_roles(spec):
    for level, columns in spec.keys.items():
        rules = [spec.rule_for(column) for column in columns]
        assert all(rule is not None and not rule.pattern for rule in rules), (level, columns)
        assert tuple(rule.role for rule in rules) == LEVEL_KEY_ROLES[level]


@pytest.mark.parametrize("spec", SPECS, ids=lambda spec: spec.table)
def test_every_mapped_level_is_reachable(spec):
    reachable = set(spec.reachable_levels)
    assert spec.default_level in reachable
    assert spec.fallback_level is None or spec.fallback_level in reachable
    assert {rule.level for rule in spec.rules} <= reachable
    assert reachable <= set(COLUMN_LEVELS)


@pytest.mark.parametrize("spec", SPECS, ids=lambda spec: spec.table)
def test_no_column_is_mapped_twice(spec):
    exact = [rule.column for rule in spec.rules if not rule.pattern]
    patterns = [rule for rule in spec.rules if rule.pattern]
    assert len(exact) == len(set(exact))
    for column in exact:
        assert not [rule.column for rule in patterns if rule.matches(column)], column


@pytest.mark.parametrize("spec", SPECS, ids=lambda spec: spec.table)
def test_spaces_follow_the_anonymized_suffix(spec):
    for rule in spec.rules:
        if not rule.pattern and re.search(r"(?i)_anon$", rule.column):
            assert rule.space == "anon", rule.column
        if rule.space == "orig":
            assert rule.role is None, rule.column


def test_decided_keys_and_levels():
    magview, registry = TABLE_SPECS["magview"], TABLE_SPECS["registry"]
    # D-b: pathology is one procedure x finding; per-target columns live there.
    assert magview.keys["pathology"] == (*magview.keys["procedure"], "acc_anon", "numfind")
    assert {magview.level_of(c) for c in ("technique", "biopsite", "loc", "bdistance", "path7")} == {"pathology"}
    assert (magview.default_level, magview.fallback_level) == ("finding", "exam")
    # D-a: tumor records are keyed by patient and tumor record number.
    assert registry.keys["registry"] == ("empi_anon", "TUMOR_RECORD_NUMBER")
    assert "cancer_outcome_registry_id" not in registry.key_columns
    assert registry.rule_for("cancer_outcome_registry_id").role == "registry_id"
    assert registry.level_of("VITAL_STATUS") == "patient"
    # D-e: site MRNs are original-space patient attributes, never keys.
    for mrn in ("cmrn", "ejcmrn", "euhmrn"):
        rule = magview.rule_for(mrn)
        assert (rule.level, rule.space, rule.role) == ("patient", "orig", None)
        assert mrn not in magview.key_columns


@pytest.mark.parametrize(("table", "column", "role"), [
    ("magview", "dt_final_anon", "date"),
    ("magview", "dt_rel_anon", "date"),
    ("magview", "PATIENT_BIRTH_DT_anon", "date"),
    ("magview", "menarcheage_anon", "age"),
    ("magview", "menopauseage_anon", "age"),
    ("magview", "pregnancyage_anon", "age"),
    ("registry", "RX_SUMM_DT_SURGERY_ANON", "date"),
    ("registry", "RX_SUMM_DATE_CHEMO_ANON", "date"),
])
def test_date_and_age_roles(table, column, role):
    assert TABLE_SPECS[table].rule_for(column).role == role


def test_missing_date_part_companions_are_not_dates():
    assert TABLE_SPECS["registry"].rule_for("RX_SUMM_DT_SURGERY_MISSING_DATE_PART") is None


def test_with_levels_is_a_validated_copy():
    magview = TABLE_SPECS["magview"]
    moved = magview.with_levels({"loc": "procedure", "brand_new": "exam"})
    assert (moved.level_of("loc"), moved.level_of("brand_new")) == ("procedure", "exam")
    assert magview.level_of("loc") == "pathology"
    assert moved.rule_for("pdate_anon") == magview.rule_for("pdate_anon")
    with pytest.raises(ValueError, match="registry"):
        magview.with_levels({"loc": "registry"})
    with pytest.raises(ValueError):
        magview.with_levels({"numfind": "exam"})
    with pytest.raises(ValueError, match="reversed"):
        magview.with_levels({"procedure": "loc"})
    with pytest.raises(ValueError, match="patient@exam"):
        magview.with_levels({"loc": "somewhere"})


def test_spec_construction_is_validated():
    with pytest.raises(ValueError):
        ColumnRule("x", "series")
    with pytest.raises(ValueError):
        TableSpec("images", "image", {"image": ("anon_dicom_path",)})
    with pytest.raises(ValueError):
        TableSpec("images", "exam", {"image": ("p",)}, (ColumnRule("p", "image", "path"),))
    with pytest.raises(ValueError):
        TableSpec("images", "image", {"image": ("p",)},
                  (ColumnRule("p", "image", "path"), ColumnRule("p", "image")))
