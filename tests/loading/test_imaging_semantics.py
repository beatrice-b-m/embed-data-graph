"""EMBED image-metadata semantics honoured by the loader."""

import numpy as np
import pytest

from embed_data_graph import DbtForm, ImageModality, load_embed, validate


def image_row(**fields):
    row = {
        "SOPInstanceUID_anon": "U1", "anon_dicom_path": "cohort1/P1/S1/SE1/U1.dcm",
        "acc_anon": "A1",
        "empi_anon": "P1",
        "ImageLateralityFinal": "L",
        "ImagesInAcquisition": 60,
    }
    row.update(fields)
    return row


def test_images_in_acquisition_is_the_frame_count_of_a_dbt_image():
    # #61: the V1c frame count of a DBT image is ImagesInAcquisition.
    report = load_embed(images=[image_row(FinalImageType="3D")])
    (image,) = report.graph.images
    assert image.modality is ImageModality.DBT
    assert (image.frame_count, image.images_in_acquisition) == (60, 60)
    assert not [issue for issue in report.issues if issue.code == "unknown_frame_count"]


def test_images_in_acquisition_is_not_a_frame_count_for_2d_images():
    (image,) = load_embed(images=[image_row(FinalImageType="2D")]).graph.images
    assert image.modality is ImageModality.FFDM
    assert (image.frame_count, image.images_in_acquisition) == (None, 60)


@pytest.mark.parametrize("fields, reason", [
    ({"ImagesInAcquisition": 1, "Manufacturer": "GE MEDICAL SYSTEMS"}, "images_in_acquisition_one"),
    ({"Manufacturer": "Siemens Healthineers"}, "per_slice_files"),
])
def test_dbt_layouts_without_a_file_frame_count_stay_unknown_and_are_reported(fields, reason):
    report = load_embed(images=[image_row(FinalImageType="3D", **fields)])
    (image,) = report.graph.images
    assert image.frame_count is None
    (found,) = [issue for issue in report.issues if issue.code == "unknown_frame_count"]
    assert (found.severity.value, found.context["reason"]) == ("info", reason)


def test_dbt_frame_count_enables_the_roi_frame_range_check():
    graph = load_embed(images=[image_row(FinalImageType="3D", Rows=100, Columns=100,
                                         ROI_coords="[(1, 2, 10, 20)]", ROI_frames="[[59, 60]]")]).graph
    (bounds,) = [issue for issue in validate(graph).issues if issue.code == "roi_frame_bounds"]
    assert bounds.context["frame"] == 60


def test_number_of_frames_is_the_frame_count():
    (image,) = load_embed(images=[image_row(FinalImageType="3D", NumberOfFrames="70.0")]).graph.images
    assert (image.frame_count, image.images_in_acquisition) == (70, 60)


def test_pixel_dimensions_and_frames_load_as_integers():
    graph = load_embed(
        images=[image_row(FinalImageType="3D", Rows="3328", Columns=2560.0, NumberOfFrames="60")]
    ).graph

    (image,) = graph.images
    assert (image.height, image.width, image.frame_count) == (3328, 2560, 60)
    assert all(type(value) is int for value in (image.height, image.width, image.frame_count))


def test_fractional_dimension_is_reported_not_truncated():
    report = load_embed(images=[image_row(Rows=10.5)])

    assert report.graph.images[0].height is None
    (parse,) = [issue for issue in report.issues if issue.code == "value_parse"]
    assert (parse.context["field"], parse.context["parser"], parse.context["value"]) == ("height", "whole_number", 10.5)


def loaded(**fields):
    (image,) = load_embed(images=[image_row(**fields)]).graph.images
    return image


def test_manufacturer_series_description_and_image_type_load_as_recorded():
    image = loaded(Manufacturer=" HOLOGIC, Inc. ", SeriesDescription="L CC Tomosynthesis Projection",
                   ImageType="ORIGINAL\\PRIMARY\\TOMO_PROJ", FinalImageType="3D")

    assert image.manufacturer == "HOLOGIC, Inc."
    assert image.series_description == "L CC Tomosynthesis Projection"
    assert image.dicom_image_type == "ORIGINAL\\PRIMARY\\TOMO_PROJ"


