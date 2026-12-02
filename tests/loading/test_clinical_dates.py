"""Loading, validation, as-of lookups and projection share one date grammar (D2)."""

from datetime import date

import pytest

from embed_data_graph import load_embed, validate


def _graph(study_date):
    return load_embed(
        magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "studydate_anon": study_date, "GENDER_DESC": "F"}],
        hormone_history=[{"empi_anon": "P", "acc_anon": "A", "type": "HRT", "code": "1"}],
    ).graph


@pytest.mark.parametrize("study_date", ["2020-03-04", "20200304", "03/04/2020"])
def test_every_date_form_anchors_history_and_attributes(study_date):
    graph = _graph(study_date)
    patient = graph.patient("P")
    assert patient.history_known_on(patient.medication_history[0]) == date(2020, 3, 4)
    assert len(patient.history_as_of(date(2020, 3, 4))) == 1
    assert patient.attribute_as_of("sex", date(2020, 3, 4)) is not None
    assert "date_format" not in {i.code for i in validate(graph.exam("A")).issues}


def test_as_of_accepts_clinical_date_text():
    patient = _graph("2020-03-04").patient("P")
    assert len(patient.history_as_of("2020-03-04")) == 1
    assert patient.history_as_of("03/03/2020") == ()
    assert patient.attribute_as_of("sex", "20200304") == patient.attribute_as_of("sex", date(2020, 3, 4))
    with pytest.raises(ValueError):
        patient.history_as_of("next week")


def test_unsupported_date_text_is_flagged_and_not_projected():
    graph = _graph("2020-W10-3")
    (parse,) = [i for i in graph.load_issues if i.code == "value_parse" and i.context["field"] == "exam_date"]
    assert parse.subject == ("exam", "A") and parse.context["value"] == "2020-W10-3"
    assert graph.exam("A").exam_date is None
    assert graph.exam("A").source_values.raw("studydate_anon") == "2020-W10-3"
    assert graph.records("exams")[0]["exam_date"] is None


@pytest.mark.parametrize("study_date", ["2020-03-04", "20200304", "03/04/2020", "2020-03-04 00:00:00"])
def test_exam_date_is_the_reported_day_as_iso_text(study_date):
    """S3-014: every date form gives one ISO day, so parquet and CSV reads agree."""

    assert _graph(study_date).exam("A").exam_date == "2020-03-04"


def test_pathology_report_and_registry_diagnosis_dates_are_iso_days():
    """S3-014: every bound clinical date reads through the shared grammar."""

    row = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "procdate_anon": "2020-01-05", "type": "biopsy",
           "bside": "L", "path1": "IDC", "pdate_anon": "2020-01-07 00:00:00"}
    (bundle,) = load_embed(magview=[row]).graph.pathology
    assert bundle.report_documented_date == "2020-01-07"
    registry = load_embed(registry=[{"empi_anon": "P", "TUMOR_RECORD_NUMBER": 1,
                                     "DATE_OF_DIAGNOSIS_ANON": "20200109"}]).graph.registry_entry("P", "1")
    assert registry.diagnosis_date == "2020-01-09"
