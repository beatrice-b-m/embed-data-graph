"""Image and ROI identity comes from columns; a file path is never parsed (#63)."""

import pytest

from embed_data_graph.core.primitives import Laterality, ViewPosition

from embed_data_graph import load_embed

ANON_PATH = "/anon/1.2.3.dcm"
COHORT_PATH = "/data/cohort2/P1/S1/SE1/1.2.3.dcm"


TABLE_REPORTS = {"missing_image_identity_columns", "incomplete_image_identity"}


def codes(report):
    """Issue codes, leaving out the once-per-table identity column reports."""

    return [issue.code for issue in report.issues if issue.code not in TABLE_REPORTS]


def table_report(report, code):
    (found,) = [issue for issue in report.issues if issue.code == code]
    return found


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


@pytest.mark.parametrize("path", [ANON_PATH, COHORT_PATH, "/mnt/data/anon/1.2.3"])
def test_a_row_without_a_sop_or_image_id_loads_keyed_by_an_opaque_hash_of_its_path(path):
    report = load_embed(images=[{"anon_dicom_path": path, "empi_anon": "P1", "acc_anon": "A1"}])

    (image,) = report.graph.images
    assert image.identity_basis == "locator" and image.image_id.startswith("loc-")
    assert "1.2.3" not in image.image_id  # opaque: nothing to parse back out
    assert image.source_sop_instance_uid is None and image.source_paths == frozenset({path})
    assert (image.patient_id, image.accession_number) == ("P1", "A1")
    assert report.graph.image_at_path(path) is image
    missing = table_report(report, "missing_image_identity_columns")
    assert missing.severity.value == "warning"
    assert missing.context["fields"]["source_sop_instance_uid"] == "SOPInstanceUID_anon"
    assert missing.context["reasons"]["source_sop_instance_uid"] == "absent"
    assert missing.context["keyed_by"] == {"locator": 1}
    assert codes(report) == []


def test_the_same_path_gives_the_same_image_in_every_load():
    first = load_embed(images=[{"anon_dicom_path": ANON_PATH}]).graph.images[0].image_id
    graph = load_embed(images=[{"anon_dicom_path": ANON_PATH, "Rows": 64}]).graph
    load_embed(rois=[{"anon_dicom_path": ANON_PATH, "ROI_coords": "[(1, 2, 3, 4)]"}], into=graph, mode="merge")

    (image,) = graph.images
    assert image.image_id == first and len(image.rois) == 1


def test_a_row_with_no_identifier_or_path_loads_keyed_by_its_source_row():
    report = load_embed(images=[{"empi_anon": "P1", "acc_anon": "A1"}, {"empi_anon": "P1", "acc_anon": "A1"}],
                        release="v1")

    images = report.graph.images
    assert len(images) == 2 and {image.identity_basis for image in images} == {"row"}
    assert all(image.image_id.startswith("row-") for image in images)
    assert table_report(report, "missing_image_identity_columns").context["keyed_by"] == {"row": 2}
    # Reloading the same table and release finds the same images instead of duplicating them.
    load_embed(images=[{"empi_anon": "P1", "acc_anon": "A1"}] * 2, release="v1", into=report.graph, mode="merge")
    assert len(report.graph.images) == 2


def test_a_caller_source_key_keys_a_row_image_across_releases():
    rows = [{"key": "k1", "acc_anon": "A1"}]
    graph = load_embed(images=rows, source_keys={"images": "key"}, release="v1").graph
    load_embed(images=rows, source_keys={"images": "key"}, release="v2", into=graph, mode="merge")

    assert len(graph.images) == 1


def test_null_identifier_values_are_reported_once_per_column():
    report = load_embed(images=[
        {"SOPInstanceUID_anon": "1", "StudyInstanceUID_anon": "9.1", "SeriesInstanceUID_anon": "9.2"},
        {"SOPInstanceUID_anon": None, "anon_dicom_path": ANON_PATH, "StudyInstanceUID_anon": None,
         "SeriesInstanceUID_anon": "9.2"},
        {"SOPInstanceUID_anon": None, "anon_dicom_path": COHORT_PATH, "StudyInstanceUID_anon": "9.1",
         "SeriesInstanceUID_anon": "9.2"},
    ])

    assert len(report.graph.images) == 3
    incomplete = {issue.context["field"]: issue for issue in report.issues
                  if issue.code == "incomplete_image_identity"}
    assert set(incomplete) == {"source_sop_instance_uid", "study_instance_uid"}
    assert incomplete["source_sop_instance_uid"].context["rows"] == 2
    assert incomplete["source_sop_instance_uid"].context["ordinals"] == (1, 2)
    assert incomplete["source_sop_instance_uid"].context["keyed_by"] == {"locator": 2}
    assert incomplete["study_instance_uid"].context["rows"] == 1
    assert not any(issue.code == "missing_image_identity_columns" for issue in report.issues)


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


