"""CORE-6: graph.get is typed by Level and rejects unknown kinds."""

import pytest

from embed_data_graph import DatasetGraph, Patient


def test_get_finds_by_exact_key():
    graph = DatasetGraph()
    patient = graph.register(Patient("P"))
    assert graph.get("patient", "P") is patient and graph.get("patient", "Q") is None


def test_unknown_kind_lists_the_kinds():
    with pytest.raises(ValueError, match="valid kinds: patient, exam, finding"):
        DatasetGraph().get("exams", "A")  # type: ignore[call-overload]
