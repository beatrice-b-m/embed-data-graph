"""exam_pathology: the one resolved link table, equal to exam.pathology (UX-6)."""

from embed_data_graph import load_embed
from embed_data_graph.core.tabular import _encode
from support.golden import tables


def _pairs(graph):
    return {(row["source_key"], row["target_key"]) for row in graph.records("exam_pathology")}


def test_exam_pathology_matches_exam_pathology_for_every_exam():
    graph = load_embed(**tables()).graph
    expected = {(_encode(exam.key), _encode(item.key)) for exam in graph.exams for item in exam.pathology}
    assert expected and _pairs(graph) == expected
    assert list(graph.table_schema("exam_pathology").columns) == ["source_key", "target_key"]


def test_exam_pathology_resolves_through_procedure_and_finding():
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "side": "L", "asses": "S",
                                 "studydate_anon": "2020-01-01", "type": "B", "procdate_anon": "2020-01-05",
                                 "bside": "L", "path1": "IDC"}]).graph
    (pathology,) = graph.pathology
    assert _pairs(graph) == {(_encode("A"), _encode(pathology.key))}
    # The supplied link tables need the three-way join this table replaces.
    assert graph.records("pathology_exams") == []


def test_exam_pathology_in_a_selection_keeps_only_member_pairs():
    graph = load_embed(**tables()).graph
    part = graph.select(level="patient", predicate=lambda p: p.patient_id == "P2")
    assert part.records("exam_pathology") == []
    full = graph.select(level="patient", predicate=lambda p: True)
    assert full.records("exam_pathology") == graph.records("exam_pathology")