def test_an_roi_row_at_another_path_with_the_same_filename_is_another_image():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH}]).graph

    report = load_embed(rois=[{"anon_dicom_path": "/archive/rois/1.2.3.dcm", "ROI_coords": "[(1, 2, 3, 4)]"}],
                        into=graph)

    original = graph.source_image("1.2.3")
    other = graph.image_at_path("/archive/rois/1.2.3.dcm")
    assert original.rois == () and len(other.rois) == 1
    # The shared filename is not evidence: the ROI's image has no SOP UID.
    assert other is not original and other.source_sop_instance_uid is None
    assert other.identity_basis == "locator"
    assert codes(report) == []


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

    report = load_embed(images=[{"anon_dicom_path": ANON_PATH, "acc_anon": "A1"},
                                {"anon_dicom_path": ANON_PATH, "acc_anon": "A1"}], into=graph, mode="merge")

    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_image_locator"]
    assert ambiguous.context["image_ids"] == ("1", "2")
    assert graph.image("1").accession_number is None and graph.image("2").accession_number is None
    # The rows still load: the path cannot key them, so their source rows do.
    rows = [image for image in graph.images if image.identity_basis == "row"]
    assert len(rows) == 2 and {image.accession_number for image in rows} == {"A1"}


def test_a_locator_image_is_rekeyed_to_its_sop_when_a_later_load_supplies_one():
    graph = load_embed(images=[{"anon_dicom_path": ANON_PATH, "acc_anon": "A1", "ROI_coords": "[(1, 2, 3, 4)]"}]).graph
    (image,) = graph.images
    provisional = image.image_id

    report = load_embed(images=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH, "Rows": 64}],
                        into=graph, mode="merge")

    assert graph.images == (image,)
    assert (image.image_id, image.identity_basis, image.source_sop_instance_uid) == ("1.2.3", "sop", "1.2.3")
    assert graph.image(provisional) is None and graph.source_image("1.2.3") is image
    assert image.accession_number == "A1" and image.height == 64
    assert [roi.image_id for roi in image.rois] == ["1.2.3"]
    (upgraded,) = [issue for issue in report.issues if issue.code == "image_identity_upgraded"]
    assert upgraded.severity.value == "info"
    assert upgraded.context["rekeyed"] == {provisional: "1.2.3"}


def test_load_order_does_not_change_the_final_key():
    path_only = [{"anon_dicom_path": ANON_PATH, "acc_anon": "A1"}]
    with_sop = [{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH}]

    first = load_embed(images=path_only).graph
    load_embed(images=with_sop, into=first, mode="merge")
    second = load_embed(images=with_sop).graph
    load_embed(images=path_only, into=second, mode="merge")

    assert [image.image_id for image in first.images] == [image.image_id for image in second.images] == ["1.2.3"]


def test_an_roi_row_with_a_sop_upgrades_the_locator_image_at_its_path():
    graph = load_embed(images=[{"anon_dicom_path": ANON_PATH}]).graph

    load_embed(rois=[{"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": ANON_PATH, "ROI_coords": "[(1, 2, 3, 4)]"}],
               into=graph, mode="merge")

    (image,) = graph.images
    assert image.image_id == "1.2.3" and len(image.rois) == 1


def test_a_sop_image_at_the_path_is_never_downgraded_or_merged_with_another_sop():
    graph = load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": ANON_PATH}]).graph

    load_embed(images=[{"anon_dicom_path": ANON_PATH, "acc_anon": "A1"}], into=graph, mode="merge")
    assert [(i.image_id, i.identity_basis, i.accession_number) for i in graph.images] == [("1", "sop", "A1")]

    report = load_embed(images=[{"SOPInstanceUID_anon": "2", "anon_dicom_path": ANON_PATH}], into=graph, mode="merge")
    assert sorted(image.image_id for image in graph.images) == ["1", "2"]
    assert "conflicting_image_identity" in codes(report)


def test_a_path_keyed_image_pairs_with_its_original_space_identifiers():
    report = load_embed(images=[{"anon_dicom_path": ANON_PATH, "orig_dicom_path": "/orig/X.dcm",
                                 "StudyInstanceUID_anon": "9.1", "StudyInstanceUID": "7.1",
                                 "acc_anon": "A1", "AccessionNumber": "X1", "empi_anon": "P1", "PatientID": "M1"}],
                        spaces=("anon", "orig"))

    (image,) = report.graph.images
    assert image.identity_basis == "locator"
    original = image.ids["orig"]
    assert original.paths == frozenset({"/orig/X.dcm"})
    assert (original.study_instance_uid, original.accession, original.patient_id) == ("7.1", "X1", "M1")
    assert report.graph.image_at_path("/orig/X.dcm", space="orig") is image
