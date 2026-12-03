"""to_dict(source=True) adds an entity's raw source values (CORE2-9)."""

import json

import pytest

from embed_data_graph import Exam, load_embed


def test_default_to_dict_is_unchanged():
    graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "20200102"}]).graph
    exam = graph.exam("A")
    assert "source_values" not in exam.to_dict()
    assert exam.to_dict(source=True) == {**exam.to_dict(), "source_values": exam.source_values.to_dict()}


def test_conflicts_and_spaces_follow_source_values_to_dict():
    rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1", "numfind": "1", "desc": "L"},
            {"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1", "numfind": "2", "desc": "R"}]
    graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
    exam = graph.exam("A1")
    exported = exam.to_dict(source=True)["source_values"]
    assert exported["desc"] == {"conflict": ["L", "R"]} and "accession" not in exported
    assert exam.to_dict(source=True, spaces=("anon", "orig"))["source_values"]["accession"] == "X1"
    json.dumps(graph.to_dict(source=True))


def test_graph_to_dict_forwards_source():
    graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "20200102"}]).graph
    assert graph.to_dict(source=True)["exam"] == [graph.exam("A").to_dict(source=True)]
    assert "source_values" not in graph.to_dict()["exam"][0]


def test_a_built_entity_exports_empty_source_values():
    assert Exam("A").to_dict(source=True)["source_values"] == {}


def test_spaces_without_source_raise():
    with pytest.raises(ValueError):
        Exam("A").to_dict(spaces=("anon",))
    with pytest.raises(ValueError):
        load_embed(exams=[{"acc_anon": "A"}]).graph.to_dict(spaces=("anon",))
