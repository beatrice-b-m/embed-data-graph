"""TAB-8 / UX-5: one typed list of projection table names."""

import pytest

from embed_data_graph import DatasetGraph
from embed_data_graph.core.tabular import TABLE_NAMES, project


def test_table_names_are_exactly_the_projected_tables():
    assert tuple(project(DatasetGraph())) == TABLE_NAMES
    assert len(TABLE_NAMES) == len(set(TABLE_NAMES)) == 21


def test_unknown_table_lists_the_valid_names():
    with pytest.raises(ValueError, match="valid names: patients, exams"):
        DatasetGraph().records("exam")  # type: ignore[arg-type]
