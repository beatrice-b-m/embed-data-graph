"""Sentinel accessions drop only the exam link from context tables (D5, LOAD-12)."""

from embed_data_graph import load_embed

IMAGE = {"empi_anon": "P", "acc_anon": "999", "SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/d/cohort1/P/S/SE/1.2.3.dcm",
         "ImageLateralityFinal": "L", "ViewPosition": "CC", "ROI_coords": "[(1, 2, 10, 20)]"}


def test_image_with_sentinel_accession_loads_without_exam_link():
    report = load_embed(images=[IMAGE, dict(IMAGE, SOPInstanceUID_anon="1.2.4", anon_dicom_path="/d/cohort1/P/S/SE/1.2.4.dcm")])
    graph = report.graph
    assert len(graph.images) == 2 and graph.exams == ()
    assert all(image.accession_number is None for image in graph.images)
    assert len(graph.rois) == 2
    (issue,) = [i for i in report.issues if i.code == "invalid_accession_context"]
    assert issue.severity.value == "info" and dict(issue.context) == {"table": "images", "rows": 2}
    assert "invalid_accession" not in {i.code for i in report.issues}


def test_history_with_sentinel_accession_loads_without_context():
    report = load_embed(hormone_history=[{"empi_anon": "P", "acc_anon": "999", "type": "HRT", "code": "1"}])
    patient = report.graph.patient("P")
    assert len(patient.medication_history) == 1
    assert patient.medication_history[0].context_accession is None
    assert report.graph.exams == ()


def test_identity_tables_still_divert_sentinel_rows():
    report = load_embed(magview=[{"empi_anon": "P", "acc_anon": "999", "numfind": "1", "asses": "A"}])
    assert report.graph.exams == () and report.graph.findings == ()
    assert len(report.graph.patient("P").invalid_accession_records) == 1


def test_sentinel_rows_outside_a_subset_are_counted_once_per_table_at_info():
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1"}]).graph
    rows = [{"empi_anon": "Q", "acc_anon": "999", "numfind": "1"}] * 3
    report = load_embed(magview=rows, into=graph, parents="existing")
    outside = [i for i in report.issues if i.code == "rows_outside_graph"]
    assert [(i.severity.value, dict(i.context)) for i in outside] == [("info", {"table": "magview", "rows": 3})]
