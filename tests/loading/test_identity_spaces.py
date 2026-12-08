"""Identity spaces (C4): pairing, versions, PHI exclusion and cross-space resolution."""

import pickle

import pytest

from embed_data_graph import AmbiguousLookupError, DatasetGraph, load_embed
from embed_data_graph.core.identity import SpaceIds
from embed_data_graph.sources.embed.spaces import classify_columns

BOTH = ("anon", "orig")


def magview_row(anon="P1", orig="M1", acc="A1", accession="X1", **extra):
    return {"empi_anon": anon, "empi": orig, "acc_anon": acc, "accession": accession,
            "studydate_anon": "2019-01-01", "studydate": "2019-03-01", "numfind": 1, "asses": "B", **extra}


def image_row(sop="1.1", orig_sop="2.2", anon="P1", orig="M1", acc="A1", accession="X1"):
    return {"anon_dicom_path": f"cohort1/{anon}/S/SE/{sop}.dcm", "orig_dicom_path": f"o/{orig}/OS/OSE/{orig_sop}.dcm",
            "SOPInstanceUID_anon": sop, "SOPInstanceUID": orig_sop,
            "StudyInstanceUID_anon": "S", "StudyInstanceUID": "OS",
            "SeriesInstanceUID_anon": "SE", "SeriesInstanceUID": "OSE",
            "empi_anon": anon, "PatientID": orig, "acc_anon": acc, "AccessionNumber": accession}


def codes(report):
    return [issue.code for issue in report.issues]


def test_both_spaces_key_the_primary_and_index_the_other():
    report = load_embed(magview=[magview_row()], images=[image_row()], spaces=BOTH)
    graph = report.graph

    assert codes(report) == []
    patient, exam, image = graph.patient("P1"), graph.exam("A1"), graph.image("1.1")
    assert patient.ids["orig"].patient_id == "M1"
    assert exam.ids["orig"].accession == "X1"
    assert image.ids["orig"] == SpaceIds("orig", patient_id="M1", accession="X1", sop_instance_uid="2.2",
                                         paths=frozenset({"o/M1/OS/OSE/2.2.dcm"}),
                                         study_instance_uid="OS", series_instance_uid="OSE")
    assert graph.patient("M1", space="orig") is patient and graph.patient("M1") is None
    assert graph.exam("X1", space="orig") is exam
    assert graph.finding("X1", 1, space="orig") is graph.finding("A1", 1)
    assert graph.finding("A1", 1).ids["orig"].accession == "X1"
    assert graph.source_image("2.2", space="orig") is image
    assert graph.image_at_path("o/M1/OS/OSE/2.2.dcm", space="orig") is image
    assert graph.contains_phi


def test_original_columns_are_left_out_unless_requested():
    report = load_embed(magview=[magview_row()], images=[image_row()])
    graph = report.graph

    assert list(graph.patient("P1").ids) == ["anon"]
    assert graph.patient("M1", space="orig") is None
    assert not graph.contains_phi
    blob = pickle.dumps(graph)
    assert b"M1" not in blob and b"X1" not in blob and b"2.2" not in blob
    assert codes(report) == []


def test_a_phi_table_needs_the_original_space():
    phi = [{"empi": "M1", "accession": "X1"}]
    with pytest.raises(ValueError, match="phi table"):
        load_embed(magview=phi)
    with pytest.raises(ValueError, match="phi table"):
        load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": "x/1.dcm"}], table_versions={"images": "phi"})


def test_a_phi_table_resolves_through_learned_pairs_only():
    graph = load_embed(magview=[magview_row()], spaces=BOTH).graph

    report = load_embed(exams=[{"empi": "M1", "accession": "X1", "studydate": "2020-01-01"},
                               {"empi": "M2", "accession": "X2"}], into=graph, spaces=BOTH)

    assert [exam.accession_number for exam in graph.exams] == ["A1"]
    # Original dates never translate into the anonymized primary space.
    assert graph.exam("A1").exam_date == "2019-01-01"
    (missing,) = [issue for issue in report.issues if issue.code == "missing_primary_identity"]
    assert missing.context["ordinal"] == 1 and set(missing.context["columns"]) == {"empi", "accession"}
    assert missing.severity.value == "error"


