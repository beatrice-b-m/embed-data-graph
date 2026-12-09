"""Image and ROI identity comes from columns; a file path is never parsed (#63)."""

import pytest

from embed_data_graph.core.primitives import Laterality, ViewPosition

from embed_data_graph import load_embed

ANON_PATH = "/anon/1.2.3.dcm"
COHORT_PATH = "/data/cohort2/P1/S1/SE1/1.2.3.dcm"


def codes(report):
    return [issue.code for issue in report.issues]


def test_the_sop_column_keys_the_image_and_the_path_is_an_alias():
    report = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/scratch/export",
                                 "empi_anon": "P1", "acc_anon": "A1"}])

    image = report.graph.source_image("1.2.3")
    assert image is not None and image.source_paths == frozenset({"/scratch/export"})
    assert image.patient_id == "P1" and image.accession_number == "A1"
    assert codes(report) == []


def test_an_explicit_sop_binding_is_read_as_is():
    report = load_embed(
        images=[{"anon_dicom_path": ANON_PATH, "SOP": "9.9.9"}],
        columns={"images": {"source_sop_instance_uid": "SOP"}},
    )

    assert report.graph.source_image("9.9.9") is not None
    assert report.graph.source_image("1.2.3") is None  # the filename is not evidence
    assert codes(report) == []


@pytest.mark.parametrize("path", [ANON_PATH, COHORT_PATH, "/mnt/data/anon/1.2.3", None])
def test_a_row_without_a_sop_or_image_id_is_unresolved_whatever_its_path(path):
    report = load_embed(images=[{"anon_dicom_path": path, "empi_anon": "P1", "acc_anon": "A1"}])

    assert report.graph.images == ()
    (unresolved,) = [issue for issue in report.issues if issue.code == "unresolved_image_identity"]
    assert unresolved.context["column"] == "SOPInstanceUID_anon"


def test_a_cohort_path_supplies_no_patient_study_or_series():
    report = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": COHORT_PATH}])

    image = report.graph.source_image("1.2.3")
    assert (image.patient_id, image.study_instance_uid, image.series_instance_uid) == (None, None, None)
    assert report.graph.patients == ()


def test_study_and_series_come_from_their_columns():
    report = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": COHORT_PATH,
                                 "StudyInstanceUID_anon": "9.1", "SeriesInstanceUID_anon": "9.2"}])

    image = report.graph.source_image("1.2.3")
    assert (image.study_instance_uid, image.series_instance_uid) == ("9.1", "9.2")


def test_a_row_without_a_sop_loads_under_an_explicit_image_id():
    report = load_embed(
        images=[{"anon_dicom_path": "/mnt/data/anon/1.2.3", "toolkit": "img-1"}],
        columns={"images": {"image_id": "toolkit"}},
    )

    assert report.graph.image("img-1") is not None
    assert codes(report) == []


def test_rois_on_an_image_row_belong_to_that_rows_image():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH,
                                "ROI_coords": "[(1, 2, 3, 4)]"}]).graph

    (image,) = graph.images
    assert len(image.rois) == 1


@pytest.mark.parametrize("names", [{"SOPInstanceUID_anon": "1.2.3"}, {"anon_dicom_path": ANON_PATH}])
def test_an_roi_row_names_its_image_by_sop_or_a_recorded_path(names):
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH}]).graph

    report = load_embed(rois=[{**names, "ROI_coords": "[(1, 2, 3, 4)]"}], into=graph)

    (image,) = graph.images
    assert len(image.rois) == 1
    assert codes(report) == []


def test_an_roi_row_at_another_path_with_the_same_filename_names_no_image():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH}]).graph

    report = load_embed(rois=[{"anon_dicom_path": "/archive/rois/1.2.3.dcm", "ROI_coords": "[(1, 2, 3, 4)]"}],
                        into=graph)

    (image,) = graph.images
    assert image.rois == () and len(graph.images) == 1
    assert codes(report) == ["unresolved_roi_identity"]


