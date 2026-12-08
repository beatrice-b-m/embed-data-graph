"""Space-aware projection (C11): ``spaces=`` on raw values, ``without_space``, ``repr``."""

import json
import pickle

import pytest

from embed_data_graph import DatasetGraph, load_embed

BOTH = ("anon", "orig")


def magview_row(anon="P1", orig="M1", acc="A1", accession="X1"):
    return {"empi_anon": anon, "empi": orig, "acc_anon": acc, "accession": accession,
            "studydate_anon": "2019-01-01", "studydate": "2019-03-01", "numfind": 1, "asses": "B",
            "tissueden": 2}


def test_raw_projection_defaults_to_the_primary_and_anonymized_spaces():
    exam = load_embed(magview=[magview_row()], spaces=BOTH).graph.exam("A1")

    default = exam.source_values.to_dict()
    assert default == {"acc_anon": "A1", "studydate_anon": "2019-01-01", "tissueden": 2}
    both = exam.source_values.to_dict(spaces=BOTH)
    assert both == {**default, "accession": "X1", "studydate": "2019-03-01"}
    # Only the original columns: unclassified columns are never filtered by space.
    assert exam.source_values.to_dict(spaces=("orig",)) == {"tissueden": 2, "accession": "X1",
                                                            "studydate": "2019-03-01"}
    json.dumps(both)


def test_an_original_primary_graph_projects_both_spaces_by_default():
    graph = load_embed(magview=[magview_row()], spaces=BOTH, into=DatasetGraph(primary_space="orig")).graph
    exam = graph.exam("X1")

    assert exam.source_values.to_dict() == exam.source_values.to_dict(spaces=BOTH)
    assert "accession" in exam.source_values.to_dict()


def test_raw_projection_rejects_a_bare_string_and_unknown_spaces():
    values = load_embed(magview=[magview_row()]).graph.exam("A1").source_values

    with pytest.raises(TypeError, match="collection"):
        values.to_dict(spaces="orig")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="valid spaces"):
        values.to_dict(spaces=("phi",))  # type: ignore[arg-type]


def image_row(sop="1.1", orig_sop="ZZS1"):
    return {"anon_dicom_path": f"cohort1/P1/S/SE/{sop}.dcm", "orig_dicom_path": f"o/ZZM1/ZZST/ZZSE/{orig_sop}.dcm",
            "SOPInstanceUID_anon": sop, "SOPInstanceUID": orig_sop,
            "empi_anon": "P1", "PatientID": "ZZM1", "acc_anon": "A1", "AccessionNumber": "ZZX1"}


def both_space_graph():
    """Original values all contain ``ZZ`` (dates use 1901) so a pickle scan finds any that remain."""

    magview = [magview_row(orig="ZZM1", accession="ZZX1") | {"studydate": "1901-03-07"},
               # An unkeyed pathology row: kept as an unresolved snapshot of the whole row.
               magview_row(orig="ZZM1", acc="A2", accession="ZZX2") | {
                   "numfind": "x", "studydate": "1901-03-07", "procdate": "1901-04-04", "path1": "9"},
               # One anonymized accession with two originals: ambiguous_phi_pair with the candidates.
               magview_row(anon="P2", orig="ZZM2", acc="A3", accession="ZZX3a"),
               magview_row(anon="P2", orig="ZZM2", acc="A3", accession="ZZX3b") | {"numfind": 2}]
    report = load_embed(magview=magview, images=[image_row()], spaces=BOTH)
    load_embed(exams=[{"empi": "ZZM8", "accession": "ZZX8"}], into=report.graph, spaces=BOTH)
    return report.graph


def test_without_space_removes_original_identifiers_and_raw_values():
    graph = both_space_graph()
    assert graph.contains_phi and b"ZZ" in pickle.dumps(graph)
    assert {"ambiguous_phi_pair", "missing_primary_identity"} <= {issue.code for issue in graph.load_issues}

    shared = graph.without_space("orig")

    assert "contains_phi=True" in repr(graph)
    assert not shared.contains_phi and repr(shared).endswith("primary_space='anon', contains_phi=False)")
    blob = pickle.dumps(shared)
    assert b"ZZ" not in blob and b"1901" not in blob
    assert shared.patient("ZZM1", space="orig") is None and shared.exam("ZZX1", space="orig") is None
    assert shared.source_image("ZZS1", space="orig") is None
    exam, image = shared.exam("A1"), shared.image("1.1")
    assert list(exam.ids) == list(image.ids) == ["anon"]
    assert exam.source_values.to_dict(spaces=BOTH) == exam.source_values.to_dict()
    assert all(value.space != "orig" for value in image.source_values.values())
    # Issues about original identifiers go; the rest stay, row snapshots without original columns.
    codes = [issue.code for issue in shared.load_issues]
    assert "ambiguous_phi_pair" not in codes and "missing_primary_identity" not in codes
    assert "incomplete_pathology_identity" in codes and shared.unresolved_records
    # Keys, typed fields and the source graph are unchanged.
    assert [e.key for e in shared.exams] == [e.key for e in graph.exams]
    assert exam.exam_date == graph.exam("A1").exam_date
    assert graph.contains_phi and graph.exam("ZZX1", space="orig") is graph.exam("A1")


def test_without_space_applies_to_partitions_and_unpickled_graphs():
    graph = pickle.loads(pickle.dumps(both_space_graph()))
    parts = graph.partition(level="exam", key=lambda exam: exam.accession_number)

    assert parts["A1"].contains_phi
    for part in [graph, *parts.values()]:
        shared = part.without_space("orig")
        assert not shared.contains_phi and b"ZZ" not in pickle.dumps(shared)


def test_without_space_keeps_the_primary_space():
    graph = both_space_graph()
    with pytest.raises(ValueError, match="primary space"):
        graph.without_space("anon")
    with pytest.raises(ValueError, match="valid spaces"):
        graph.without_space("phi")  # type: ignore[arg-type]

    original = load_embed(magview=[magview_row()], spaces=BOTH, into=DatasetGraph(primary_space="orig")).graph
    keyed = original.without_space("anon")
    assert keyed.contains_phi and list(keyed.exam("X1").ids) == ["orig"]
    assert keyed.exam("A1", space="anon") is None


def test_keys_bound_to_original_columns_keep_the_phi_label():
    # The embed-roi-curation remap: original columns bound as the primary keys.
    columns = {"images": {"source_path": "orig_dicom_path", "source_sop_instance_uid": "SOPInstanceUID",
                          "patient_id": "PatientID", "accession": "AccessionNumber"}}
    graph = load_embed(images=[image_row()], columns=columns).graph

    shared = graph.without_space("orig")
    assert shared.contains_phi and shared.image("ZZS1") is not None