def test_a_uid_equal_in_both_spaces_keeps_separate_indexes():
    # Image A's original SOP equals image B's anonymized SOP.
    rows = [image_row(sop="1.1", orig_sop="2.2", acc="A1", accession="X1"),
            image_row(sop="2.2", orig_sop="3.3", acc="A2", accession="X2")]
    graph = load_embed(images=rows, spaces=BOTH).graph
    first, second = graph.image("1.1"), graph.image("2.2")

    assert graph.source_image("2.2") is second
    assert graph.source_image("2.2", space="orig") is first
    assert graph.source_image("3.3", space="orig") is second
    restored = pickle.loads(pickle.dumps(graph))
    assert restored.source_image("2.2", space="orig").image_id == "1.1"
    assert restored.primary_space == "anon" and restored.contains_phi


def test_a_placeholder_anonymized_value_with_a_null_original_teaches_no_pair():
    rows = [magview_row(),
            magview_row(anon="PH", orig=None, acc="A2", accession="X2"),
            magview_row(anon="PH", orig=None, acc="A3", accession="X3")]
    report = load_embed(magview=rows, spaces=BOTH)
    graph = report.graph

    assert "conflicting_value" not in codes(report)
    assert list(graph.patient("PH").ids) == ["anon"]
    assert graph.patient("M1", space="orig") is graph.patient("P1")

    original = DatasetGraph(primary_space="orig")
    report = load_embed(magview=rows, into=original)
    assert [patient.patient_id for patient in original.patients] == ["M1"]
    missing = [issue for issue in report.issues if issue.code == "missing_primary_identity"]
    assert [issue.context["columns"] for issue in missing] == [("empi_anon",), ("empi_anon",)]


def test_a_declared_version_that_contradicts_the_columns_warns_and_wins():
    report = load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": "c/P/S/SE/1.dcm", "SOPInstanceUID": "9", "orig_dicom_path": "o/M/S/SE/9.dcm",
                                 "PatientID": "M"}], table_versions={"images": "anon"})

    (mismatch,) = [issue for issue in report.issues if issue.code == "table_version_mismatch"]
    assert mismatch.context["declared"] == "anon" and mismatch.context["detected"] == "phi_anon"
    assert mismatch.severity.value == "warning"
    spaces = classify_columns("images", ["anon_dicom_path", "orig_dicom_path", "PatientID"], version="anon")
    # The declared version settles the DICOM name; the original path stays original by its name.
    assert spaces.space_of("PatientID") == "anon" and spaces.space_of("orig_dicom_path") == "orig"


def test_dicom_names_alone_leave_the_version_undetermined():
    rows = [{"PatientID": "M", "AccessionNumber": "X", "anon": "1"}]
    report = load_embed(images=rows, columns={"images": {"image_id": "anon"}})

    (undetermined,) = [issue for issue in report.issues if issue.code == "undetermined_table_version"]
    assert undetermined.context["columns"] == ("PatientID", "AccessionNumber")
    declared = load_embed(images=rows, columns={"images": {"image_id": "anon"}}, table_versions={"images": "anon"})
    assert "undetermined_table_version" not in codes(declared)


def test_a_column_with_several_original_partners_pairs_none():
    row = {**image_row(), "original_dicom_path": "o2/M1/OS/OSE/2.2.dcm"}
    report = load_embed(images=[row], spaces=BOTH)

    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_phi_pair"]
    assert ambiguous.context["column"] == "anon_dicom_path"
    assert ambiguous.context["candidates"] == ("orig_dicom_path", "original_dicom_path")
    # Only the path pairing is ambiguous: the image still pairs by its SOP column.
    original = report.graph.image("1.1").ids["orig"]
    assert original.sop_instance_uid == "2.2" and original.paths == frozenset()
    assert report.graph.patient("P1").ids["orig"].patient_id == "M1"


