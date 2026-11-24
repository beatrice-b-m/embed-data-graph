"""TAB-11: DataFrame calls explain how to get pandas."""

import sys

import pytest

from embed_data_graph import DatasetGraph


def test_missing_pandas_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "pandas", None)
    graph = DatasetGraph()
    for call in (lambda: graph.table("exams"), lambda: graph.tables(["exams"])):
        with pytest.raises(ImportError, match=r"embed-data-graph\[pandas\]"):
            call()
    assert graph.records("exams") == []
