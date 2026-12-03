from datetime import datetime
import json
import os
import subprocess
import sys

import pandas as pd
import pytest

from embed_data_graph import load_embed


def sample():
    return load_embed(
        magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "asses": "A",
                  "studydate_anon": "2020-01-02", "recc": "B,U", "massshape": "R",
                  "type": "B", "procdate_anon": "2020-01-03", "bside": "L", "path_severity": 0,
                  "path1": "1", "cancer_outcome_registry_id": "R"},
                 {"empi_anon": "Q", "acc_anon": "B", "numfind": 1, "asses": "N", "studydate_anon": "bad"}],
        images=[{"empi_anon": "P", "acc_anon": "A", "anon_dicom_path": "I.dcm", "ROI_coords": [[0, 0, 10, 10]]}],
        registry=[{"empi_anon": "P", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": "1",
                   "DATE_OF_DIAGNOSIS_ANON": "2020-01-04"}],
    ).graph


def test_each_entity_has_one_flat_row_and_stable_empty_schema():
    graph = sample()
    tables = graph.tables()
    for table in ("patients", "exams", "findings", "procedures", "pathology", "registry", "images", "rois"):
        kind = {"patients": "patient", "exams": "exam", "findings": "finding", "procedures": "procedure", "images": "image", "rois": "roi"}.get(table, table)
        expected = graph.select(level=kind, predicate=lambda obj: True)
        rows = graph.records(table)
        assert len(rows) == len(expected)
        assert len({row["entity_key"] for row in rows}) == len(rows)
        assert list(tables[table].columns) == list(graph.table_schema(table).columns)
        assert all(value is None or isinstance(value, (str, int, float, bool, datetime)) for row in rows for value in row.values())
    assert tables["findings"].loc[tables["findings"].assessment == "A", "accession_number"].tolist() == ["A"]
    assert tables["procedures"].patient_id.tolist() == ["P"]
    assert tables["pathology"].patient_id.tolist() == ["P"]
    assert tables["pathology"].performed_date.iloc[0] == pd.Timestamp("2020-01-03")
    assert len(tables["procedure_findings"]) == len(tables["exam_registry"]) == 1
    assert pd.api.types.is_datetime64_ns_dtype(tables["exams"].exam_date)
    assert pd.isna(tables["exams"].loc[tables["exams"].accession_number == "B", "exam_date"].iloc[0])
    # An unreadable exam date is caught at load (value_parse), not at projection.
    issue = tables["issues"].query("code == 'value_parse' and field == 'exam_date'").iloc[0]
    assert issue.entity_key == tables["exams"].query("accession_number == 'B'").iloc[0].entity_key
    empty = load_embed().graph.tables()
    assert empty["exams"].dtypes.equals(tables["exams"].dtypes)


def test_physical_mapping_and_dataframe_index_do_not_change_projections():
    rows = [{"empi_anon": "P", "acc_anon": "B", "numfind": 2, "asses": "N"},
            {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "asses": "A"}]
    graph = load_embed(magview=rows).graph
    frame = pd.DataFrame(rows[::-1], index=[7, 7])
    other = load_embed(magview=frame).graph
    for name in graph.tables():
        assert graph.records(name) == other.records(name)
    renamed = [{"person": row["empi_anon"], "exam": row["acc_anon"], "finding": row["numfind"], "result": row["asses"]} for row in rows]
    columns = {table: {"patient_id": "person", "accession": "exam"} for table in ("patients", "exams", "findings", "magview", "procedures", "pathology")}
    for table in ("findings", "magview", "procedures", "pathology"):
        columns[table]["finding_number"] = "finding"
    columns["findings"]["assessment"] = "result"
    other = load_embed(magview=renamed, columns=columns).graph
    for name in graph.tables():
        assert graph.records(name) == other.records(name)


def test_partition_and_selection_match_and_do_not_copy_consumer_state():
    graph = sample()
    selected = graph.select(level="patient", predicate=lambda p: p.patient_id == "P")
    part = graph.partition(level="patient", key=lambda p: p.patient_id)["P"]
    for name in graph.tables():
        assert selected.records(name) == part.records(name)
        if name not in {"issues"}:
            assert all(row in graph.records(name) for row in part.records(name))
    graph.patient("P").metadata["private"] = object()
    graph.patient("P").consumer = "private"
    assert "private" not in str(selected.records("values"))
    rows = selected.records("patients")
    rows[0]["patient_id"] = "changed"
    assert graph.patient("P").patient_id == "P"