def test_image_row_attaches_to_the_image_an_roi_row_registered_by_sop():
    graph = load_embed(rois=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/archive/rois/1.2.3.dcm",
                              "ROI_coords": "[(1, 2, 3, 4)]"}]).graph

    load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH, "Rows": 64}], into=graph)

    (image,) = graph.images
    assert image.source_sop_instance_uid == "1.2.3"
    assert image.height == 64 and len(image.rois) == 1


def _split_graph():
    from embed_data_graph.core.graph import DatasetGraph
    from embed_data_graph.imaging.images import MammogramImage

    graph = DatasetGraph()
    graph.register(MammogramImage("X"))
    graph.register(MammogramImage("S1", source_sop_instance_uid="S1"))
    return graph


def test_one_row_lands_on_one_image_when_its_id_and_sop_name_different_images():
    graph = _split_graph()
    report = load_embed(
        images=[{"img": "X", "SOPInstanceUID_anon": "S1", "empi_anon": "P1", "acc_anon": "A1",
                 "ImageLateralityFinal": "L", "ViewPosition": "CC"}],
        columns={"images": {"image_id": "img"}}, into=graph, mode="merge")

    chosen, other = graph.image("X"), graph.image("S1")
    # The explicit ID is the strongest evidence: every fact of the row goes to X.
    assert (chosen.accession_number, chosen.patient_id) == ("A1", "P1")
    assert (chosen.laterality, chosen.view_position) == (Laterality.LEFT, ViewPosition.CC)
    assert chosen.source_sop_instance_uid is None  # S1 belongs to another image
    assert (other.accession_number, other.laterality) == (None, Laterality.UNKNOWN)
    (conflict,) = [issue for issue in report.issues if issue.code == "conflicting_image_identity"]
    assert conflict.subject == ("image", "X")
    assert conflict.context["chosen"] == "X"
    assert conflict.context["candidates"] == {"source_sop_instance_uid": ("S1", "S1")}


def test_series_conflict_check_reads_the_image_the_row_resolved_to():
    graph = _split_graph()
    report = load_embed(
        images=[{"img": "X", "SOPInstanceUID_anon": "S1", "empi_anon": "P1", "acc_anon": "A1",
                 "SeriesInstanceUID_anon": "SE1"},
                {"SOPInstanceUID_anon": "S2", "empi_anon": "P2", "acc_anon": "A2",
                 "SeriesInstanceUID_anon": "SE1"}],
        columns={"images": {"image_id": "img"}}, into=graph, mode="merge")

    (conflict,) = [issue for issue in report.issues if issue.code == "series_patient_conflict"]
    assert conflict.context["image_ids"] == ("S2", "X")

def test_a_path_only_image_row_loads_onto_the_image_that_records_its_path():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH}]).graph

    report = load_embed(images=[{"anon_dicom_path": ANON_PATH, "acc_anon": "A1", "Rows": 64}],
                        into=graph, mode="merge")

    (image,) = graph.images
    assert (image.accession_number, image.height) == ("A1", 64)
    assert codes(report) == []


def test_a_path_several_images_record_names_none_of_them():
    from embed_data_graph import AmbiguousLookupError

    graph = load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": ANON_PATH},
                               {"SOPInstanceUID_anon": "2", "anon_dicom_path": ANON_PATH}]).graph
    with pytest.raises(AmbiguousLookupError) as error:
        graph.image_at_path(ANON_PATH)
    assert sorted(image.image_id for image in error.value.candidates) == ["1", "2"]

    graph.remove(graph.image("2"))
    assert graph.image_at_path(ANON_PATH) is graph.image("1")


def test_a_row_naming_an_ambiguous_path_is_reported_once_and_placed_on_neither_image():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": ANON_PATH},
                               {"SOPInstanceUID_anon": "2", "anon_dicom_path": ANON_PATH}]).graph

    report = load_embed(images=[{"anon_dicom_path": ANON_PATH, "acc_anon": "A1"}] * 2, into=graph, mode="merge")

    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_image_locator"]
    assert ambiguous.context["image_ids"] == ("1", "2")
    assert {image.accession_number for image in graph.images} == {None}
