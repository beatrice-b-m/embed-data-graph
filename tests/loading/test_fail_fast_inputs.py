"""Likely mistakes raise instead of silently loading or finding nothing (UX-4a/b)."""

from pathlib import Path

import pytest

from embed_data_graph import Laterality, load_embed


@pytest.mark.parametrize("value", ["exams.csv", Path("exams.csv"), b"exams.csv"])
def test_paths_and_text_are_rejected(value):
    with pytest.raises(TypeError, match="does not read files"):
        load_embed(exams=value)


def test_single_mapping_is_rejected():
    with pytest.raises(TypeError, match="single mapping"):
        load_embed(magview={"empi_anon": "P", "acc_anon": "A"})


def test_procedure_lookup_accepts_a_plain_tuple_and_rejects_other_values():
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "procdate_anon": "2020-01-05", "type": "biopsy", "bside": "L"}
    graph = load_embed(procedures=[row]).graph
    procedure = graph.procedures[0]
    identity = procedure.identity
    as_tuple = (identity.patient_id, identity.performed_date, identity.procedure_type, Laterality.LEFT)
    assert graph.procedure(as_tuple) is procedure
    with pytest.raises(TypeError):
        graph.procedure("P")
