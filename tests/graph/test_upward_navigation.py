"""MODEL-8: every entity reaches its parents without graph.parents."""

from embed_data_graph import (
    CancerRegistryEntry, DatasetGraph, Exam, Finding, MammogramImage, Pathology, Patient, RegionOfInterest,
)
from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity


def _graph():
    graph = DatasetGraph()
    patient = graph.register(Patient("P"))
    exam = patient.add_exam(Exam("A"))
    finding = exam.add_finding(Finding("A", "1", laterality="L"))
    image = exam.add_image(MammogramImage("I", accession_number="A"))
    roi = image.add_roi(RegionOfInterest((0, 0, 2, 2), "I", "0"))
    procedure = finding.add_procedure(Procedure(ProcedureIdentity("P", "2020-01-02", "B", "L"), exam_references=["A"]))
    bundle = procedure.add_pathology(Pathology(patient_id="P", record_id="r1"))
    return graph, patient, exam, finding, image, roi, procedure, bundle


def test_navigation_reaches_parents():
    graph, patient, exam, finding, image, roi, procedure, bundle = _graph()
    assert finding.patient is patient
    assert image.exam is exam and image.patient is patient
    assert roi.image is image and roi.exam is exam and roi.patient is patient
    assert procedure.exams == (exam,) and procedure.patient is patient
    assert bundle.procedures == (procedure,) and bundle.patient is patient
    assert bundle.findings == () and bundle.exams == ()


def test_registry_entry_patient_and_detached_entities():
    graph = DatasetGraph()
    patient = graph.register(Patient("P"))
    entry = graph.register(CancerRegistryEntry("P", "R1"))
    assert entry.patient is patient
    assert Finding("A", "1", laterality="L").patient is None
    assert RegionOfInterest((0, 0, 1, 1), "I", "0").exam is None
    assert Pathology(patient_id="P", record_id="r").procedures == ()
