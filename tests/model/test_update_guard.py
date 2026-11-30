"""update() rejects unknown names unless allow_new=True (D6, UX-4d)."""

import pytest

from embed_data_graph import DatasetGraph, Exam, Patient


@pytest.mark.parametrize("registered", [True, False])
@pytest.mark.parametrize("entity_type", [Exam, Patient])
def test_typo_raises_and_changes_nothing(registered, entity_type):
    entity = entity_type("X")
    if registered:
        DatasetGraph().register(entity)
    with pytest.raises(ValueError, match="descripton"):
        entity.update(descripton="screening")
    assert not hasattr(entity, "descripton")


@pytest.mark.parametrize("registered", [True, False])
def test_allow_new_adds_a_consumer_attribute_and_it_stays_updatable(registered):
    exam = Exam("A")
    if registered:
        DatasetGraph().register(exam)
    exam.update(allow_new=True, reviewer="BB")
    assert exam.reviewer == "BB"
    exam.update(reviewer="CC")
    assert exam.reviewer == "CC"


def test_declared_fields_and_graph_update_still_work():
    graph = DatasetGraph()
    exam = graph.register(Exam("A"))
    graph.update(exam, description="diagnostic")
    assert exam.description == "diagnostic"
    with pytest.raises(ValueError):
        graph.update(exam, descripton="x")
    graph.update(exam, allow_new=True, flagged=True)
    assert exam.flagged is True


def test_subclass_attributes_are_known():
    class ResearchExam(Exam):
        cohort: str = "unset"

    exam = ResearchExam("A")
    exam.update(cohort="pilot")
    assert exam.cohort == "pilot"
