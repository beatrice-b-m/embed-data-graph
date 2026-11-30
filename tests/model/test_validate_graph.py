"""validate(graph) inspects every registered entity (UX-2)."""

from embed_data_graph import DatasetGraph, Exam, load_embed, validate


def test_graph_validation_reports_invalid_entities():
    graph = load_embed(exams=[{"acc_anon": "Z", "studydate_anon": "2999-01-01", "empi_anon": "P"}]).graph
    result = validate(graph)
    assert not result.valid
    assert [i.code for i in result.issues] == [i.code for i in validate(graph.exam("Z")).issues]


def test_graph_validation_reaches_entities_no_patient_owns():
    graph = DatasetGraph()
    graph.register(Exam("A", exam_date="not a date"))
    graph.register(Exam("B", exam_date="2999-01-01"))
    codes = sorted(i.code for i in validate(graph).issues)
    assert codes == ["date_format", "date_plausibility"]


def test_each_entity_is_checked_once():
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "studydate_anon": "2999-01-01"}]).graph
    codes = [i.code for i in validate(graph).issues]
    assert codes.count("date_plausibility") == 1


def test_valid_graph_and_empty_graph():
    assert validate(DatasetGraph()).valid
    assert validate(load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1"}]).graph).valid
