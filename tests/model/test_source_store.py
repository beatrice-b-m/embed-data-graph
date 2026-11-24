"""C1 / CORE2-2: the raw source-value store on entities."""

import copy
import json
import pickle

import pytest

from embed_data_graph import Conflict, DatasetGraph, Exam, Patient, Provenance, SourceValues
from embed_data_graph.core.source_store import ABSENT, LayoutPool, Segment, SourceConflictError, put_segment


def prov(table, load=1, release=None):
    return Provenance(table, release, "demo", load)


def test_built_entities_have_no_source_values():
    assert len(Exam("A").source_values) == 0 and "acc_anon" not in Exam("A").source_values


def test_segments_merge_by_column_with_conflicts_and_nulls():
    pool = LayoutPool()
    magview = Segment(prov("magview"), pool.layout([("acc_anon", "anon"), ("side", None), ("note", None)]),
                      ("A", "L", None))
    findings = Segment(prov("findings", 2), pool.layout([("side", None), ("note", None), ("numfind", None)]),
                       ("R", "kept", ABSENT))
    values = SourceValues((magview, findings))
    assert list(values) == ["acc_anon", "side", "note"]
    assert values["acc_anon"].space == "anon" and values.raw("acc_anon") == "A"
    assert values["note"].value == "kept" and values["note"].conflict is None  # null yields
    assert values["side"].conflict == Conflict(("L", "R"))
    assert [p.table for p in values["side"].provenance] == ["magview", "findings"]
    with pytest.raises(SourceConflictError):
        values.raw("side")
    assert values.raw("missing", 0) == 0
    assert dict(values.by_segment()[1][1]) == {"side": "R", "note": "kept"}
    assert values.where(table="findings").raw("side") == "R"
    assert list(values.where(space="anon")) == ["acc_anon"]
    assert json.loads(json.dumps(values.to_dict()))["side"] == {"conflict": ["L", "R"]}


def test_segment_conflicts_survive_and_reloads_replace_by_scope():
    pool = LayoutPool()
    layout = pool.layout([("side", None)])
    first = Segment(prov("magview"), layout, (Conflict(("L", "R")),))
    assert SourceValues((first,))["side"].conflict == Conflict(("L", "R"))
    again = Segment(prov("magview", 3), layout, ("L",))
    other = Segment(prov("magview", 4, release="v2"), layout, ("L",))
    segments = put_segment(put_segment(put_segment((), first), other), again)
    assert segments == (again, other)


def test_layouts_are_shared_and_survive_copies():
    pool = LayoutPool()
    graph = DatasetGraph()
    patient = graph.register(Patient("P"))
    exams = [patient.add_exam(Exam(f"A{i}")) for i in range(3)]
    for i, exam in enumerate(exams):
        layout = pool.layout([("acc_anon", "anon"), ("PatientAge", None)])
        exam._source_segments = (Segment(prov("images"), layout, (f"A{i}", 50 + i)),)
    assert len(pool) == 1 and exams[0]._source_segments[0].layout is exams[2]._source_segments[0].layout
    for copied in (pickle.loads(pickle.dumps(graph)), copy.deepcopy(graph), graph.partition(level="patient", key=lambda p: 0)[0]):
        found = [copied.exam(f"A{i}") for i in range(3)]
        assert [e.source_values.raw("PatientAge") for e in found] == [50, 51, 52]
        assert found[0]._source_segments[0].layout is found[1]._source_segments[0].layout