def test_unresolved_assessments_pathology_and_invalid_accessions_are_visible():
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": None, "asses": "A"},
                               {"empi_anon": "Q", "acc_anon": 999, "asses": "N"}],
                       pathology=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "path_severity": 0}]).graph
    rows = graph.records("unresolved")
    assert any(r["patient_id"] == "P" and r["assessment"] == "A" and r["incomplete"] for r in rows)
    assert any(r["patient_id"] == "P" and r["kind"] == "pathology" and r["severity"] == 0 for r in rows)
    assert any(r["patient_id"] == "Q" and r["reason"] == "invalid_accession" for r in rows)
    assert len({r["record_key"] for r in rows}) == len(rows)


def test_records_do_not_import_pandas_and_are_hash_seed_independent():
    script = '''
import sys, json
sys.modules['pandas'] = None
from embed_data_graph import load_embed
rows = [{'empi_anon': 'P', 'acc_anon': a, 'numfind': 1, 'asses': 'A'} for a in {'A', 'B'}]
graph = load_embed(magview=rows).graph
print(json.dumps({name: graph.records(name) for name in ('patients', 'exams', 'findings', 'issues')}, default=str, sort_keys=True))
assert sys.modules['pandas'] is None
'''
    outputs = [subprocess.check_output([sys.executable, "-c", script], env={**os.environ, "PYTHONHASHSEED": str(seed)}, text=True) for seed in (1, 9)]
    assert json.loads(outputs[0]) == json.loads(outputs[1])


def test_unknown_schema_rejected_and_schemas_cannot_be_mutated():
    graph = sample()
    with pytest.raises(ValueError):
        graph.records("not-a-table")
    with pytest.raises(TypeError):
        graph.table_schema("exams").columns["new"] = "string"


@pytest.mark.parametrize("value, expected, reported", [
    ("2020-01-02T03:00:00+03:00", datetime(2020, 1, 2), False),
    ("01/02/2020", datetime(2020, 1, 2), False),
    ("2020-01-02garbage", None, True),
    # A readable day outside the nanosecond range projects as null; the entity keeps it.
    ("1500-01-01", None, False),
    (None, None, False),
])
def test_date_contract_is_shared_by_records_and_frames(value, expected, reported):
    graph = load_embed(registry=[{"empi_anon": "P", "TUMOR_RECORD_NUMBER": "1", "DATE_OF_DIAGNOSIS_ANON": value}]).graph
    row, = graph.records("registry")
    assert row["diagnosis_date"] == expected
    frame_value = graph.table("registry").diagnosis_date.iloc[0]
    assert pd.isna(frame_value) if expected is None else frame_value == pd.Timestamp(expected)
    diagnostics = graph.records("issues")
    found = [r["code"] for r in diagnostics if r["entity_key"] == row["entity_key"] and r["field"] == "diagnosis_date"]
    assert found == (["value_parse"] if reported else [])


def test_issue_history_is_deduplicated_and_subset_addressed():
    rows = [{"acc_anon": "A", "studydate_anon": "2020-01-01"}, {"acc_anon": "A", "studydate_anon": "2020-01-02"}]
    graph = load_embed(exams=rows).graph
    first = graph.records("issues")
    conflicts = [r for r in first if r["code"] == "conflicting_value" and r["field"] == "exam_date"]
    assert len(conflicts) == 1 and conflicts[0]["entity_key"] == graph.records("exams")[0]["entity_key"]
    before = graph.load_issues
    load_embed(exams=rows, into=graph)
    assert graph.load_issues == before
    part = graph.partition(level="exam", key=lambda e: e.accession_number)["A"]
    assert conflicts[0] in part.records("issues")
    load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2020-01-01"}], into=graph)
    assert graph.load_issues == before
    assert not any(r["code"] == "missing_date" for r in graph.records("issues"))


def test_roi_projection_preserves_exclusive_stops_and_source_convention():
    graph = sample()
    row, = graph.records("rois")
    assert (row["y_min"], row["x_min"], row["y_stop"], row["x_stop"]) == (0, 0, 11, 11)
    assert (row["source_y_max"], row["source_x_max"]) == (10, 10)
    assert row["source_coordinate_convention"] == "inclusive_maxima"


