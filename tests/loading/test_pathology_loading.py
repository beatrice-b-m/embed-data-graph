"""Pathology from MagView rows attaches to its procedure."""

import pytest

from embed_data_graph import Laterality, load_embed


def procedure_row(**fields):
    row = {
        "empi_anon": "P1",
        "acc_anon": "A1",
        "numfind": 1,
        "side": "L",
        "bside": "L",
        "type": "B",
        "procdate_anon": "2020-01-02",
        "path1": "IDC",
        "path_severity": 0,
    }
    row.update(fields)
    return row


def test_pathology_without_a_report_date_attaches_to_its_procedure():
    report = load_embed(magview=[procedure_row()])
    graph = report.graph

    (procedure,) = graph.procedures
    (pathology,) = graph.pathology
    assert procedure.pathology == (pathology,)
    assert [d.descriptor.code for d in pathology.descriptors] == ["IDC"]
    assert pathology.report_documented_date is None
    assert not graph.unresolved_records
    assert graph.finding("A1", "1").pathology == (pathology,)


def test_report_date_is_an_attribute_not_part_of_pathology_identity():
    graph = load_embed(magview=[procedure_row(pdate_anon="2020-01-05")]).graph
    (pathology,) = graph.pathology

    load_embed(magview=[procedure_row(pdate_anon="2020-01-06")], into=graph)

    assert graph.pathology == (pathology,)
    assert pathology.report_documented_date == "2020-01-06"


def test_one_procedure_on_several_findings_has_one_pathology_bundle():
    # #59: MagView repeats one procedure's result on each finding row it covers.
    graph = load_embed(magview=[procedure_row(), procedure_row(numfind=2)]).graph

    (procedure,) = graph.procedures
    (pathology,) = graph.pathology
    assert pathology.identity == ("procedure", procedure.identity)
    assert [f.pathology for f in graph.findings] == [(pathology,), (pathology,)]
    assert graph.exam("A1").pathology == (pathology,)
    assert graph.patient("P1").pathology == (pathology,)


def test_one_procedure_on_two_exams_is_one_result_reached_once_from_each():
    # #59: the same biopsy recorded on two exams' MagView rows.
    graph = load_embed(magview=[procedure_row(), procedure_row(acc_anon="A2")]).graph

    (pathology,) = graph.pathology
    assert graph.exam("A1").pathology == graph.exam("A2").pathology == (pathology,)
    assert graph.patient("P1").pathology == (pathology,)
    assert pathology.severity.name == "INVASIVE_BREAST_CANCER"


def test_rows_of_one_procedure_that_disagree_keep_every_value_and_are_reported():
    report = load_embed(magview=[procedure_row(), procedure_row(acc_anon="A2", path_severity=4)])

    (pathology,) = report.graph.pathology
    assert pathology.severity is None
    assert pathology.source_values["path_severity"].conflict.candidates == (0, 4)
    assert report.graph.exam("A1").pathology == report.graph.exam("A2").pathology == (pathology,)
    (conflict,) = [i for i in report.issues if i.code == "conflicting_value" and i.context["field"] == "severity"]
    assert conflict.context["identity"] == pathology.identity


def test_a_finding_with_a_biopsy_and_a_resection_sees_both_results():
    graph = load_embed(magview=[procedure_row(), procedure_row(type="E", procdate_anon="2020-02-01",
                                                               path_severity=1)]).graph

    severities = sorted(p.severity.value for p in graph.finding("A1", "1").pathology)
    assert severities == [0, 1] and len(graph.pathology) == 2
    assert graph.finding("A1", "1").most_severe_pathology_severity.value == 0


def test_most_severe_pathology_severity_skips_unknown_and_is_none_without_results():
    graph = load_embed(magview=[procedure_row(path_severity=None), procedure_row(numfind=2, path_severity=None,
                                                                                 type="E")]).graph
    assert graph.finding("A1", "1").most_severe_pathology_severity is None


def test_pathology_without_a_finding_uses_the_procedure_key():
    row = {key: value for key, value in procedure_row().items() if key != "numfind"}
    graph = load_embed(magview=[row]).graph

    (procedure,) = graph.procedures
    (pathology,) = graph.pathology
    assert pathology.identity == ("procedure", procedure.identity)


def test_pathology_without_a_complete_procedure_stays_unresolved():
    report = load_embed(magview=[procedure_row(procdate_anon=None, pdate_anon="2020-01-05")])

    assert not report.graph.pathology
    assert report.graph.unresolved_records
    assert "incomplete_pathology_identity" in {issue.code for issue in report.issues}


def test_cancer_on_a_procedure_without_a_side_stays_a_procedure_of_unknown_side():
    # #59: an unknown side is uncertainty to show, not a reason to drop the result.
    report = load_embed(magview=[procedure_row(bside=None)])
    graph = report.graph

    (procedure,) = graph.procedures
    (pathology,) = graph.pathology
    assert procedure.identity.laterality is Laterality.UNKNOWN
    assert pathology.severity.name == "INVASIVE_BREAST_CANCER"
    assert [d.descriptor.code for d in pathology.descriptors] == ["IDC"]
    assert graph.finding("A1", "1").pathology == graph.patient("P1").pathology == (pathology,)
    assert graph.patient("P1").unresolved_clinical_records == ()
    (unknown,) = [issue for issue in report.issues if issue.code == "unknown_procedure_laterality"]
    assert unknown.context["identity"] == procedure.identity


