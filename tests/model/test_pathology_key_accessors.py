"""MODEL-9: public accessors over the Pathology tagged-tuple key."""

import pytest

from embed_data_graph import Pathology
from embed_data_graph.clinical.procedures import ProcedureIdentity


def test_record_keyed_bundle():
    bundle = Pathology(patient_id="P1", record_id="r1")
    assert (bundle.patient_id, bundle.record_id, bundle.procedure_identity) == ("P1", "r1", None)


def test_procedure_keyed_bundle():
    procedure = ProcedureIdentity("P2", "2020-01-02", "B", "L")
    bundle = Pathology(("procedure", procedure))
    assert (bundle.patient_id, bundle.record_id, bundle.procedure_identity) == ("P2", None, procedure)


def test_other_identities_decode_to_none():
    bundle = Pathology("opaque")
    assert (bundle.patient_id, bundle.record_id, bundle.procedure_identity) == (None, None, None)


def test_accessors_are_read_only():
    bundle = Pathology(patient_id="P1", record_id="r1")
    with pytest.raises(AttributeError):
        bundle.patient_id = "P9"  # type: ignore[misc]
