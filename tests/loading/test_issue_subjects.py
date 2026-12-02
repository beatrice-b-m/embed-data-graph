"""C6: MagView location, duplicate-finding and image issues name their entity."""

from embed_data_graph import load_embed


def subjects(report, code):
    return [issue.subject for issue in report.issues if issue.code == code]


def test_magview_location_and_duplicate_finding_issues_have_subjects():
    report = load_embed(magview=[
        {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "location": "UO"},
        {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "R"},
    ])
    assert subjects(report, "duplicate_finding_number") == [("exam", "A")]
    (subject,) = subjects(report, "unknown_location_code")
    kind, key = subject
    assert kind == "finding" and report.graph.get("finding", key) is not None


def test_image_issues_name_the_image():
    report = load_embed(images=[
        {"anon_dicom_path": "cohort1/P1/S/SE/U1.dcm", "empi_anon": "P2", "Rows": "tall"},
        {"anon_dicom_path": "/x/U2.dcm", "SOPInstanceUID": "U3"},
    ], columns={"images": {"source_sop_instance_uid": "SOPInstanceUID"}})
    assert subjects(report, "source_patient_path_mismatch") == [("image", "U1")]
    assert subjects(report, "image_numeric_parse") == [("image", "U1")]
    assert subjects(report, "source_sop_path_mismatch") == [("image", "U3")]
