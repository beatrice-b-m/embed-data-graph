"""C2: the public column resolver and columns=/levels= validation."""

import pytest

from embed_data_graph import load_embed
from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS, ResolvedTable, resolve_columns
from embed_data_graph.sources.embed.specs import TABLE_SPECS


def test_defaults_and_partial_overrides():
    resolved = resolve_columns({"findings": {"laterality": "breast", "depth": None}})
    assert list(resolved) == list(DEFAULT_COLUMNS)
    assert all(isinstance(table, ResolvedTable) for table in resolved.values())
    findings = resolved["findings"]
    assert (findings.table, findings["laterality"], findings["depth"]) == ("findings", "breast", None)
    assert dict(resolve_columns()["findings"]) == dict(DEFAULT_COLUMNS["findings"])
    assert findings.spec is TABLE_SPECS["findings"]


def test_resolved_tables_are_read_only_and_reusable_as_columns():
    resolved = resolve_columns({"patients": {"patient_id": "mrn"}})
    with pytest.raises(TypeError):
        resolved["patients"]["patient_id"] = "other"  # type: ignore[index]
    report = load_embed(patients=[{"mrn": "P1"}], columns=resolved)
    assert report.graph.patient("P1") is not None


def test_levels_apply_per_call():
    moved = resolve_columns(levels={"magview": {"loc": "procedure"}})["magview"]
    assert moved.level_of("loc") == "procedure"
    assert resolve_columns()["magview"].level_of("loc") == "pathology"
    assert TABLE_SPECS["magview"].level_of("loc") == "pathology"


@pytest.mark.parametrize("columns", [
    {"patients": {"empi_anon": "patient_id"}},
    {"findings": {"numfind": "finding_number", "laterality": "side"}},
])
def test_reversed_columns_map_is_named(columns):
    with pytest.raises(ValueError, match="reversed"):
        resolve_columns(columns)
    with pytest.raises(ValueError, match="reversed"):
        load_embed(patients=[], columns=columns)


@pytest.mark.parametrize(("levels", "error"), [
    ({"magview": {"finding": "side"}}, ValueError),
    ({"images": {"StudyID": "procedure"}}, ValueError),
    ({"imgs": {"StudyID": "exam"}}, ValueError),
    ({"images": {"StudyID": "series"}}, ValueError),
    ({"magview": {"acc_anon": "patient"}}, ValueError),
    ({"images": ["StudyID"]}, TypeError),
    (["images"], TypeError),
])
def test_invalid_levels_raise(levels, error):
    with pytest.raises(error):
        resolve_columns(levels=levels)


def test_unreachable_level_names_the_missing_key_roles():
    with pytest.raises(ValueError) as caught:
        resolve_columns(levels={"images": {"StudyID": "procedure"}})
    message = str(caught.value)
    assert all(role in message for role in ("procedure_type", "laterality"))


def test_unknown_names_still_list_choices():
    with pytest.raises(ValueError, match="valid tables"):
        resolve_columns({"exam": {}})
    with pytest.raises(ValueError, match="valid names"):
        resolve_columns({"exams": {"no_such_field": "x"}})
    with pytest.raises(ValueError, match="cannot be unbound"):
        resolve_columns({"exams": {"accession": None}})


def test_roi_key_is_not_a_bindable_column():
    # EMBED has no ROI identifier: a loaded ROI is keyed by its collection
    # position, so a roi_key binding would be silently ignored.
    with pytest.raises(ValueError):
        resolve_columns({"rois": {"roi_key": "my_key"}})
    with pytest.raises(ValueError):
        load_embed(rois=[], columns={"rois": {"roi_key": "my_key"}})
