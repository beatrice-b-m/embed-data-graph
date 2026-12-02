"""Clinical values are compared after normalization, not as raw cells (LOAD-2)."""

from embed_data_graph import load_embed

ROW = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "procdate_anon": "2020-01-05", "type": "biopsy",
       "bside": "L", "path1": "IDC"}


def test_numeric_severity_in_two_dtypes_resolves_one_pathology():
    report = load_embed(pathology=[dict(ROW, path_severity=1)], magview=[dict(ROW, path_severity="1.0")])
    assert len(report.graph.pathology) == 1
    assert report.graph.pathology[0].severity == 1
    assert not report.graph.patient("P").unresolved_clinical_records
    assert "conflicting_value" not in {i.code for i in report.issues}


def test_registry_payload_numbers_and_text_do_not_conflict():
    rows = [{"empi_anon": "P", "cancer_outcome_registry_id": "7", "TUMOR_RECORD_NUMBER": 1, "T_Stage": value}
            for value in (2, "2", 2.0)]
    report = load_embed(registry=rows)
    assert "conflicting_value" not in {i.code for i in report.issues}
    assert report.graph.registry_entry("P", "1").t_stage is not None


def test_real_disagreement_still_conflicts():
    report = load_embed(pathology=[dict(ROW, path_severity=1)], magview=[dict(ROW, path_severity=3)])
    conflict = next(i for i in report.issues if i.code == "conflicting_value")
    assert conflict.context["field"] == "severity"


def test_float_text_codes_decode_like_whole_numbers():
    """S3-001: ``"3.0"`` text is the code ``3``, not an unknown code in conflict with it."""

    rows = [{"acc_anon": "A", "empi_anon": "P", "tissueden": value} for value in (3, "3.0")]
    report = load_embed(exams=rows)
    assert "conflicting_value" not in {i.code for i in report.issues}
    density = report.graph.exam("A").density
    assert density.code == "3" and density.meaning is not None
