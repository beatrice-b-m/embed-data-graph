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