def test_an_identifier_paired_with_several_primaries_is_never_chosen():
    # One original image accession pairs with two acc_anon (not one-to-one).
    rows = [image_row(sop="1.1", acc="A1", accession="X"), image_row(sop="1.2", acc="A2", accession="X")]
    graph = load_embed(images=rows, spaces=BOTH).graph

    assert graph.exam("A1").ids["orig"].accession == graph.exam("A2").ids["orig"].accession == "X"
    with pytest.raises(AmbiguousLookupError) as raised:  # #60: several, not none
        graph.exam("X", space="orig")
    assert {exam.accession_number for exam in raised.value.candidates} == {"A1", "A2"}

    report = load_embed(exams=[{"accession": "X", "empi": "M1"}], into=graph, spaces=BOTH,
                        table_versions={"exams": "phi"})
    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_phi_pair"]
    assert ambiguous.context["candidates"] == ("A1", "A2")
    assert (ambiguous.context["space"], ambiguous.context["partner_space"]) == ("orig", "anon")
    assert len(graph.exams) == 2
    assert graph.exam("A1").exam_date is None  # nothing from the ambiguous row reached either exam


def test_an_entity_paired_with_several_identifiers_keeps_none():
    report = load_embed(magview=[magview_row(orig="M1"), magview_row(orig="M2", acc="A2", accession="X2")],
                        spaces=BOTH)

    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_phi_pair"]
    assert ambiguous.subject == ("patient", "P1")
    assert ambiguous.context["field"] == "ids.orig.patient_id" and ambiguous.context["candidates"] == ("M1", "M2")
    assert (ambiguous.context["space"], ambiguous.context["partner_space"]) == ("anon", "orig")
    assert "conflicting_value" not in codes(report)
    assert "orig" not in report.graph.patient("P1").ids


def test_one_anonymized_accession_with_two_originals_is_ambiguous_both_ways():
    rows = [image_row(sop="1.1", orig_sop="2.1", acc="A1", accession="X1"),
            image_row(sop="1.2", orig_sop="2.2", acc="A1", accession="X2")]
    report = load_embed(images=rows, spaces=BOTH)

    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_phi_pair"]
    assert ambiguous.subject == ("exam", "A1") and ambiguous.context["candidates"] == ("X1", "X2")
    assert "orig" not in report.graph.exam("A1").ids

    # Keyed by original accessions, the same rows find two exams for one acc_anon.
    original = DatasetGraph(primary_space="orig")
    load_embed(images=rows, into=original)
    report = load_embed(exams=[{"acc_anon": "A1", "empi_anon": "P1"}], into=original)
    (lookup,) = [issue for issue in report.issues if issue.code == "ambiguous_phi_pair"]
    assert lookup.context["candidates"] == ("X1", "X2")
    assert (lookup.context["space"], lookup.context["partner_space"]) == ("anon", "orig")
    with pytest.raises(AmbiguousLookupError) as raised:
        original.exam("A1", space="anon")
    assert {exam.accession_number for exam in raised.value.candidates} == {"X1", "X2"}