def test_unkeyed_registry_projection_is_independent_of_input_order():
    rows = [
        {"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": "2020-01-01", "HISTOLOGY_ICDO3": "8500"},
        {"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": "2021-01-01", "HISTOLOGY_ICDO3": "8520"},
    ]
    first = load_embed(registry=rows + rows[:1]).graph
    reordered = load_embed(registry=list(reversed(rows + rows[:1]))).graph
    for name in ("unresolved", "unresolved_values", "issues"):
        assert first.records(name) == reordered.records(name)
    assert len(first.records("unresolved")) == 3
    assert len({row["record_key"] for row in first.records("unresolved")}) == 3


def test_invalid_accession_diagnostics_follow_the_patient_into_subsets():
    graph = load_embed(magview=[{"empi_anon": p, "acc_anon": 999, "asses": "A"}
                               for p in ("P", "Q")]).graph
    selected = graph.select(level="patient", predicate=lambda p: p.patient_id == "P")
    part = graph.partition(level="patient", key=lambda p: p.patient_id)["P"]
    patient_key = selected.records("patients")[0]["entity_key"]
    for subset in (selected, part):
        issues = [row for row in subset.records("issues") if row["code"] == "invalid_accession"]
        assert len(issues) == 1
        assert issues[0]["kind"] == "patient" and issues[0]["entity_key"] == patient_key
        assert issues[0] in graph.records("issues")
    unowned = load_embed(exams=[{"acc_anon": 999}]).graph
    issue = next(row for row in unowned.records("issues") if row["code"] == "invalid_accession")
    assert issue["entity_key"] is None


@pytest.mark.parametrize("table", ["procedures", "pathology"])
@pytest.mark.parametrize("missing", ["bside", "procdate_anon"])
def test_unresolved_clinical_rows_retain_reported_exam_and_finding(table, missing):
    row = {"empi_anon": "P", "acc_anon": "A2", "numfind": 1, "bside": "R",
           "procdate_anon": "2021-05-01", "type": "B", "path_severity": 0, missing: None}
    graph = load_embed(**{table: [row]}).graph
    records = [r for r in graph.records("unresolved") if r["kind"] == table.rstrip("s")]
    record, = records
    assert (record["patient_id"], record["accession_number"], record["finding_number"]) == ("P", "A2", "1")
    values = {r["field"]: r["value"] for r in graph.records("unresolved_values") if r["record_key"] == record["record_key"]}
    assert values["/accession_number"] == "A2" and values["/finding_number"] == "1"
    for subset in (graph.select(level="patient", predicate=lambda p: True),
                   graph.partition(level="patient", key=lambda p: p.patient_id)["P"]):
        assert subset.records("unresolved") == graph.records("unresolved")


@pytest.mark.parametrize("side, expected", [("R", "R"), ("L", "L"), ("B", "B"), (None, "B"), ("?", "UNKNOWN")])
def test_unkeyed_assessment_exposes_reported_side_without_resolving_identity(side, expected):
    graph = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": None,
                                "side": side, "asses": "A"}]).graph
    row, = graph.records("unresolved")
    assert row["reported_laterality"] == expected
    assert row["laterality"] == "UNKNOWN" and row["finding_number"] is None
    assert row["assessment"] == "A" and graph.findings == ()
    assert graph.exam("A").unkeyed_findings[0].reported_laterality.value == expected
    assert graph.table("unresolved").reported_laterality.iloc[0] == expected


def test_unkeyed_finding_projects_same_typed_descriptors_as_keyed_finding():
    row = {"empi_anon": "P", "acc_anon": "A", "side": None, "asses": "A", "massshape": " r ",
           "massmargin": "D", "calcdistri": "G", "calcfind": "PL,AM"}
    graph = load_embed(magview=[{**row, "numfind": None}, {**row, "acc_anon": "K", "numfind": 1}]).graph
    unkeyed, = graph.records("unresolved")
    keyed, = graph.records("findings")
    names = ("mass", "asymmetry", "architectural_distortion", "calcification", "mass_shape", "mass_margin",
             "mass_density", "calcification_morphology", "calcification_distribution", "calcification_number",
             "other_finding", "implant_finding")
    descriptors = [*names, *(name + "_meaning" for name in names)]
    unresolved_schema = graph.table_schema("unresolved").columns
    assert all(unresolved_schema[field] == graph.table_schema("findings").columns[field] for field in descriptors)
    for field in descriptors:
        assert unkeyed[field] == keyed[field], field
    assert unkeyed["mass_shape"] == "R" and unkeyed["mass_shape_meaning"] is not None
    assert unkeyed["kind"] == "finding" and unkeyed["reported_laterality"] == "B"
    frame = graph.table("unresolved")
    assert frame.mass_shape.iloc[0] == "R"
    other = load_embed(pathology=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "path_severity": 0}]).graph
    record, = other.records("unresolved")
    assert all(record[field] is None for field in descriptors)


