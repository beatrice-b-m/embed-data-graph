"""The level router stores every source column, raw, on the entity of its level (C6)."""

import math
import pickle

import pytest

from embed_data_graph import DatasetGraph, load_embed
from embed_data_graph.core.source_store import Provenance


def magview(**fields):
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "race": "White",
           "age_at_study_anon": 57, "tissueden": 3, "asses": "B", "procdate_anon": "2020-01-02",
           "type": "biopsy", "bside": "L", "bcomp": "done", "path1": "IDC", "technique": "core",
           "pdate_anon": "2020-01-05"}
    row.update(fields)
    return row


def columns(entity):
    return set(entity.source_values)


def test_each_magview_column_is_stored_at_its_level():
    graph = load_embed(magview=[magview()], source_scope="site", release="v1c").graph
    patient, exam, finding = graph.patient("P"), graph.exam("A"), graph.finding("A", 1)
    (procedure,), (pathology,) = graph.procedures, graph.pathology
    assert {"empi_anon", "race"} <= columns(patient)
    assert {"acc_anon", "age_at_study_anon", "tissueden"} <= columns(exam)
    assert {"numfind", "side", "asses"} <= columns(finding)
    assert {"procdate_anon", "type", "bside", "bcomp"} <= columns(procedure)
    assert {"path1", "technique", "pdate_anon"} <= columns(pathology)
    # Each column is stored once, on one entity.
    entities = (patient, exam, finding, procedure, pathology)
    assert sum(len(columns(entity)) for entity in entities) == len(magview())
    value = exam.source_values["tissueden"]
    assert value.value == 3 and value.provenance == (Provenance("magview", "v1c", "site", 1),)
    assert pathology.source_values.raw("technique") == "core"


def test_rows_missing_a_level_fall_back_to_the_entity_they_name():
    row = {key: value for key, value in magview().items() if key != "numfind"}
    graph = load_embed(magview=[row]).graph
    assert graph.findings == ()
    exam = graph.exam("A")
    assert {"side", "asses"} <= columns(exam)  # Finding columns on the exam (MagView fallback).
    (pathology,) = graph.pathology  # Keyed by its procedure.
    assert pathology.procedure_identity is not None and pathology.source_values.raw("path1") == "IDC"

    screening = {key: value for key, value in magview().items()
                 if key not in {"procdate_anon", "type", "bside"}}
    graph = load_embed(magview=[screening]).graph
    assert graph.procedures == () and graph.pathology == ()
    # Procedure and pathology columns of a row with no procedure stay on its finding.
    assert {"bcomp", "path1", "technique"} <= columns(graph.finding("A", 1))


def test_rows_sharing_an_entity_keep_every_distinct_raw_value():
    report = load_embed(magview=[magview(tissueden=2), magview(numfind=2, tissueden=3)])
    assert report.graph.exam("A").source_values["tissueden"].conflict.candidates == (2, 3)
    # K1: pathology rows with one procedure x finding key that disagree keep
    # both raw values in the store while the typed slot becomes unknown.
    report = load_embed(magview=[magview(path1="IDC"), magview(path1="DCIS")])
    (pathology,) = report.graph.pathology
    assert pathology.source_values["path1"].conflict.candidates == ("IDC", "DCIS")
    assert "conflicting_value" in {issue.code for issue in report.issues}
    # A supplied null yields to a populated value; equal values merge.
    graph = load_embed(magview=[magview(numfind=1, tissueden=None), magview(numfind=2, tissueden=3)]).graph
    value = graph.exam("A").source_values["tissueden"]
    assert value.value == 3 and value.conflict is None


def test_null_scalars_are_stored_as_supplied_nulls():
    graph = load_embed(magview=[magview(bcomp=math.nan)]).graph
    (procedure,) = graph.procedures
    assert "bcomp" in procedure.source_values and procedure.source_values.raw("bcomp") is None


def test_refresh_replaces_merge_combines_and_releases_are_separate_segments():
    graph = DatasetGraph()
    load_embed(magview=[magview(tissueden=3, vtype="SC")], into=graph)
    load_embed(magview=[magview(tissueden=4)], into=graph)
    exam = graph.exam("A")
    assert exam.source_values.raw("tissueden") == 4 and "vtype" not in exam.source_values
    assert exam.source_values["tissueden"].provenance[0].load == 2
    load_embed(magview=[magview(tissueden=None, vtype="DI")], into=graph, mode="merge")
    assert exam.source_values.raw("tissueden") == 4 and exam.source_values.raw("vtype") == "DI"
    load_embed(magview=[magview(tissueden=2)], into=graph, release="v2")
    assert exam.source_values["tissueden"].conflict.candidates == (4, 2)
    assert exam.source_values.where(release="v2").raw("tissueden") == 2
    assert [p.release for p, _ in exam.source_values.by_segment()] == [None, "v2"]


def test_levels_override_moves_a_column_for_one_load():
    graph = load_embed(magview=[magview(loc="UOQ")], levels={"magview": {"loc": "procedure"}}).graph
    (procedure,), (pathology,) = graph.procedures, graph.pathology
    assert "loc" in procedure.source_values and "loc" not in pathology.source_values
    graph = load_embed(magview=[magview(loc="UOQ")]).graph
    assert "loc" in graph.pathology[0].source_values
    with pytest.raises(ValueError):
        load_embed(magview=[magview()], levels={"magview": {"loc": "image"}})


