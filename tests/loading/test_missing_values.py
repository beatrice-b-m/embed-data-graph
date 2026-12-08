"""NaN, pd.NA, NaT and blank strings are missing values in every table."""

import numpy as np
import pandas as pd
import pytest

from embed_data_graph import Laterality, load_embed

MISSING = [None, float("nan"), np.nan, pd.NA, pd.NaT, "", "   "]


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_identity_rejects_the_row(missing):
    report = load_embed(exams=[{"acc_anon": missing, "desc": "x"}])

    assert not report.graph.exams
    assert "missing_exam_identity" in {issue.code for issue in report.issues}


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_field_is_a_supplied_null_in_refresh_and_ignored_by_merge(missing):
    graph = load_embed(exams=[{"acc_anon": "A1", "desc": "screen"}]).graph

    load_embed(exams=[{"acc_anon": "A1", "desc": missing}], into=graph, mode="merge")
    assert graph.exam("A1").description == "screen"
    load_embed(exams=[{"acc_anon": "A1", "desc": missing}], into=graph)
    assert graph.exam("A1").description is None


def test_float_identifiers_from_dataframes_match_integer_ones():
    frame = pd.DataFrame([{"empi_anon": 1.0, "acc_anon": 7.0, "numfind": 1.0, "side": "L"}])
    graph = load_embed(magview=frame).graph

    assert graph.finding("7", "1") is not None and graph.patient("1") is not None


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_procedure_side_keeps_the_procedure_with_unknown_laterality(missing):
    # #59: a procedure without a side is kept, so its pathology is not lost.
    report = load_embed(
        procedures=[{"empi_anon": "P", "procdate_anon": "2020-01-01", "type": "B", "bside": missing, "acc_anon": "A"}]
    )

    (procedure,) = report.graph.procedures
    assert procedure.identity.laterality is Laterality.UNKNOWN
    codes = {issue.code for issue in report.issues}
    assert "unknown_procedure_laterality" in codes and "incomplete_procedure_identity" not in codes


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_history_flag_is_unknown_not_no(missing):
    graph = load_embed(hormone_history=[{"empi_anon": "P", "type": "H", "code": "ESTRO", "current": missing}]).graph

    (history,) = graph.patient("P").medication_history
    assert history.current is None


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_context_date_leaves_a_patient_observation_undated(missing):
    report = load_embed(patients=[
        {"empi_anon": "P", "acc_anon": "A1", "studydate_anon": pd.Timestamp("2020-01-02"), "race": "X"},
        {"empi_anon": "P", "acc_anon": "A2", "studydate_anon": missing, "race": "X"},
    ])

    dates = {item.accession_number: item.context_date for item in report.graph.patient("P").attribute_history("race")}
    assert dates == {"A1": pd.Timestamp("2020-01-02").date(), "A2": None}


@pytest.mark.parametrize("missing", MISSING, ids=repr)
def test_missing_measurement_date_never_dates_a_body_measurement(missing):
    frame = pd.DataFrame([
        {"empi_anon": "P", "collection_date_anon": pd.Timestamp("2020-01-02"), "weight_pounds": 150.0},
        {"empi_anon": "P", "collection_date_anon": missing, "weight_pounds": 151.0},
    ])
    patient = load_embed(body_measurements=frame).graph.patient("P")

    assert {item.context_date for item in patient.attribute_history("weight_pounds")} == {
        pd.Timestamp("2020-01-02").date(), None,
    }
    assert patient.attribute_as_of("weight_pounds", pd.Timestamp("2021-01-01").date()) == 150


def test_zero_life_event_ages_are_not_reported_and_zero_live_births_is_real():
    """K7: EMBED writes 0 for an unreported menarche, menopause or pregnancy age."""

    row = {"empi_anon": "P", "acc_anon": "A", "studydate_anon": "2020-01-02", "menarcheage_anon": 0,
           "menopauseage_anon": "0.0", "pregnancyage_anon": 31, "livebirths": 0}
    report = load_embed(magview=[row])
    patient = report.graph.patient("P")
    values = {item.attribute: item.value for item in patient.attribute_observations}
    assert values["menarche_age"] is None and values["menopause_age"] is None
    assert (values["pregnancy_age"], values["live_births"]) == (31, 0)
    assert "value_parse" not in {issue.code for issue in report.issues}
    assert report.graph.exam("A").source_values.raw("menarcheage_anon") == 0


def test_unknown_and_not_recorded_stay_distinct():
    rows = [{"empi_anon": "P", "acc_anon": "A", "studydate_anon": "2020-01-02", "race": "Unknown"},
            {"empi_anon": "P", "acc_anon": "B", "studydate_anon": "2021-01-02", "race": "Not Recorded"}]
    patient = load_embed(magview=rows).graph.patient("P")
    assert [item.value for item in patient.attribute_history("race")] == ["Unknown", "Not Recorded"]
    assert patient.race is None  # two different answers, not one merged null
