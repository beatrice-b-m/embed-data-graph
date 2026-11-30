"""UX-3: missing-identity issues name the physical column that was empty."""

from embed_data_graph import load_embed


def _issue(report, code):
    return next(issue for issue in report.issues if issue.code == code)


def test_exam_row_without_accession_names_its_column():
    issue = _issue(load_embed(exams=[{"empi_anon": "P1"}]), "missing_exam_identity")
    assert issue.context["missing_fields"] == ("accession",)
    assert issue.context["columns"] == {"accession": "acc_anon"} and "acc_anon" in issue.message


def test_custom_binding_is_reported_not_the_default():
    report = load_embed(exams=[{"MY_ACC": None}], columns={"exams": {"accession": "MY_ACC"}})
    assert _issue(report, "missing_exam_identity").context["columns"] == {"accession": "MY_ACC"}


def test_incomplete_procedure_names_missing_parts():
    row = {"empi_anon": "P1", "acc_anon": "A1", "numfind": "1", "type": "B", "bside": "L"}
    issue = _issue(load_embed(procedures=[row]), "incomplete_procedure_identity")
    assert issue.context["missing_fields"] == ("performed_date",)
    assert issue.context["columns"] == {"performed_date": "procdate_anon"}


def test_unkeyed_finding_and_registry():
    report = load_embed(magview=[{"empi_anon": "P1", "acc_anon": "A1", "asses": "B"}])
    assert _issue(report, "missing_finding_identity").context["columns"] == {"finding_number": "numfind"}
    registry = _issue(load_embed(registry=[{"REGISTRY_ID": "R"}]), "incomplete_registry_identity")
    assert registry.context["missing_fields"] == ("patient_id",)
