"""Graph primary space, secondary-space lookups and moves between graphs."""

import pytest

from embed_data_graph import DatasetGraph, Patient, load_embed


def test_primary_space_is_validated_and_shown_by_contains_phi():
    assert DatasetGraph().primary_space == "anon" and not DatasetGraph().contains_phi
    assert DatasetGraph(primary_space="orig").contains_phi
    with pytest.raises(ValueError, match="primary_space"):
        DatasetGraph(primary_space="phi")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unknown space"):
        DatasetGraph().patient("P", space="phi")  # type: ignore[arg-type]


def test_a_detached_entity_lists_only_stored_spaces():
    assert dict(Patient("P1").ids) == {}


def test_an_entity_cannot_move_into_a_graph_keyed_in_its_secondary_space():
    rows = [{"empi_anon": "P1", "empi": "M1"}]
    patient = load_embed(patients=rows, spaces=("anon", "orig")).graph.patient("P1")

    with pytest.raises(ValueError, match="primary space"):
        DatasetGraph(primary_space="orig").register(patient)
    moved = DatasetGraph().register(patient)
    assert moved.graph.patient("M1", space="orig") is patient
    assert moved.graph.contains_phi