@pytest.mark.parametrize("acc, numfind", [("A", 1), (999, None)])
def test_unresolved_pathology_exposes_raw_severity(acc, numfind):
    graph = load_embed(pathology=[{"empi_anon": "P", "acc_anon": acc, "numfind": numfind, "type": "B",
                                   "procdate_anon": "2021-05-01", "path_severity": 6}]).graph
    # Invalid accessions also keep a raw wrapper row; the typed record carries the fact.
    records = [r for r in graph.records("unresolved") if r["kind"] == "pathology"]
    assert all(r["severity"] is None for r in records)
    assert [r["raw_severity"] for r in records if r["raw_severity"] is not None] == [6]
    assert graph.table_schema("unresolved").columns["raw_severity"] == "scalar"
    assert 6 in graph.table("unresolved").raw_severity.tolist()


@pytest.mark.parametrize("acc, numfind", [("A", None), (999, None)])
def test_unresolved_pathology_projects_descriptor_slots_like_pathology(acc, numfind):
    descriptors = {"path1": "IDC", "path3": "DCIS", "path10": "LYMPHOMA"}
    base = {"empi_anon": "P", "type": "B", "procdate_anon": "2021-05-01", "path_severity": 0, **descriptors}
    keyed = load_embed(pathology=[{**base, "acc_anon": "A", "numfind": 1, "side": "L", "bside": "L"}]).graph
    unkeyed = load_embed(pathology=[{**base, "acc_anon": acc, "numfind": numfind}]).graph
    expected, = keyed.records("pathology")
    records = [r for r in unkeyed.records("unresolved") if r["kind"] == "pathology" and r["descriptor_1"] is not None]
    assert len(records) == 1
    record, = records
    slots = [f"descriptor_{i}" for i in range(1, 11)]
    fields = [*slots, *(name + "_meaning" for name in slots)]
    unresolved_schema = unkeyed.table_schema("unresolved").columns
    assert all(unresolved_schema[f] == keyed.table_schema("pathology").columns[f] for f in fields)
    # Appended after existing columns, so earlier positions stay stable.
    assert list(unresolved_schema)[-len(fields):] == [c for s in slots for c in (s, s + "_meaning")]
    for field in fields:
        assert record[field] == expected[field], field
    assert (record["descriptor_1"], record["descriptor_3"], record["descriptor_10"]) == ("IDC", "DCIS", "LYMPHOMA")
    assert record["descriptor_2"] is None
    assert unkeyed.table("unresolved").descriptor_10.dropna().tolist() == ["LYMPHOMA"]
    finding = load_embed(magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": None, "side": "L", "asses": "A"}]).graph
    assert finding.records("unresolved")
    assert all(r[f] is None for r in finding.records("unresolved") for f in fields)


def test_clinical_conflict_issues_join_the_record_whose_value_they_nulled():
    columns = {"pathology": {"record_id": "report_id"}}
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "report_id": "R1", "path_severity": 4}
    graph = load_embed(pathology=[row, {**row, "path_severity": 5}], columns=columns,
                       registry=[{"empi_anon": "P", "TUMOR_RECORD_NUMBER": "1", "T_Stage": stage}
                                 for stage in ("T1", "T2")]).graph
    issues = [r for r in graph.records("issues") if r["code"] == "conflicting_value"]
    pathology, = graph.records("pathology")
    registry, = graph.records("registry")
    assert pathology["severity"] is None and pathology["raw_severity"] is None
    joined = {(r["kind"], r["entity_key"], r["field"]) for r in issues}
    assert ("pathology", pathology["entity_key"], "severity") in joined
    assert ("registry", registry["entity_key"], "t_stage") in joined


