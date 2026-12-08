"""A CSV header repeated inside the data never becomes an entity."""

from embed_data_graph import load_embed


def _header(*names):
    return {name: name for name in names}


def test_repeated_header_row_creates_no_image_exam_or_patient():
    rows = [
        {"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "I1", "anon_dicom_path": "root/P1/S/SE/I1.dcm"},
        _header("empi_anon", "acc_anon", "anon_dicom_path"),
    ]
    report = load_embed(images=rows, magview=[_header("empi_anon", "acc_anon", "numfind")])
    graph = report.graph
    assert [image.image_id for image in graph.images] == ["I1"]
    assert [exam.accession_number for exam in graph.exams] == ["A1"]
    assert [patient.patient_id for patient in graph.patients] == ["P1"]
    found = {issue.context["table"]: issue for issue in report.issues if issue.code == "repeated_header_rows"}
    assert found["images"].context["rows"] == 1 and found["images"].context["ordinals"] == (1,)
    assert found["magview"].context["rows"] == 1
    assert report.counts["images"].rows == 2


def test_a_row_with_one_real_value_is_not_a_header():
    row = {"empi_anon": "empi_anon", "acc_anon": "A1"}
    report = load_embed(exams=[row])
    assert report.graph.exam("A1") is not None
    assert not [issue for issue in report.issues if issue.code == "repeated_header_rows"]
