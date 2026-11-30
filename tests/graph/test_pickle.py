"""Graphs survive pickle and deepcopy with working indexes (UX-8b)."""

import copy
import pickle

import pytest

from embed_data_graph import load_embed
from support.golden import COLLECTIONS, snapshot, tables


@pytest.fixture(params=["pickle", "deepcopy"])
def roundtrip(request):
    if request.param == "pickle":
        return lambda graph: pickle.loads(pickle.dumps(graph))
    return copy.deepcopy


def test_graph_with_load_issues_round_trips(roundtrip):
    report = load_embed(**tables())
    assert report.graph.load_issues  # every real load has issues
    copy_ = roundtrip(report.graph)
    assert copy_.load_issues == report.graph.load_issues
    for kind in COLLECTIONS:
        assert [e.to_dict() for e in getattr(copy_, kind)] == [e.to_dict() for e in getattr(report.graph, kind)]
    assert {n: copy_.records(n) for n in ("findings", "issues", "unresolved")} == \
        {n: report.graph.records(n) for n in ("findings", "issues", "unresolved")}
    assert all(e.graph is copy_ for kind in COLLECTIONS for e in getattr(copy_, kind))


def test_mutation_after_unpickling_updates_every_index(roundtrip):
    graph = roundtrip(load_embed(**tables()).graph)
    exam = graph.exam("A1")
    finding = exam.findings[0]
    graph.remove(finding)
    assert finding not in exam.findings
    exam.rekey(accession_number="A1x")
    assert graph.exam("A1x") is exam and graph.exam("A1") is None
    assert all(image.accession_number == "A1x" for image in exam.images)
    image = graph.images[0]
    assert graph.source_image(image.source_sop_instance_uid) is image


def test_partition_context_survives(roundtrip):
    part = load_embed(**tables()).graph.partition(level="exam", key=lambda e: e.accession_number)["A1"]
    copy_ = roundtrip(part)
    assert copy_.is_context(copy_.patient("P1"))
    assert not copy_.is_context(copy_.exam("A1"))


def test_snapshot_unchanged_by_pickling_issues():
    issues = load_embed(**tables()).issues
    assert pickle.loads(pickle.dumps(issues)) == issues
    assert snapshot()  # loading still works after the reduce hook