def test_unkeyed_registry_projects_same_typed_facts_as_keyed_registry():
    row = {"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": "2021-05-01", "LATERALITY": 9,
           "HISTOLOGY_ICDO3": 8520.0, "BEHAVIOR_ICDO3": 2.0, "PRIMARY_SITE": "C504",
           "T_Stage": "T1", "N_Stage": "N0", "M_Stage": "M0", "STAGE_GRP": "I",
           "ESTROGEN_RECEPTOR": 1.0, "PROGESTERONE_RECEPTOR": 0.0, "HER2": 30.0, "VITAL_STATUS": 1.0}
    graph = load_embed(registry=[row, {**row, "TUMOR_RECORD_NUMBER": "1"}]).graph
    unkeyed, = graph.records("unresolved")
    keyed, = graph.records("registry")
    for field in graph.table_schema("registry").columns:
        if field not in {"entity_key", "incomplete", "record_id"}:
            assert unkeyed[field] == keyed[field], field
    assert unkeyed["histology"] == "8520" and unkeyed["behavior"] == "2"
    assert unkeyed["icdo3"] == "8520/2" and unkeyed["laterality"] == "UNKNOWN"
    assert unkeyed["record_id"] is None and unkeyed["incomplete"]
    assert len(graph.records("registry")) == len(graph.registry_entries) == 1
    frame = graph.table("unresolved")
    assert frame.diagnosis_date.iloc[0] == pd.Timestamp("2021-05-01")
    assert pd.api.types.is_datetime64_ns_dtype(frame.diagnosis_date)
    for subset in (graph.select(level="patient", predicate=lambda p: True),
                   graph.partition(level="patient", key=lambda p: p.patient_id)["P"]):
        assert subset.records("unresolved") == graph.records("unresolved")


@pytest.mark.parametrize("value, reported", [(None, False), ("bad", True), ("2021-05-01junk", True), ("2021-05-01", False)])
def test_unresolved_dates_are_checked_at_load_for_applicable_fields_only(value, reported):
    graph = load_embed(
        registry=[{"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": value}],
        magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": None, "asses": "A"},
                 {"empi_anon": "P", "acc_anon": 999, "asses": "S"}],
        procedures=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "procdate_anon": value}],
        pathology=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "procdate_anon": value,
                    "pdate_anon": value, "path_severity": 0}],
    ).graph
    issues = graph.records("issues")
    for record in graph.records("unresolved"):
        relevant = [r for r in issues if r["entity_key"] == record["record_key"] and r["code"] == "value_parse"]
        applicable = {"procedure": {"performed_date"},
                      "pathology": {"performed_date", "report_documented_date"}}.get(record["kind"], set())
        assert {r["field"] for r in relevant} == (applicable if reported else set())
    # Unkeyed registry entries are patient records: their date issue names the patient.
    registry = [r for r in issues if r["code"] == "value_parse" and r["field"] == "diagnosis_date"]
    assert [r["kind"] for r in registry] == (["patient"] if reported else [])


def test_incomplete_evidence_respects_column_overrides_and_refresh():
    columns = {"pathology": {"patient_id": "p", "accession": "a", "finding_number": "f", "severity": "s"},
               "findings": {"patient_id": "p", "accession": "a", "finding_number": "f", "laterality": "side_fact", "assessment": "assessment"}}
    graph = load_embed(pathology=[{"p": "P", "a": "A", "f": 2, "s": 0}],
                       findings=[{"p": "P", "a": "A", "f": None, "side_fact": "R", "assessment": "A"}], columns=columns).graph
    pathology = next(r for r in graph.records("unresolved") if r["kind"] == "pathology")
    assert (pathology["accession_number"], pathology["finding_number"]) == ("A", "2")
    load_embed(findings=[{"p": "P", "a": "A", "f": None, "side_fact": "L", "assessment": "A"}], columns=columns, into=graph)
    finding = next(r for r in graph.records("unresolved") if r["kind"] == "finding")
    assert finding["reported_laterality"] == "L"


def test_unresolved_exam_context_does_not_expand_exam_subsets():
    graph = load_embed(pathology=[{"empi_anon": "P", "acc_anon": acc, "numfind": 1, "path_severity": 0}
                                  for acc in ("A", "B")]).graph
    subsets = [graph.select(level="exam", predicate=lambda e: e.accession_number == "A"),
               graph.partition(level="exam", key=lambda e: e.accession_number)["A"]]
    for subset in subsets:
        rows = subset.records("unresolved")
        assert rows and {r["accession_number"] for r in rows} == {"A"}


