"""to_dict() output is JSON-safe for every entity and record type (UX-8a)."""

import json
from datetime import date, datetime

import pytest

from embed_data_graph import load_embed
from embed_data_graph.core.entity import plain_value
from support.golden import COLLECTIONS, tables


def test_plain_value_converts_dates_nulls_and_numpy_scalars():
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    assert plain_value(date(2020, 1, 2)) == "2020-01-02"
    assert plain_value(datetime(2020, 1, 2, 3, 4)) == "2020-01-02T03:04:00"
    assert plain_value(pd.Timestamp("2020-01-02")) == "2020-01-02T00:00:00"
    assert plain_value([float("nan"), pd.NaT, pd.NA, None]) == [None, None, None, None]
    assert plain_value({date(2020, 1, 2): np.int64(3), "x": np.float64(1.5)}) == {"2020-01-02": 3, "x": 1.5}


def test_every_entity_and_record_serializes_from_typed_inputs():
    pd = pytest.importorskip("pandas")
    typed = {name: pd.DataFrame(rows) for name, rows in tables().items()}
    typed["magview"]["studydate_anon"] = pd.to_datetime(typed["magview"]["studydate_anon"])
    typed["magview"]["procdate_anon"] = pd.to_datetime(typed["magview"]["procdate_anon"])
    typed["registry"]["DATE_OF_DIAGNOSIS_ANON"] = pd.to_datetime(typed["registry"]["DATE_OF_DIAGNOSIS_ANON"])
    graph = load_embed(**typed).graph
    for kind in COLLECTIONS:
        for entity in getattr(graph, kind):
            json.dumps(entity.to_dict())
    for patient in graph.patients:
        for record in (*patient.unresolved_clinical_records, *patient.invalid_accession_records):
            json.dumps(plain_value(record))
