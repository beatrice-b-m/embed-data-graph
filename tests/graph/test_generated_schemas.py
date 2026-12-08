"""Grain schemas are generated from the typed views, so they cannot drift (CORE2-9)."""

import pytest

from embed_data_graph import load_embed
from embed_data_graph.core import tabular
from embed_data_graph.core.parsers import PIXEL_SPACING, Parser
from embed_data_graph.sources.embed.views import VIEWS, View

_TABLES = {"exam": "exams", "image": "images"}


@pytest.mark.parametrize("kind", sorted(VIEWS))
def test_every_view_projects_a_column_of_its_parsers_type(kind):
    columns = tabular.table_schema(_TABLES[kind]).columns
    for view in VIEWS[kind]:
        parser = view.parser
        if parser.name.startswith("code:"):
            assert columns[view.attribute] == columns[view.attribute + "_meaning"] == "string"
        elif parser is PIXEL_SPACING:
            assert columns[view.attribute + "_row"] == columns[view.attribute + "_column"] == "number"
        else:
            assert columns[view.attribute] == parser.logical_type, view.attribute


def test_a_view_no_table_places_is_appended(monkeypatch):
    import embed_data_graph.sources.embed.views as views

    extra = View("dicom_extra", "dicom_image_type", Parser("demo", str, "integer"))
    monkeypatch.setattr(views, "VIEWS", {**views.VIEWS, "image": (*views.VIEWS["image"], extra)})
    tabular._grain_columns.cache_clear()
    try:
        assert list(tabular.table_schema("images").columns.items())[-1] == ("dicom_extra", "integer")
    finally:
        tabular._grain_columns.cache_clear()


def test_a_scalar_view_without_a_projection_shape_is_rejected(monkeypatch):
    import embed_data_graph.sources.embed.views as views

    odd = View("odd", "dicom_image_type", Parser("odd", str))
    monkeypatch.setattr(views, "VIEWS", {**views.VIEWS, "image": (*views.VIEWS["image"], odd)})
    tabular._grain_columns.cache_clear()
    try:
        with pytest.raises(TypeError, match="no projection shape"):
            tabular.table_schema("images")
    finally:
        tabular._grain_columns.cache_clear()


def test_view_columns_project_the_typed_attribute():
    graph = load_embed(images=[{"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.2", "anon_dicom_path": "/d/c/P/S/SE/1.2.dcm",
                                "ImageType": "ORIGINAL\\PRIMARY", "PixelSpacing": "(0.1, 0.2)"}]).graph
    (row,) = graph.records("images")
    (image,) = graph.images
    assert row["dicom_image_type"] == image.dicom_image_type is not None
    assert (row["pixel_spacing_row"], row["pixel_spacing_column"]) == image.pixel_spacing == (0.1, 0.2)


def test_view_derived_image_columns_project_the_image_properties():
    graph = load_embed(images=[
        {"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.3", "anon_dicom_path": "/d/c/P/S/SE/1.3.dcm", "FinalImageType": "3D",
         "Manufacturer": "HOLOGIC, Inc.", "SeriesDescription": "R MLO Tomosynthesis Projection",
         "ViewPosition": "SPOT CC"},
        {"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.4", "anon_dicom_path": "/d/c/P/S/SE/1.4.dcm", "FinalImageType": "2D",
         "SeriesDescription": "L CC"},
    ]).graph
    rows = {row["image_id"]: row for row in graph.records("images")}
    for image in graph.images:
        row = rows[image.image_id]
        assert row["dbt_form"] == (None if image.dbt_form is None else image.dbt_form.value)
        assert row["view_modification"] == image.view_modification.value
        assert row["recovered_laterality"] == image.recovered_laterality.value
        assert row["recovered_view_position"] == image.recovered_view_position.value
    assert {row["dbt_form"] for row in rows.values()} == {"PROJECTION", None}
    assert {row["recovered_laterality"] for row in rows.values()} == {"R", "L"}
