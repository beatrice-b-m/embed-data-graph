"""Collections and views computed from the graph."""

import json

from embed_data_graph import (
    DatasetGraph,
    Exam,
    Finding,
    Laterality,
    MammogramImage,
    Pathology,
    Patient,
    Procedure,
    ProcedureIdentity,
)


def test_bilateral_finding_appears_on_both_breast_sides():
    exam = Exam("A")
    finding = exam.add_finding(Finding("A", "1", laterality=Laterality.BILATERAL))

    assert set(exam.breast_sides) == {Laterality.LEFT, Laterality.RIGHT}
    assert all(side.findings == (finding,) for side in exam.breast_sides.values())


def test_images_of_unknown_laterality_are_possible_on_both_sides():
    exam = Exam("A")
    right = exam.add_image(MammogramImage("R", Laterality.RIGHT, accession_number="A"))
    unknown = exam.add_image(MammogramImage("U", accession_number="A"))

    sides = exam.breast_sides
    assert set(sides) == {Laterality.LEFT, Laterality.RIGHT}
    assert sides[Laterality.RIGHT].images == (right,) and sides[Laterality.LEFT].images == ()
    assert sides[Laterality.LEFT].possible_images == sides[Laterality.RIGHT].possible_images == (unknown,)


def test_breast_sides_follow_a_laterality_change():
    exam = Exam("A")
    finding = exam.add_finding(Finding("A", "1", laterality=Laterality.LEFT))

    finding.update(laterality=Laterality.RIGHT)

    assert set(exam.breast_sides) == {Laterality.RIGHT}
    assert exam.breast_sides[Laterality.RIGHT].findings == (finding,)


def test_procedures_and_pathology_aggregate_up_to_the_patient_once_each():
    patient = Patient("P")
    exam = patient.add_exam(Exam("A"))
    first = exam.add_finding(Finding("A", "1", laterality=Laterality.LEFT))
    second = exam.add_finding(Finding("A", "2", laterality=Laterality.LEFT))
    procedure = first.add_procedure(Procedure(ProcedureIdentity("P", "2020-01-01", "B", "L")))
    second.add_procedure(procedure)
    pathology = procedure.add_pathology(Pathology(("P", "R1")))

    assert exam.procedures == (procedure,) and patient.procedures == (procedure,)
    assert first.pathology == second.pathology == (pathology,)
    assert patient.pathology == (pathology,)
    assert set(procedure.findings) == {first, second}


def test_entities_without_a_graph_have_no_relationships():
    exam = Exam("A")

    assert exam.findings == () and exam.images == () and exam.linked_exams == ()
    assert exam.breast_sides == {}


def test_to_dict_is_flat_and_json_serializable():
    graph = DatasetGraph()
    exam = graph.register(Exam("A", patient_id="P", linked_accessions=["B"]))
    exam.add_finding(Finding("A", "1", laterality=Laterality.LEFT))

    exported = graph.to_dict()

    assert exported["exam"][0]["linked_accessions"] == ["B"]
    assert exported["finding"][0]["accession_number"] == "A"
    json.dumps(exported)


def _magview(**fields):
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "asses": "S",
           "studydate_anon": "2020-01-01", "procdate_anon": "2020-01-05", "type": "B", "bside": "L",
           "path_severity": 0}
    row.update(fields)
    return row


def test_breast_sides_place_procedures_and_pathology_by_the_procedure_side():
    # #59: the procedure's side decides, not the side of the finding it is linked to.
    from embed_data_graph import load_embed

    graph = load_embed(magview=[_magview(), _magview(numfind=2, side="L", bside="R", type="E",
                                                     path_severity=4),
                                _magview(numfind=3, side="R", bside="B", procdate_anon="2020-02-01",
                                         type="E", path_severity=1)]).graph
    sides = graph.exam("A").breast_sides
    left, right = sides[Laterality.LEFT], sides[Laterality.RIGHT]
    severities = {side: sorted(p.severity.value for p in view.pathology) for side, view in sides.items()}
    assert severities == {Laterality.LEFT: [0, 1], Laterality.RIGHT: [1, 4]}
    assert {p.identity.laterality for p in left.procedures} == {Laterality.LEFT, Laterality.BILATERAL}
    assert left.possible_procedures == right.possible_pathology == ()


def test_unknown_side_procedures_and_exam_pathology_are_possible_on_both_sides():
    from embed_data_graph import load_embed

    graph = load_embed(magview=[_magview(bside=None)]).graph
    (procedure,) = graph.procedures
    (bundle,) = graph.pathology
    exam = graph.exam("A")
    direct = exam.add_pathology(Pathology(patient_id="P", record_id="R1"))
    for view in exam.breast_sides.values():
        assert view.procedures == view.pathology == ()
        assert view.possible_procedures == (procedure,)
        assert view.possible_pathology == (bundle, direct)