def test_dbt_projections_and_reconstructions_can_be_told_apart():
    projection = loaded(FinalImageType="3D", Manufacturer="HOLOGIC", SeriesDescription="R MLO Tomosynthesis Projection")
    reconstruction = loaded(FinalImageType="3D", Manufacturer="HOLOGIC", SeriesDescription="R MLO Tomosynthesis Reconstruction")
    unknown = loaded(FinalImageType="3D", Manufacturer="GE MEDICAL SYSTEMS", SeriesDescription="RMLO", ImageType="ORIGINAL\\PRIMARY")
    flat = loaded(FinalImageType="2D", SeriesDescription="L CC")

    untagged = loaded(FinalImageType="3D", Manufacturer="HOLOGIC, Inc.", SeriesDescription="L MLO Breast Tomosynthesis Image")

    assert [image.dbt_form.value for image in (projection, reconstruction, unknown)] == ["PROJECTION", "RECONSTRUCTION", "UNKNOWN"]
    assert untagged.dbt_form is DbtForm.RECONSTRUCTION
    assert unknown.manufacturer == "GE MEDICAL SYSTEMS"
    assert flat.dbt_form is None


def test_spot_and_magnification_views_are_not_standard_views():
    standard = loaded(ViewPosition=" cc ")
    spot = loaded(ViewPosition="CC", spot_mag=1.0)
    modifier = loaded(ViewPosition="MLO", **{"0_ViewCodeSequence_0_ViewModifierCodeSequence_CodeMeaning": "magnification"})
    worded = loaded(ViewPosition="SPOT CC")

    assert standard.view_position.value == "CC" and standard.source_view_position == "CC"
    assert standard.view_modification.value == "STANDARD"
    assert [image.view_modification.value for image in (spot, modifier, worded)] == ["MODIFIED"] * 3
    assert worded.view_position.value == "CC" and spot.spot_magnification is True


def test_a_missing_spot_flag_is_not_a_negative_determination():
    image = loaded(ViewPosition="CC", spot_mag=None)

    assert image.spot_magnification is None


def test_an_unparseable_spot_flag_is_reported():
    report = load_embed(images=[image_row(spot_mag="yes")])

    assert report.graph.images[0].spot_magnification is None
    (parse,) = [issue for issue in report.issues if issue.code == "value_parse"]
    assert parse.context["field"] == "spot_magnification" and parse.severity.value == "warning"


def test_series_description_recovers_missing_side_and_view_without_overriding_tags():
    missing = loaded(ImageLateralityFinal=None, ViewPosition=None, SeriesDescription="R MLO")
    populated = loaded(ImageLateralityFinal="L", ViewPosition="CC", SeriesDescription="R MLO")
    unparseable = loaded(ImageLateralityFinal=None, ViewPosition=None, SeriesDescription="Tomosynthesis")

    assert (missing.laterality.value, missing.view_position.value) == ("UNKNOWN", "UNKNOWN")
    assert (missing.recovered_laterality.value, missing.recovered_view_position.value) == ("R", "MLO")
    assert (populated.recovered_laterality.value, populated.recovered_view_position.value) == ("L", "CC")
    assert (unparseable.recovered_laterality.value, unparseable.recovered_view_position.value) == ("UNKNOWN", "UNKNOWN")


@pytest.mark.parametrize("view, final_type", [("XCCM", "ROI_SSC"), ("SPECIMEN", "other"), ("AT", "ROI_SS")])
def test_codes_outside_the_enums_keep_their_raw_code_without_parse_issues(view, final_type):
    """S3-002/S3-003: lenient ViewPosition and FinalImageType."""

    report = load_embed(images=[image_row(ViewPosition=view, FinalImageType=final_type, ImageLateralityFinal="U")])
    (image,) = report.graph.images
    assert image.view_position.value == "UNKNOWN" and image.source_view_position == view
    assert image.derived_image_type == final_type and image.laterality.value == "UNKNOWN"
    assert "value_parse" not in {issue.code for issue in report.issues}


