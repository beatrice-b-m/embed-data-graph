"""Populated values that cannot be parsed are reported, not silently nulled (LOAD-3)."""

from embed_data_graph import load_embed


def test_unparseable_numbers_become_unknown_with_one_warning_per_field():
    report = load_embed(magview=[
        {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "age_at_study_anon": "fifty", "total_L_find": "two"},
        {"empi_anon": "P", "acc_anon": "A", "numfind": "2", "age_at_study_anon": "fifty"},
    ])
    exam = report.graph.exam("A")
    assert exam.patient_age is None and exam.total_left_findings is None
    parsed = [i for i in report.issues if i.code == "value_parse"]
    assert {(i.context["grain"], i.context["field"], i.context["value"]) for i in parsed} == {
        ("exam", "patient_age", "fifty"), ("exam", "total_left_findings", "two")}
    assert all(i.severity.value == "warning" and i.context["identity"] == "A" for i in parsed)


def test_refresh_with_unparseable_value_is_reported():
    graph = load_embed(exams=[{"acc_anon": "A", "age_at_study_anon": 55}]).graph
    report = load_embed(exams=[{"acc_anon": "A", "age_at_study_anon": "n/a"}], into=graph)
    assert graph.exam("A").patient_age is None
    assert [i.context["field"] for i in report.issues if i.code == "value_parse"] == ["patient_age"]


def test_value_parse_issues_follow_their_entity_into_partitions():
    report = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "age_at_study_anon": "x"}])
    part = report.graph.partition(level="patient", key=lambda p: p.patient_id)["P"]
    assert any(i.code == "value_parse" for i in part.load_issues)


def test_unreadable_pathology_report_and_registry_diagnosis_dates_are_reported_at_load():
    report = load_embed(
        pathology=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "type": "B", "procdate_anon": "2020-01-01", "bside": "L",
                    "pdate_anon": "soon", "path1": "IDC"}],
        registry=[{"empi_anon": "P", "TUMOR_RECORD_NUMBER": "1", "DATE_OF_DIAGNOSIS_ANON": "2020-13-45"},
                  {"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": "later"}],
    )
    graph = report.graph
    (pathology,) = graph.pathology
    assert pathology.report_documented_date is None
    assert pathology.source_values["pdate_anon"].value == "soon"
    (entry,) = graph.registry_entries
    assert entry.diagnosis_date is None and entry.payload["diagnosis_date"] == "2020-13-45"
    parsed = {(i.context["grain"], i.context["field"], i.context["value"], i.subject[0])
              for i in report.issues if i.code == "value_parse"}
    assert parsed == {("pathology", "report_documented_date", "soon", "pathology"),
                      ("registry", "diagnosis_date", "2020-13-45", "registry"),
                      ("registry", "diagnosis_date", "later", "patient")}


def test_unresolved_record_dates_are_reported_at_load_on_their_record():
    graph = load_embed(pathology=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "pdate_anon": "bad",
                                   "path_severity": 0}]).graph
    (record,) = [r for r in graph.records("unresolved") if r["kind"] == "pathology"]
    issues = [r for r in graph.records("issues") if r["entity_key"] == record["record_key"] and r["code"] == "value_parse"]
    assert [r["field"] for r in issues] == ["report_documented_date"]
