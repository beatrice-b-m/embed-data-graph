"""Opt-in raw source columns on grain tables: source_columns= (CORE2-9, TAB-6 reduced)."""

import json

import pandas as pd
import pytest

from embed_data_graph import load_embed

_IMAGE = {"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.2", "anon_dicom_path": "/d/c/P/S/SE/1.2.dcm", "KVP": "29",
          "PixelSpacing": "(0.1, 0.1)"}


def test_default_projection_has_no_raw_columns():
    graph = load_embed(images=[_IMAGE]).graph
    (row,) = graph.records("images")
    assert list(row) == list(graph.table_schema("images").columns)


def test_named_source_columns_are_appended_in_the_order_given():
    graph = load_embed(images=[_IMAGE]).graph
    (row,) = graph.records("images", source_columns=["KVP", "Missing", "PixelSpacing"])
    typed = list(graph.table_schema("images").columns)
    assert list(row) == [*typed, "src.KVP", "src.Missing", "src.PixelSpacing"]
    assert (row["src.KVP"], row["src.Missing"], row["src.PixelSpacing"]) == ("29", None, "(0.1, 0.1)")
    # The typed column is parsed; the raw one is the source text.
    assert row["pixel_spacing_row"] == 0.1


def test_true_adds_every_column_the_projected_entities_hold():
    graph = load_embed(images=[_IMAGE, {**_IMAGE, "SOPInstanceUID_anon": "1.3", "anon_dicom_path": "/d/c/P/S/SE/1.3.dcm", "KVP": None,
                                        "Exposure": "12"}]).graph
    rows = graph.records("images", source_columns=True)
    raw = [name for name in rows[0] if name.startswith("src.")]
    assert raw == [f"src.{column}" for column in dict.fromkeys(
        column for image in graph.images for column in image.source_values.to_dict())]
    assert all(list(row) == list(rows[0]) for row in rows)
    assert {row["src.Exposure"] for row in rows} == {"12", None}


def test_a_conflicted_raw_value_projects_as_conflict_json():
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "desc": "MG Left"},
                                {"empi_anon": "P", "acc_anon": "A", "numfind": "2", "desc": "MG Right"}]).graph
    (row,) = graph.records("exams", source_columns=["desc"])
    assert json.loads(row["src.desc"]) == {"conflict": ["MG Left", "MG Right"]}
    assert row["description"] is None


def test_spaces_choose_identifier_columns_like_source_values_to_dict():
    rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1"}]
    graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
    (default,) = graph.records("exams", source_columns=True)
    (both,) = graph.records("exams", source_columns=True, spaces=("anon", "orig"))
    assert "src.acc_anon" in default and "src.accession" not in default
    assert both["src.accession"] == "X1"
    exam = graph.exam("A1")
    assert {k[4:]: v for k, v in both.items() if k.startswith("src.")} == exam.source_values.to_dict(
        spaces=("anon", "orig"))


def test_tables_adds_raw_columns_to_grain_tables_only_and_matches_table():
    graph = load_embed(images=[_IMAGE]).graph
    frames = graph.tables(["images", "issues"], source_columns=["KVP"])
    assert list(frames["issues"].columns) == list(graph.table_schema("issues").columns)
    single = graph.table("images", source_columns=["KVP"])
    pd.testing.assert_frame_equal(frames["images"], single)
    assert single["src.KVP"].dtype == object and single["src.KVP"].tolist() == ["29"]


def test_empty_table_keeps_named_raw_columns():
    graph = load_embed(images=[_IMAGE]).graph
    frame = graph.table("rois", source_columns=["ROI_coords"])
    assert list(frame.columns)[-1] == "src.ROI_coords" and frame.empty


def test_selections_project_raw_columns_of_their_members():
    graph = load_embed(images=[_IMAGE]).graph
    part = graph.select(level="patient", predicate=lambda p: True)
    assert part.records("images", source_columns=True) == graph.records("images", source_columns=True)
    assert part.table("images", source_columns=["KVP"])["src.KVP"].tolist() == ["29"]


@pytest.mark.parametrize("call, error", [
    (lambda g: g.records("issues", source_columns=True), ValueError),
    (lambda g: g.records("images", spaces=("anon",)), ValueError),
    (lambda g: g.records("images", source_columns="KVP"), TypeError),
    (lambda g: g.records("images", source_columns=True, spaces="orig"), TypeError),
    (lambda g: g.records("images", source_columns=True, spaces=("phi",)), ValueError),
    (lambda g: g.table("values", source_columns=["KVP"]), ValueError),
])
def test_invalid_source_column_requests_raise(call, error):
    with pytest.raises(error):
        call(load_embed(images=[_IMAGE]).graph)
