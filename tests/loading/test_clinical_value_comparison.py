"""Clinical values are compared after normalization, not as raw cells (LOAD-2)."""

from embed_data_graph import load_embed

ROW = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "procdate_anon": "2020-01-05", "type": "biopsy",
       "bside": "L", "path1": "IDC"}


def test_numeric_severity_in_two_dtypes_resolves_one_pathology():
    report = load_embed(pathology=[dict(ROW, path_severity=1)], magview=[dict(ROW, path_severity="1.0")])
    assert len(report.graph.pathology) == 1
    assert report.graph.pathology[0].severity == 1
    assert not report.graph.patient("P").unresolved_clinical_records
    assert "conflicting_clinical_values" not in {i.code for i in report.issues}


def test_registry_payload_numbers_and_text_do_not_conflict():
    rows = [{"empi_anon": "P", "cancer_outcome_registry_id": "7", "T_Stage": value} for value in (2, "2", 2.0)]
    report = load_embed(registry=rows)
    assert "conflicting_clinical_values" not in {i.code for i in report.issues}


def test_real_disagreement_still_conflicts():
    report = load_embed(pathology=[dict(ROW, path_severity=1)], magview=[dict(ROW, path_severity=3)])
    assert "ambiguous_pathology_identity" in {getattr(r, "reason", None) for r in report.graph.patient("P").unresolved_clinical_records} \
        or any(i.code == "conflicting_clinical_values" for i in report.issues)
