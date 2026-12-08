"""C10: image alignment through mammo-aligner, and realigned images and ROIs."""

from __future__ import annotations

import pickle

import numpy as np
import pytest
from mammo_aligner import Alignment, Edge

from embed_data_graph import (
    AlignmentUnknownError,
    DatasetGraph,
    MammogramImage,
    RealignedImage,
    RegionOfInterest,
    load_embed,
)
from embed_data_graph.core.source_store import Conflict, LayoutPool, Provenance, Segment, put_segment

REFERENCE = Alignment(Edge.LEFT, Edge.TOP)


def with_source(image: MammogramImage, **columns: object) -> MammogramImage:
    """Store ``columns`` as raw image-table source values, as the loader does."""

    layout = LayoutPool().layout([(name, None) for name in columns])
    segment = Segment(Provenance("images", "v1c", "test", 1), layout, tuple(columns.values()))
    object.__setattr__(image, "_source_segments", put_segment(image._source_segments, segment))
    return image


# -- image.alignment -----------------------------------------------------------


@pytest.mark.parametrize(
    ("orientation", "laterality", "expected"),
    [
        ("('P', 'L')", "L", Alignment(Edge.RIGHT, Edge.BOTTOM)),
        ("('A', 'R')", "R", Alignment(Edge.LEFT, Edge.BOTTOM)),
        ("('A', 'FL')", "L", Alignment(Edge.LEFT, Edge.TOP)),
        ("('P', 'H')", "R", Alignment(Edge.RIGHT, Edge.BOTTOM)),
    ],
)
def test_tuple_text_patient_orientation_from_source_values(orientation, laterality, expected):
    image = with_source(MammogramImage("I", laterality=laterality), PatientOrientation=orientation)
    assert image.alignment == expected


def test_typed_patient_orientation_counts_and_wins_over_the_raw_column():
    image = with_source(MammogramImage("I", laterality="L", patient_orientation="('A', 'R')"),
                        PatientOrientation="('P', 'L')")
    assert image.alignment == Alignment(Edge.LEFT, Edge.TOP)


def test_orientation_comes_before_fov():
    fov = {"FieldOfViewRotation": 180.0, "FieldOfViewHorizontalFlip": "YES"}
    image = with_source(MammogramImage("I", laterality="L", source_view_position="CC",
                                       manufacturer="HOLOGIC, Inc."), PatientOrientation="('A', 'R')", **fov)
    assert image.alignment == Alignment(Edge.LEFT, Edge.TOP)
    fov_only = with_source(MammogramImage("J", laterality="L", source_view_position="CC",
                                          manufacturer="HOLOGIC, Inc."), **fov)
    assert fov_only.alignment == Alignment(Edge.RIGHT, Edge.TOP)


def test_image_orientation_patient_is_the_last_fallback():
    image = with_source(MammogramImage("I", laterality="R"), ImageOrientationPatient="(0, 1, 0, 0, 0, -1)")
    assert image.alignment == Alignment(Edge.RIGHT, Edge.TOP)


def test_raw_laterality_columns_are_a_fallback_for_unknown_laterality():
    image = with_source(MammogramImage("I"), PatientOrientation="('A', 'L')", ImageLaterality="L")
    assert image.alignment == Alignment(Edge.LEFT, Edge.BOTTOM)