def test_an_original_primary_graph_keys_by_original_identifiers():
    graph = DatasetGraph(primary_space="orig")
    report = load_embed(magview=[magview_row()], images=[image_row()], into=graph)

    assert codes(report) == []
    exam = graph.exam("X1")
    assert exam.exam_date == "2019-03-01" and exam.ids["anon"].accession == "A1"
    assert graph.image("2.2").accession_number == "X1"
    assert graph.patient("P1", space="anon") is graph.patient("M1")
    assert graph.contains_phi

    # Registry rows carry only anonymized identifiers: patients resolve through MagView's pairs.
    registry = [{"empi_anon": "P1", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": "1"}]
    load_embed(registry=registry, into=graph)
    assert [entry.key for entry in graph.registry_entries] == [("M1", "1")]


def test_phi_pairs_override_the_default_pairing():
    row = {"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "ACCESSION_NUM": "X1", "accession": "Y"}
    graph = load_embed(magview=[row], spaces=BOTH, phi_pairs={"magview": {"acc_anon": "ACCESSION_NUM"}}).graph
    assert graph.exam("A1").ids["orig"].accession == "X1"

    with pytest.raises(ValueError, match="does not have"):
        load_embed(magview=[magview_row()], phi_pairs={"magview": {"acc_anon": "ACC_NUM"}})
    with pytest.raises(ValueError, match="site MRN"):
        load_embed(magview=[{**magview_row(), "cmrn": "C1"}], phi_pairs={"magview": {"empi_anon": "cmrn"}})


def test_site_mrns_are_original_attributes_never_keys():
    spaces = classify_columns("magview", ["empi_anon", "empi", "cmrn", "ejcmrn", "euhmrn"])
    assert {spaces.space_of(name) for name in ("cmrn", "ejcmrn", "euhmrn")} == {"orig"}
    assert dict(spaces.pairs) == {"empi_anon": "empi"}
    with pytest.raises(ValueError, match="site MRN"):
        load_embed(patients=[{"cmrn": "C1"}], columns={"patients": {"patient_id": "cmrn"}})


def test_explicit_original_bindings_are_trusted_as_the_primary_space():
    # The embed-roi-curation shape: original columns bound into a default graph.
    columns = {"images": {"source_path": "orig_dicom_path", "source_sop_instance_uid": "SOPInstanceUID",
                          "patient_id": "PatientID", "accession": "AccessionNumber"}}
    report = load_embed(images=[image_row()], columns=columns)
    graph = report.graph

    (image,) = graph.images
    assert (image.image_id, image.patient_id, image.accession_number) == ("2.2", "M1", "X1")
    assert list(image.ids) == ["anon"]
    assert graph.contains_phi
    assert codes(report) == []


def test_spaces_must_include_the_primary_space():
    with pytest.raises(ValueError, match="primary space"):
        load_embed(patients=[{"empi_anon": "P1"}], spaces=("orig",))
    with pytest.raises(ValueError, match="Unknown space"):
        load_embed(patients=[{"empi_anon": "P1"}], spaces=("anon", "phi"))


def test_partitions_keep_the_primary_space_label_and_secondary_indexes():
    graph = load_embed(magview=[magview_row(), magview_row("P2", "M2", "A2", "X2")], spaces=BOTH).graph

    parts = graph.partition(level="patient", key=lambda patient: patient.ids["orig"].patient_id)
    assert parts["M2"].patient("M2", space="orig").patient_id == "P2"
    assert parts["M2"].patient("M1", space="orig") is None
    assert parts["M1"].contains_phi and parts["M1"].primary_space == "anon"


def test_each_image_keeps_its_own_paired_accession_when_the_exam_pairing_is_ambiguous():
    # #62: one original accession pairs with two anonymized ones; the exam's
    # pair stays unknown, but each image row names exactly one.
    rows = [image_row(sop="1.1", orig_sop="2.1", acc="A1"), image_row(sop="1.2", orig_sop="2.2", acc="A2")]
    report = load_embed(images=rows, into=DatasetGraph(primary_space="orig"), spaces=BOTH)
    graph = report.graph
    assert [issue.context["field"] for issue in report.issues if issue.code == "ambiguous_phi_pair"] == [
        "ids.anon.accession"]
    assert graph.exam("X1").ids.get("anon") is None or graph.exam("X1").ids["anon"].accession is None
    assert [image.ids["anon"].accession for image in graph.images] == ["A1", "A2"]


def test_rows_of_one_image_naming_two_paired_accessions_leave_it_unknown():
    rows = [image_row(accession="X1"), image_row(accession="X2")]
    report = load_embed(images=rows, spaces=BOTH)
    (image,) = report.graph.images
    assert image.ids["orig"].accession is None
    (conflict,) = [issue for issue in report.issues
                   if issue.code == "conflicting_value" and issue.context["field"] == "ids.orig.accession"]
    assert conflict.context["values"] == ["X1", "X2"]


def test_a_merge_that_names_another_paired_accession_leaves_it_unknown():
    graph = load_embed(images=[image_row(accession="X1")], spaces=BOTH).graph
    report = load_embed(images=[image_row(accession="X2")], into=graph, spaces=BOTH, mode="merge")
    assert graph.image("1.1").ids["orig"].accession is None
    assert [(issue.context["grain"], issue.context["reason"]) for issue in report.issues
            if issue.code == "conflicting_value" and issue.context["field"] == "ids.orig.accession"] == [
        ("exam", "merge"), ("image", "merge")]
