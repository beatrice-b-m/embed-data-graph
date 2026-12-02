"""The shared clinical date grammar (D2)."""

from datetime import date, datetime

import pytest

from embed_data_graph.core.dates import parse_clinical_date, parse_clinical_day


@pytest.mark.parametrize("value", [
    "2020-03-04", " 2020-03-04 ", "20200304", "20200304.0", 20200304, 20200304.0, "03/04/2020", "3/4/2020",
    date(2020, 3, 4), datetime(2020, 3, 4, 13, 5), "2020-03-04T13:05:00", "2020-03-04 13:05",
])
def test_every_supported_form_reports_the_same_day(value):
    assert parse_clinical_day(value) == date(2020, 3, 4)


@pytest.mark.parametrize("value", [
    None, "", "  ", float("nan"), "2020-W01-1", "2020-13-01", "2020-02-30", "13/40/2020", "March 4",
    "2020-03", 2020, 1.5, True, object(),
])
def test_missing_and_unsupported_values_are_none(value):
    assert parse_clinical_day(value) is None
    assert parse_clinical_date(value) is None


def test_offset_timestamp_keeps_reported_day_and_utc_instant():
    text = "2020-01-02T23:30:00-05:00"
    assert parse_clinical_day(text) == date(2020, 1, 2)
    assert parse_clinical_date(text) == datetime(2020, 1, 3, 4, 30)
    assert parse_clinical_date("2020-01-02T10:00:00Z") == datetime(2020, 1, 2, 10, 0)
    assert parse_clinical_date("2020-01-02T10:00:00.250+0130") == datetime(2020, 1, 2, 8, 30, 0, 250000)


def test_pandas_values():
    pd = pytest.importorskip("pandas")
    assert parse_clinical_day(pd.Timestamp("2020-03-04 22:00", tz="America/New_York")) == date(2020, 3, 4)
    assert parse_clinical_date(pd.Timestamp("2020-03-04 22:00")) == datetime(2020, 3, 4, 22, 0)
    assert parse_clinical_day(pd.NaT) is None
    assert parse_clinical_day(pd.NA) is None
    np = pytest.importorskip("numpy")
    assert parse_clinical_day(np.int64(20200304)) == date(2020, 3, 4)
