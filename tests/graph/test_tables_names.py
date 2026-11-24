"""TAB-1: tables(names=) builds one snapshot of the requested tables."""

import pandas as pd
import pytest

from embed_data_graph import load_embed
from embed_data_graph.core.tabular import TABLE_NAMES

MAGVIEW = [
    {"empi_anon": "P1", "acc_anon": "A1", "study_date_anon": "2020-01-02", "numfind": "1", "side": "L",
     "asses": "B", "procdate_anon": "2020-01-05", "type": "B", "bside": "L", "path_severity": "4"},
    {"empi_anon": "P1", "acc_anon": "A2", "study_date_anon": "2021-01-02", "numfind": None, "side": None, "asses": "N"},
]


@pytest.fixture
def graph():
    return load_embed(magview=MAGVIEW).graph


def test_requested_tables_equal_single_table_calls(graph):
    names = ["unresolved", "exams", "issues", "pathology_procedures"]
    batch = graph.tables(names)
    assert list(batch) == names
    for name in names:
        pd.testing.assert_frame_equal(batch[name], graph.table(name))


def test_default_builds_every_table_in_order(graph):
    assert tuple(graph.tables()) == TABLE_NAMES


def test_duplicates_collapse_and_bad_input_raises(graph):
    assert list(graph.tables(["exams", "exams"])) == ["exams"]
    with pytest.raises(ValueError, match="valid names"):
        graph.tables(["exam"])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        graph.tables("exams")  # type: ignore[arg-type]


def test_selection_accepts_names(graph):
    selection = graph.select(level="patient", predicate=lambda patient: True)
    batch = selection.tables(["findings"])
    pd.testing.assert_frame_equal(batch["findings"], selection.table("findings"))