def test_an_unreported_procedure_side_is_never_taken_from_the_finding():
    graph = load_embed(magview=[procedure_row(bside=None, side="R")]).graph

    (procedure,) = graph.procedures
    assert procedure.identity.laterality is Laterality.UNKNOWN


@pytest.mark.parametrize("order", ["unknown first", "known first"])
def test_an_unknown_side_procedure_beside_a_known_side_one_is_kept_and_named(order):
    unknown, known = procedure_row(bside=None), procedure_row(numfind=2, side="R", bside="R")
    graph = load_embed(magview=[unknown if order == "unknown first" else known]).graph
    report = load_embed(magview=[known if order == "unknown first" else unknown], into=graph, mode="merge")

    assert sorted(p.identity.laterality.value for p in graph.procedures) == ["R", "UNKNOWN"]
    (duplicate,) = [issue for issue in report.issues if issue.code == "possible_duplicate_procedure"]
    assert duplicate.context["identity"].laterality is Laterality.UNKNOWN
    assert [c.laterality for c in duplicate.context["candidates"]] == [Laterality.RIGHT]


def test_procedures_missing_date_or_type_keep_what_they_report():
    graph = load_embed(
        procedures=[
            {"empi_anon": "P1", "procdate_anon": None, "type": "B", "bside": "L"},
            {"empi_anon": "P1", "procdate_anon": "2020-01-02", "type": None, "bside": "R"},
        ]
    ).graph

    records = graph.patient("P1").unresolved_clinical_records
    assert [(r.performed_date, r.procedure_type and r.procedure_type.code, r.laterality.value) for r in records] == [
        (None, "B", "L"),
        ("2020-01-02", None, "R"),
    ]
    assert {r.reason for r in records} == {"incomplete_procedure_identity"}


def test_accessionless_unresolved_rows_are_kept_per_patient_and_refresh_per_patient():
    graph = load_embed(
        procedures=[
            {"empi_anon": "P1", "procdate_anon": None, "type": "B", "bside": "L"},
            {"empi_anon": "P2", "procdate_anon": None, "type": "B", "bside": "L"},
        ]
    ).graph

    load_embed(procedures=[{"empi_anon": "P1", "procdate_anon": "2020-01-02", "type": "B", "bside": "L"}], into=graph)

    assert graph.patient("P1").unresolved_clinical_records == ()
    assert len(graph.patient("P2").unresolved_clinical_records) == 1
    assert len(graph.patient("P1").procedures) == 1


def test_unresolved_records_travel_with_patient_partitions():
    graph = load_embed(
        magview=[procedure_row(procdate_anon=None)],
        procedures=[{"empi_anon": "P1", "procdate_anon": None, "type": "B", "bside": "L"}],
    ).graph

    part = graph.partition(level="patient", key=lambda patient: patient.patient_id)["P1"]

    assert len(part.patient("P1").unresolved_clinical_records) == 3
    assert part.patient("P1").unresolved_clinical_records[0] is not graph.patient("P1").unresolved_clinical_records[0]


def test_patient_reaches_procedures_and_pathology_not_attached_to_an_exam():
    graph = load_embed(
        procedures=[{"empi_anon": "P1", "procdate_anon": "2020-01-02", "type": "B", "bside": "L"}],
        pathology=[{"empi_anon": "P1", "procdate_anon": "2020-01-02", "type": "B", "bside": "L", "path_severity": 4}],
    ).graph

    patient = graph.patient("P1")
    assert patient.exams == ()
    assert patient.procedures == graph.procedures and len(patient.procedures) == 1
    assert patient.pathology == graph.pathology and len(patient.pathology) == 1


def test_patient_view_matches_graph_records_and_follows_refresh():
    graph = load_embed(pathology=[procedure_row(procdate_anon=None)]).graph
    patient = graph.patient("P1")

    (entry,) = graph.unresolved_records[("clinical", "pathology", ("finding", ("A1", "1")))]
    assert patient.unresolved_clinical_records == (entry["record"],)

    load_embed(pathology=[procedure_row()], into=graph)
    assert patient.unresolved_clinical_records == ()
    assert len(patient.pathology) == 1


def test_magview_loc_is_a_breast_location_code_list():
    (pathology,) = load_embed(magview=[procedure_row(loc="3, ou")]).graph.pathology
    location = pathology.biopsy_location
    assert (location.tokens, location.meaning, location.unknown) == (("3", "OU"), "3 o'clock; Outer", ())
    assert location.matches("OU,3")
    (row,) = load_embed(magview=[procedure_row(loc=12.0)]).graph.records("pathology")
    assert (row["biopsy_location"], row["biopsy_location_meaning"]) == ("12", "12 o'clock")


def test_unlisted_loc_tokens_are_kept_and_missing_loc_is_none():
    (pathology,) = load_embed(magview=[procedure_row(loc="O")]).graph.pathology
    assert (pathology.biopsy_location.code, pathology.biopsy_location.meaning) == ("O", None)
    assert load_embed(magview=[procedure_row()]).graph.pathology[0].biopsy_location is None


def test_a_biopsy_location_alone_does_not_create_a_pathology_result():
    graph = load_embed(magview=[procedure_row(path1=None, path_severity=None, loc="3")]).graph
    assert not graph.pathology
