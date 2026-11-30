"""attach/add_exam add a claim; detach removes it (D1, CORE-3, UX-12)."""

import pytest

from embed_data_graph import DatasetGraph, Exam, Finding, Patient


def _setup():
    graph = DatasetGraph()
    return graph, graph.register(Patient("P")), graph.register(Patient("Q"))


@pytest.mark.parametrize("how", ["attach", "add_exam"])
def test_attach_and_add_exam_agree(how):
    graph, p, _ = _setup()
    exam = Exam("E")
    graph.attach(p, exam) if how == "attach" else p.add_exam(exam)
    assert exam.patient_id == "P"
    assert exam.asserted_patient_ids == {"P"}
    assert not exam.owner_explicit
    assert p.exams == (exam,)


def test_claim_on_a_contested_exam_keeps_it_unowned():
    graph, p, q = _setup()
    exam = graph.register(Exam("E"))
    graph.set_patient_claims(exam, {"Q", "R"})
    assert exam.patient_id is None
    p.add_exam(exam)
    assert exam.patient_id is None and exam.contested
    assert exam.asserted_patient_ids == {"P", "Q", "R"}


def test_exam_owned_by_another_patient_is_rejected():
    graph, p, q = _setup()
    exam = Exam("E")
    q.add_exam(exam)
    with pytest.raises(ValueError):
        p.add_exam(exam)
    with pytest.raises(ValueError):
        graph.attach(p, exam)


def test_detach_removes_the_claim_and_reconciles():
    graph, p, q = _setup()
    exam = graph.register(Exam("E"))
    graph.set_patient_claims(exam, {"P", "Q"})
    graph.detach(p, exam)
    assert exam.asserted_patient_ids == {"Q"} and exam.patient_id == "Q"
    graph.detach(q, exam)
    assert exam.asserted_patient_ids == set() and exam.patient_id is None
    assert p.claimed_exams == () and q.claimed_exams == ()


def test_detach_of_an_explicit_owner_clears_the_choice():
    graph, p, _ = _setup()
    exam = graph.register(Exam("E"))
    graph.assign_patient(exam, "P")
    graph.detach(p, exam)
    assert exam.patient_id is None and not exam.owner_explicit


def test_cascaded_collision_names_the_changed_entity():
    graph = DatasetGraph()
    a = graph.register(Exam("A"))
    graph.register(Exam("B"))
    graph.register(Finding("A", "1", laterality="L"))
    graph.register(Finding("B", "1", laterality="L"))
    with pytest.raises(ValueError, match=r"Changing exam 'A' \(accession_number\)"):
        a.rekey(accession_number="B")
