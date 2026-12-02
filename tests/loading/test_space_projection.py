"""Space-aware projection (C11): ``spaces=`` on raw values, ``without_space``, ``repr``."""

import json

import pytest

from embed_data_graph import DatasetGraph, load_embed

BOTH = ("anon", "orig")


def magview_row(anon="P1", orig="M1", acc="A1", accession="X1"):
    return {"empi_anon": anon, "empi": orig, "acc_anon": acc, "accession": accession,
            "studydate_anon": "2019-01-01", "studydate": "2019-03-01", "numfind": 1, "asses": "B",
            "tissueden": 2}


def test_raw_projection_defaults_to_the_primary_and_anonymized_spaces():
    exam = load_embed(magview=[magview_row()], spaces=BOTH).graph.exam("A1")

    default = exam.source_values.to_dict()
    assert default == {"acc_anon": "A1", "studydate_anon": "2019-01-01", "tissueden": 2}
    both = exam.source_values.to_dict(spaces=BOTH)
    assert both == {**default, "accession": "X1", "studydate": "2019-03-01"}
    # Only the original columns: unclassified columns are never filtered by space.
    assert exam.source_values.to_dict(spaces=("orig",)) == {"tissueden": 2, "accession": "X1",
                                                            "studydate": "2019-03-01"}
    json.dumps(both)


def test_an_original_primary_graph_projects_both_spaces_by_default():
    graph = load_embed(magview=[magview_row()], spaces=BOTH, into=DatasetGraph(primary_space="orig")).graph
    exam = graph.exam("X1")

    assert exam.source_values.to_dict() == exam.source_values.to_dict(spaces=BOTH)
    assert "accession" in exam.source_values.to_dict()


def test_raw_projection_rejects_a_bare_string_and_unknown_spaces():
    values = load_embed(magview=[magview_row()]).graph.exam("A1").source_values

    with pytest.raises(TypeError, match="collection"):
        values.to_dict(spaces="orig")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="valid spaces"):
        values.to_dict(spaces=("phi",))  # type: ignore[arg-type]