def _two_finding_biopsy(**extra):
    # One biopsy procedure on findings 1 and 2, each with its own MagView result.
    base = {"empi_anon": "P", "acc_anon": "A", "asses": "S", "studydate_anon": "2020-01-02", "side": "L",
            "type": "B", "procdate_anon": "2020-01-03", "bside": "L", **extra}
    return [{**base, "numfind": 1, "path_severity": 0}, {**base, "numfind": 2, "path_severity": 4}]


def _finding_pathology_from_tables(view):
    """Join findings to pathology through pathology_findings only."""

    severity = {r["entity_key"]: r["severity"] for r in view.records("pathology")}
    finding = {r["entity_key"]: r["finding_number"] for r in view.records("findings")}
    return sorted((finding[r["target_key"]], severity[r["source_key"]])
                  for r in view.records("pathology_findings") if r["target_key"] in finding)


def test_per_finding_pathology_links_to_its_own_finding_only():
    graph = load_embed(magview=_two_finding_biopsy()).graph
    by_object = sorted((f.finding_number, p.severity.value) for f in graph.findings for p in f.pathology)
    assert by_object == [("1", 0), ("2", 4)]
    # The supplied finding link reproduces finding.pathology: 2 records.
    assert _finding_pathology_from_tables(graph) == by_object
    # Joining through the shared procedure attaches every result to every finding.
    finding_of = {}
    for row in graph.records("procedure_findings"):
        finding_of.setdefault(row["source_key"], []).append(row["target_key"])
    through_procedure = [(row["source_key"], target) for row in graph.records("pathology_procedures")
                         for target in finding_of[row["target_key"]]]
    assert len(through_procedure) == 4
    # Each bundle keeps its procedure link and appears once per exam.
    assert len(graph.records("pathology_procedures")) == 2
    assert len(graph.records("exam_pathology")) == 2 and graph.records("pathology_exams") == []
    assert {r["target_key"] for r in graph.records("pathology_findings")} == {
        r["entity_key"] for r in graph.records("findings")}


def test_per_finding_pathology_links_survive_subsets_and_without_space():
    graph = load_embed(magview=_two_finding_biopsy(empi="M", accession="X"), spaces=("anon", "orig")).graph
    expected = graph.records("pathology_findings")
    assert len(expected) == 2
    subsets = [graph.select(level="patient", predicate=lambda p: True),
               graph.partition(level="exam", key=lambda e: e.accession_number)["A"],
               graph.without_space("orig")]
    for subset in subsets:
        assert subset.records("pathology_findings") == expected
        assert subset.records("exam_pathology") == graph.records("exam_pathology")
        assert _finding_pathology_from_tables(subset) == [("1", 0), ("2", 4)]
    one = graph.select(level="pathology", predicate=lambda p: p.finding_key == ("A", "2"))
    assert [r["target_key"] for r in one.records("pathology_findings")] == [
        r["entity_key"] for r in graph.records("findings") if r["finding_number"] == "2"]


def test_record_keyed_and_procedure_level_pathology_keep_their_links():
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "report_id": "R1", "path_severity": 4}
    keyed = load_embed(pathology=[row], columns={"pathology": {"record_id": "report_id"}}).graph
    bundle, = keyed.pathology
    assert bundle.finding_key is None and bundle.finding_references == {("A", "1")}
    assert keyed.records("pathology_findings") == [
        {"source_key": keyed.records("pathology")[0]["entity_key"], "target_key": '["tuple",[["str","A"],["str","1"]]]'}]
    assert keyed.records("pathology_procedures") == keyed.records("pathology_exams") == []
    procedure_level = load_embed(
        magview=[{"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "asses": "S",
                  "studydate_anon": "2020-01-02"}],
        pathology=[{"empi_anon": "P", "acc_anon": "A", "type": "B", "procdate_anon": "2020-01-03",
                    "bside": "L", "path_severity": 0}]).graph
    bundle, = procedure_level.pathology
    assert bundle.finding_key is None
    assert procedure_level.records("pathology_findings") == []
    assert len(procedure_level.records("pathology_procedures")) == 1
