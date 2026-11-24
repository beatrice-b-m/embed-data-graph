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
    assert "date_format" in {i.code for i in validate(graph.exam("A")).issues}
    assert graph.records("exams")[0]["exam_date"] is None