def test_c8_dicom_fields_load_typed_from_their_observed_forms():
    graph = load_embed(images=[image_row(
        FinalImageType="2D", PixelSpacing='("0.07", "0.065")', ImagerPixelSpacing="('0.1', '0.1')",
        BreastImplantPresent="NO", BitsStored="12.0", SeriesNumber="999999999.0", InstanceNumber=31.0,
        BodyPartThickness="-0.0", CompressionForce="101.5", SliceThickness="1.0", SpacingBetweenSlices=1,
    )]).graph

    (image,) = graph.images
    assert (image.pixel_spacing, image.imager_pixel_spacing) == ((0.07, 0.065), (0.1, 0.1))
    assert image.breast_implant_present is False
    assert (image.bits_stored, image.series_number, image.instance_number) == (12, 999999999, 31)
    assert (image.body_part_thickness, image.compression_force) == (0, 101.5)
    assert (image.slice_thickness, image.spacing_between_slices) == (1, 1)
    assert image.images_in_acquisition == 60
    assert image.source_values.raw("PixelSpacing") == '("0.07", "0.065")'


def test_absent_dicom_fields_stay_none_and_a_missing_implant_flag_is_not_false():
    (image,) = load_embed(images=[image_row(BreastImplantPresent=None)]).graph.images
    assert image.breast_implant_present is None
    assert (image.pixel_spacing, image.imager_pixel_spacing, image.series_number) == (None, None, None)


@pytest.mark.parametrize("column, raw", [("PixelSpacing", "0.07"), ("BreastImplantPresent", "UNKNOWN"),
                                         ("SeriesNumber", "1.5"), ("BodyPartThickness", "thick")])
def test_unreadable_c8_values_are_value_parse_not_silent_none(column, raw):
    report = load_embed(images=[image_row(**{column: raw})])
    (parse,) = [issue for issue in report.issues if issue.code == "value_parse"]
    assert (parse.context["column"], parse.context["value"]) == (column, raw)


def test_quote_styles_of_one_spacing_from_two_releases_agree():
    report = load_embed(images=[image_row(PixelSpacing='("0.07", "0.07")'),
                                image_row(PixelSpacing=("0.07", "0.07"))])
    assert report.graph.images[0].pixel_spacing == (0.07, 0.07)
    assert not [issue for issue in report.issues if issue.code in {"value_parse", "conflicting_value"}]


@pytest.mark.parametrize("raw", [
    "ORIGINAL\\PRIMARY\\TOMO_PROJ",
    " ORIGINAL\\PRIMARY\\TOMO_PROJ ",
    ["ORIGINAL", "PRIMARY", "TOMO_PROJ"],
    ("ORIGINAL", " PRIMARY", "TOMO_PROJ"),
    np.array(["ORIGINAL", "PRIMARY", "TOMO_PROJ"]),
])
def test_image_type_is_backslash_text_for_every_input_format(raw):
    # #64: a sequence ImageType used to load as its Python repr.
    image = loaded(ImageType=raw, FinalImageType="3D")
    assert image.dicom_image_type == "ORIGINAL\\PRIMARY\\TOMO_PROJ"
    assert image.image_type_values == ("ORIGINAL", "PRIMARY", "TOMO_PROJ")
    assert image.dbt_form is DbtForm.PROJECTION


def test_image_type_spellings_of_one_value_do_not_conflict():
    report = load_embed(images=[image_row(ImageType=["ORIGINAL", "PRIMARY"]),
                                image_row(ImageType="ORIGINAL\\PRIMARY")])
    assert report.graph.images[0].dicom_image_type == "ORIGINAL\\PRIMARY"
    assert not [issue for issue in report.issues if issue.code == "conflicting_value"]


def test_image_type_values_is_empty_without_an_image_type():
    assert loaded().image_type_values == ()
