"""One procedure date gives one procedure identity in every input form (LOAD-1)."""

from datetime import datetime

import pytest

from embed_data_graph import load_embed

BASE = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "type": "biopsy", "bside": "L"}


@pytest.mark.parametrize("narrow_date", [datetime(2020, 1, 5), "20200105", "01/05/2020", "2020-01-05T09:30:00"])
def test_typed_and_text_dates_share_one_procedure(narrow_date):
    report = load_embed(procedures=[dict(BASE, procdate_anon=narrow_date)],
                        magview=[dict(BASE, procdate_anon="2020-01-05", path1="ADH")])
    graph = report.graph
    assert [p.identity.performed_date for p in graph.procedures] == ["2020-01-05"]
    assert len(graph.procedure(graph.procedures[0].identity).pathology) == 1
    assert not [i for i in report.issues if i.code == "value_parse"]


def test_unparseable_procedure_date_keeps_text_identity_and_warns_once():
    row = dict(BASE, procdate_anon="sometime in 2020", path1="ADH")
    report = load_embed(procedures=[row], pathology=[row])
    assert [p.identity.performed_date for p in report.graph.procedures] == ["sometime in 2020"]
    parsed = [i for i in report.issues if i.code == "value_parse"]
    assert len(parsed) == 1
    assert parsed[0].context["field"] == "performed_date" and parsed[0].context["grain"] == "procedure"


def test_unresolved_procedure_record_shows_the_canonical_day():
    report = load_embed(procedures=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "procdate_anon": "20200105"}])
    (record,) = report.graph.patient("P").unresolved_clinical_records
    assert record.performed_date == "2020-01-05"