@pytest.mark.parametrize(
    ("image", "missing"),
    [
        (MammogramImage("ge-pristina", laterality="L", modality="3D", source_view_position="CC",
                        manufacturer="GE HEALTHCARE"),
         ("PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "ImageOrientationPatient")),
        (MammogramImage("fuji", laterality="R", source_view_position="MLO", manufacturer="FUJIFILM Corporation"),
         ("PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "ImageOrientationPatient")),
        (MammogramImage("siemens-slice", modality="3D", manufacturer="SIEMENS"),
         ("PatientOrientation", "ImageLateralityFinal", "ViewPosition", "FieldOfViewRotation",
          "FieldOfViewHorizontalFlip", "ImageOrientationPatient")),
    ],
)
def test_unknown_alignment_reads_without_error_and_realigned_names_missing_inputs(image, missing):
    assert image.alignment is not None and not image.alignment.is_known
    with pytest.raises(AlignmentUnknownError) as raised:
        image.realigned()
    assert raised.value.missing == missing
    assert raised.value.image_id == image.image_id
    assert all(name in str(raised.value) for name in missing)


def test_present_inputs_that_do_not_determine_an_alignment():
    image = with_source(MammogramImage("I", laterality="L", source_view_position="CC", manufacturer="HOLOGIC"),
                        FieldOfViewRotation=270.0, FieldOfViewHorizontalFlip="NO")
    with pytest.raises(AlignmentUnknownError) as raised:
        image.realigned()
    assert raised.value.missing == ("PatientOrientation", "ImageOrientationPatient")


def test_conflicting_source_values_count_as_missing_and_are_named():
    image = with_source(MammogramImage("I", laterality="L"), PatientOrientation=Conflict(("('P', 'L')", "('A', 'R')")))
    assert not image.alignment.is_known
    with pytest.raises(AlignmentUnknownError) as raised:
        image.realigned()
    assert raised.value.conflicting == ("PatientOrientation",)
    assert "PatientOrientation" not in raised.value.missing


def test_mr_images_have_no_alignment():
    image = with_source(MammogramImage("I", laterality="L", source_modality="MR"), PatientOrientation="('P', 'L')")
    assert image.alignment is None
    with pytest.raises(AlignmentUnknownError, match="MR") as raised:
        image.realigned()
    assert raised.value.missing == ()


def test_alignment_unknown_error_is_a_value_error_and_pickles():
    error = AlignmentUnknownError("I", ("PatientOrientation",), ("Manufacturer",), "why")
    assert isinstance(error, ValueError)
    again = pickle.loads(pickle.dumps(error))
    assert (again.image_id, again.missing, again.conflicting, again.reason, str(again)) == (
        "I", ("PatientOrientation",), ("Manufacturer",), "why", str(error))


# -- image.realigned -----------------------------------------------------------


def chest_wall_top_image(graph: DatasetGraph) -> MammogramImage:
    """A left image with the chest wall at the top and lateral at the right (a quarter turn)."""

    return graph.register(MammogramImage("I", laterality="L", patient_orientation=("L", "A"), height=4, width=6))


def test_realigned_without_pixels_transposes_shape_and_spacing():
    image = chest_wall_top_image(DatasetGraph())
    assert image.alignment == Alignment(Edge.TOP, Edge.RIGHT)
    image.update(pixel_spacing=(0.07, 0.05))
    view = image.realigned()
    assert isinstance(view, RealignedImage)
    assert view.transform == (True, False, True)
    assert view.shape == (6, 4)
    assert view.pixel_spacing == (0.05, 0.07)
    assert view.pixels is None
    assert view.alignment == REFERENCE
    assert view.coordinate_frame_id == "alignment:left,top"
    assert view.image is image


def test_realigned_spacing_prefers_pixel_spacing_then_imager_spacing():
    image = chest_wall_top_image(DatasetGraph())
    assert image.realigned().pixel_spacing is None
    image.update(imager_pixel_spacing=(0.1, 0.2))
    assert image.realigned().pixel_spacing == (0.2, 0.1)
    image.update(pixel_spacing=(0.07, 0.05))
    assert image.realigned().pixel_spacing == (0.05, 0.07)


def test_realigned_pixels_and_rois_agree():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    roi = image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0", source_coordinates=(1, 2, 2, 4),
                                         source_coordinate_convention="inclusive_maxima"))
    pixels = np.zeros((4, 6), dtype=int)
    pixels[1:3, 2:5] = 1
    view = image.realigned(pixels)
    assert view.pixels.shape == (6, 4)
    (moved,) = view.rois
    y0, x0, y1, x1 = (int(v) for v in moved.coordinates)
    assert view.pixels[y0:y1, x0:x1].all() and view.pixels.sum() == (y1 - y0) * (x1 - x0)
    assert moved.coordinate_frame_id == "alignment:left,top"
    assert moved.graph is None and moved.roi_key == "0"
    assert moved.source_coordinates == (1.0, 2.0, 2.0, 4.0)
    assert roi.coordinates == (1.0, 2.0, 3.0, 5.0) and roi.coordinate_frame_id is None
    assert graph.rois == (roi,)


def test_realigned_handles_dbt_volumes_and_fractional_boxes():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    image.add_roi(RegionOfInterest((0.5, 0.0, 4.0, 6.0), "I", "0"))
    view = image.realigned(np.zeros((3, 4, 6)))
    assert view.pixels.shape == (3, 6, 4)
    assert view.rois[0].coordinates == (0.0, 0.5, 6.0, 4.0)


def test_realigning_back_restores_the_stored_frame():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0"))
    moved = image.realigned().rois[0]
    back = REFERENCE.realign_box(moved.coordinates, size=(6, 4), half_open=True, target=image.alignment)
    assert back == (1.0, 2.0, 3.0, 5.0)


def test_realigned_into_a_custom_target():
    image = chest_wall_top_image(DatasetGraph())
    view = image.realigned(target=Alignment(Edge.RIGHT, Edge.BOTTOM))
    assert view.coordinate_frame_id == "alignment:right,bottom"
    assert view.alignment == Alignment(Edge.RIGHT, Edge.BOTTOM)
    with pytest.raises(ValueError, match="unknown alignment"):
        image.realigned(target=Alignment.unknown())


def test_realigned_reference_image_is_identity():
    graph = DatasetGraph()
    image = graph.register(MammogramImage("I", laterality="L", patient_orientation=("A", "R"), height=4, width=6))
    image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0"))
    view = image.realigned()
    assert view.transform == (False, False, False)
    assert view.rois[0].coordinates == (1.0, 2.0, 3.0, 5.0)


def test_pixels_supply_the_shape_when_the_image_has_none():
    graph = DatasetGraph()
    image = graph.register(MammogramImage("I", laterality="L", patient_orientation=("L", "A")))
    image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0"))
    with pytest.raises(ValueError, match="height and width"):
        image.realigned()
    view = image.realigned(np.zeros((4, 6)))
    assert view.shape == (6, 4) and len(view.rois) == 1
    assert MammogramImage("J", laterality="L", patient_orientation=("L", "A")).realigned().shape is None


def test_pixels_must_match_the_stored_shape():
    image = chest_wall_top_image(DatasetGraph())
    with pytest.raises(ValueError, match="pixels have shape"):
        image.realigned(np.zeros((6, 4)))


def test_out_of_bounds_rois_are_clipped_by_default_and_listed():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)  # 4 x 6, transposed into 6 x 4
    inside = image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "inside"))
    wide = image.add_roi(RegionOfInterest((-1, 2, 3, 9), "I", "wide", source_coordinates=(-1, 2, 2, 8),
                                          source_coordinate_convention="inclusive_maxima"))
    view = image.realigned()
    assert view.clipped_rois == ("wide",)
    clamped = RegionOfInterest((0, 2, 3, 6), "I", "same")
    graph.register(clamped)
    assert view.rois[1].coordinates == clamped.realigned().coordinates
    assert wide.coordinates == (-1.0, 2.0, 3.0, 9.0)
    assert wide.source_coordinates == (-1.0, 2.0, 2.0, 8.0)
    assert view.rois[1].source_coordinates == (-1.0, 2.0, 2.0, 8.0)
    assert (inside.in_bounds, wide.in_bounds, clamped.in_bounds) == (True, False, True)
    assert view.rois[1].in_bounds is None