def test_original_space_columns_keep_their_space_and_are_dropped_unless_requested():
    rows = [{"empi_anon": "P", "empi": "M", "acc_anon": "A", "accession": "X", "tissueden": 3}]
    graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
    patient, exam = graph.patient("P"), graph.exam("A")
    assert patient.source_values["empi"].space == "orig" and patient.source_values["empi_anon"].space == "anon"
    assert exam.source_values.where(space="orig").raw("accession") == "X"
    graph = load_embed(magview=rows).graph
    assert "empi" not in graph.patient("P").source_values


def test_raw_values_are_read_before_the_identity_rewrite():
    # A one-space row resolves through a learned pair; the stored cell is the
    # original-space value as read, not the rewritten primary identifier.
    graph = DatasetGraph()
    load_embed(magview=[{"empi_anon": "P", "empi": "M", "acc_anon": "A", "accession": "X"}],
               spaces=("anon", "orig"), into=graph)
    load_embed(magview=[{"empi": "M", "accession": "X", "tissueden": 3}], spaces=("anon", "orig"),
               into=graph, release="orig-only")
    exam = graph.exam("A")
    stored = exam.source_values.where(release="orig-only")
    assert stored.raw("accession") == "X" and "acc_anon" not in stored


def test_images_and_renamed_identity_columns_route_by_role():
    rows = [{"empi_anon": "P", "acc_anon": "A", "SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/c/P/s/se/1.2.3.dcm",
             "PatientAge": "057Y", "Manufacturer": "HOLOGIC", "StudyDescription": "screen"}]
    graph = load_embed(images=rows).graph
    image = graph.images[0]
    assert {"anon_dicom_path", "Manufacturer"} <= columns(image)
    assert {"PatientAge", "StudyDescription"} <= columns(graph.exam("A"))
    renamed = [{"person": "P", "exam": "A", "number": 1, "tissueden": 3}]
    bound = {name: {"patient_id": "person", "accession": "exam"} for name in ("patients", "exams", "magview")}
    bound["findings"] = {"patient_id": "person", "accession": "exam", "finding_number": "number"}
    bound["magview"]["finding_number"] = "number"
    report = load_embed(magview=renamed, columns=bound)
    assert "person" in report.graph.patient("P").source_values
    assert "number" in report.graph.finding("A", 1).source_values
    assert "default_level_columns" not in {issue.code for issue in report.issues}


def test_unlisted_magview_columns_are_reported_at_the_default_level():
    report = load_embed(magview=[magview(site_extra="x")])
    (found,) = [issue for issue in report.issues if issue.code == "default_level_columns"]
    assert found.context == {"table": "magview", "level": "finding", "columns": ("site_extra",)}
    assert found.subject is None
    assert report.graph.finding("A", 1).source_values.raw("site_extra") == "x"
    assert "default_level_columns" not in {i.code for i in load_embed(images=[{"SOPInstanceUID_anon": "1", "anon_dicom_path": "/x/1.dcm",
                                                                               "Unlisted": 1}]).issues}


def test_release_is_validated_and_source_values_survive_pickle_and_partition():
    with pytest.raises(ValueError):
        load_embed(magview=[magview()], release=" ")
    graph = load_embed(magview=[magview()], release="v1c").graph
    copy = pickle.loads(pickle.dumps(graph))
    assert copy.exam("A").source_values.raw("tissueden") == 3 and copy._loads == 1
    part = graph.partition(level="exam", key=lambda exam: exam.accession_number)["A"]
    assert part.exam("A").source_values.raw("tissueden") == 3


def test_releases_that_spell_one_value_differently_do_not_conflict():
    """S1-018: v1b and v1c write one DICOM value in different forms."""

    path = "cohort1/P1/S/SE/U1.dcm"
    v1b = {"SOPInstanceUID_anon": "U1", "anon_dicom_path": path, "0_ProcedureCodeSequence_CodeValue": "2153", "ContentTime": "093015.250000",
           "ROI_coords": ((1, 2, 3, 4),), "Rows": 10}
    v1c = {"SOPInstanceUID_anon": "U1", "anon_dicom_path": path, "0_ProcedureCodeSequence_CodeValue": "2153.0", "ContentTime": 93015.0,
           "ROI_coords": "[[1, 2, 3, 4]]", "Rows": "10.0"}
    graph = load_embed(images=[v1b], release="v1b").graph
    report = load_embed(images=[v1c], release="v1c", into=graph)
    values = graph.image("U1").source_values
    assert not [column for column in values if values[column].conflict is not None]
    assert "conflicting_value" not in {issue.code for issue in report.issues}
    # One load holding both forms keeps one value too.
    together = load_embed(images=[v1b, v1c]).graph.image("U1").source_values
    assert together["ContentTime"].conflict is None and together.raw("ROI_coords") == ((1, 2, 3, 4),)


def test_real_differences_and_leading_zeros_still_conflict():
    path = "cohort1/P1/S/SE/U1.dcm"
    graph = load_embed(images=[{"SOPInstanceUID_anon": "U1", "anon_dicom_path": path, "ContentTime": "093015", "Code": "030"}], release="v1b").graph
    load_embed(images=[{"SOPInstanceUID_anon": "U1", "anon_dicom_path": path, "ContentTime": "093016", "Code": 30}], release="v1c", into=graph)
    values = graph.image("U1").source_values
    assert values["ContentTime"].conflict is not None and values["Code"].conflict is not None