def test_out_of_bounds_raise_mode_names_the_roi():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    roi = image.add_roi(RegionOfInterest((1, 2, 3, 9), "I", "wide"))
    with pytest.raises(ValueError, match="'wide'"):
        image.realigned(out_of_bounds="raise")
    with pytest.raises(ValueError, match="'wide'"):
        roi.realigned(out_of_bounds="raise")
    assert roi.coordinates == (1.0, 2.0, 3.0, 9.0)
    with pytest.raises(ValueError, match="out_of_bounds"):
        image.realigned(out_of_bounds="drop")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="out_of_bounds"):
        roi.realigned(out_of_bounds="drop")  # type: ignore[arg-type]


def test_a_box_wholly_outside_clamps_to_zero_area_on_the_nearest_edge():
    graph = DatasetGraph()
    image = graph.register(MammogramImage("I", laterality="L", patient_orientation=("A", "R"), height=4, width=6))
    far = image.add_roi(RegionOfInterest((10, 8, 12, 9), "I", "far"))
    view = image.realigned()
    assert view.clipped_rois == ("far",)
    assert view.rois[0].coordinates == (4.0, 6.0, 4.0, 6.0) and view.rois[0].area == 0
    assert far.realigned().coordinates == (4.0, 6.0, 4.0, 6.0)
    assert far.coordinates == (10.0, 8.0, 12.0, 9.0) and far.in_bounds is False


def test_inverted_boxes_raise_in_both_modes():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    image.add_roi(RegionOfInterest((3, 2, 1, 5), "I", "inverted"))
    for mode in ("clip", "raise"):
        with pytest.raises(ValueError, match="'inverted'"):
            image.realigned(out_of_bounds=mode)  # type: ignore[arg-type]


def test_foreign_frame_rois_are_named():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0", coordinate_frame_id="alignment:left,top"))
    with pytest.raises(ValueError, match="frame"):
        image.realigned()


def test_in_bounds_is_none_without_an_image_shape():
    assert RegionOfInterest((1, 2, 3, 5), "I", "0").in_bounds is None
    graph = DatasetGraph()
    image = graph.register(MammogramImage("I"))
    assert image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0")).in_bounds is None


# -- roi.realigned ---------------------------------------------------------------


def test_roi_realigned_matches_the_image_view():
    graph = DatasetGraph()
    image = chest_wall_top_image(graph)
    roi = image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0"))
    moved = roi.realigned()
    assert moved.coordinates == image.realigned().rois[0].coordinates
    assert moved.coordinate_frame_id == "alignment:left,top"
    assert type(moved) is RegionOfInterest and moved.graph is None
    assert roi.coordinates == (1.0, 2.0, 3.0, 5.0)
    assert roi.realigned(Alignment(Edge.TOP, Edge.RIGHT)).coordinates == roi.coordinates


def test_roi_realigned_needs_a_registered_image_with_a_known_alignment_and_shape():
    with pytest.raises(ValueError, match="needs its image"):
        RegionOfInterest((1, 2, 3, 5), "I", "0").realigned()
    graph = DatasetGraph()
    image = graph.register(MammogramImage("I", laterality="L"))
    roi = image.add_roi(RegionOfInterest((1, 2, 3, 5), "I", "0"))
    with pytest.raises(AlignmentUnknownError):
        roi.realigned()
    image.update(patient_orientation=("L", "A"))
    with pytest.raises(ValueError, match="height and width"):
        roi.realigned()


# -- loading ---------------------------------------------------------------------


def test_loaded_tuple_text_orientation_gives_an_alignment():
    row = {"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/x/P/st/se/1.2.3.dcm",
           "ImageLateralityFinal": "L", "ViewPosition": "MLO", "Manufacturer": "HOLOGIC, Inc.",
           "PatientOrientation": "('P', 'L')", "FieldOfViewRotation": 0.0, "FieldOfViewHorizontalFlip": "NO",
           "Rows": 4, "Columns": 6}
    image = load_embed(images=[row]).graph.images[0]
    assert image.alignment == Alignment(Edge.RIGHT, Edge.BOTTOM)


# -- projection ------------------------------------------------------------------


def test_images_table_projects_the_alignment_edges():
    graph = DatasetGraph()
    graph.register(MammogramImage("known", laterality="L", patient_orientation="('P', 'L')"))
    graph.register(MammogramImage("unknown", laterality="L"))
    graph.register(with_source(MammogramImage("mr", source_modality="MR"), PatientOrientation="('P', 'L')"))
    rows = {row["image_id"]: row for row in graph.records("images")}
    columns = list(rows["known"])
    assert columns[columns.index("alignment_chest_wall") + 1] == "alignment_superior"
    assert (rows["known"]["alignment_chest_wall"], rows["known"]["alignment_superior"]) == ("right", "bottom")
    assert (rows["unknown"]["alignment_chest_wall"], rows["unknown"]["alignment_superior"]) == ("unknown", "unknown")
    assert (rows["mr"]["alignment_chest_wall"], rows["mr"]["alignment_superior"]) == (None, None)


def test_images_table_splits_each_spacing_into_row_and_column():
    graph = DatasetGraph()
    graph.register(MammogramImage("I", imager_pixel_spacing=(0.1, 0.2), breast_implant_present=True))
    (row,) = graph.records("images")
    assert (row["imager_pixel_spacing_row"], row["imager_pixel_spacing_column"]) == (0.1, 0.2)
    assert (row["pixel_spacing_row"], row["pixel_spacing_column"], row["breast_implant_present"]) == (None, None, True)
    schema = graph.table_schema("images").columns
    assert (schema["pixel_spacing_row"], schema["series_number"], schema["breast_implant_present"]) == (
        "number", "integer", "boolean")
