"""Registry entries are tumor records keyed by patient and TUMOR_RECORD_NUMBER (D-a).

The registry group ID (``cancer_outcome_registry_id``) is a nullable attribute;
MagView exams point at it, and the pointer reaches every tumor of the group.
"""

from itertools import permutations

import pytest

from embed_data_graph import AmbiguousLookupError, CancerRegistryEntry, DatasetGraph, Exam, Laterality, load_embed


ROWS = [
    {"empi_anon": "P", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": 1,
     "DATE_OF_DIAGNOSIS_ANON": "2020-02-01", "LATERALITY": 2,
     "HISTOLOGY_ICDO3": 8500, "BEHAVIOR_ICDO3": 3, "PRIMARY_SITE": "C504"},
    {"empi_anon": "P", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": 2,
     "DATE_OF_DIAGNOSIS_ANON": "2020-02-01", "LATERALITY": 1,
     "HISTOLOGY_ICDO3": 8500, "BEHAVIOR_ICDO3": 2, "PRIMARY_SITE": "C501"},
]
POINTER = {"empi_anon": "P", "acc_anon": "A", "cancer_outcome_registry_id": "R"}


@pytest.mark.parametrize("order", ["together", "registry_first", "pointer_first"])
def test_tumors_keep_distinct_facts_and_exam_links_independent_of_load_order(order):
    for rows in permutations(ROWS):
        graph = DatasetGraph()
        if order == "together":
            report = load_embed(registry=rows, magview=[POINTER], into=graph)
        else:
            first, second = ({"registry": rows}, {"magview": [POINTER]})
            if order == "pointer_first":
                first, second = second, first
            load_embed(**first, into=graph)
            report = load_embed(**second, into=graph)
        assert not any(issue.code == "conflicting_value" for issue in report.issues)
        left, right = graph.registry_entry("P", "1"), graph.registry_entry("P", 2)
        assert left.identity == ("P", "1") and right.identity == ("P", "2")
        assert left.registry_id == right.registry_id == "R" and left.group == ("P", "R")
        assert (left.laterality, left.icdo3, left.primary_site) == (Laterality.LEFT, "8500/3", "C504")
        assert (right.laterality, right.icdo3, right.primary_site) == (Laterality.RIGHT, "8500/2", "C501")
        assert set(graph.registry_group("P", "R")) == {left, right}
        assert set(graph.exam("A").registry_entries) == {left, right}
        assert graph.exam("A").registry_group_references == {("P", "R")}
        assert left.exams == right.exams == (graph.exam("A"),)
        assert len(graph.records("exam_registry")) == 2
        assert not graph.unresolved_references


@pytest.mark.parametrize("mode", ["refresh", "merge"])
def test_partial_refresh_preserves_other_tumor_and_conflicts_stay_within_identity(mode):
    graph = load_embed(registry=ROWS, magview=[POINTER]).graph
    first, second = graph.registry_entry("P", "1"), graph.registry_entry("P", "2")
    first.metadata["consumer"] = "keep"
    report = load_embed(registry=[ROWS[0], {**ROWS[0], "PRIMARY_SITE": "C500"}], into=graph, mode=mode)
    assert graph.registry_entry("P", "1") is first
    assert first.primary_site is None and first.metadata == {"consumer": "keep"}
    assert graph.registry_entry("P", "2") is second and second.primary_site == "C501"
    conflict = next(issue for issue in report.issues if issue.code == "conflicting_value")
    assert conflict.context["identity"] == ("P", "1")
    assert len(graph.exam("A").registry_entries) == 2


@pytest.mark.parametrize("missing", ["absent", "null"])
def test_rows_without_a_tumor_record_id_are_unkeyed_patient_records(missing):
    rows = [{key: value for key, value in row.items() if key != "TUMOR_RECORD_NUMBER"} for row in ROWS]
    if missing == "null":
        rows = [{**row, "TUMOR_RECORD_NUMBER": None} for row in rows]
    report = load_embed(registry=rows, magview=[POINTER])
    graph = report.graph
    assert graph.registry_entries == ()
    unkeyed = graph.patient("P").unkeyed_registry_entries
    assert [entry.payload["registry_id"] for entry in unkeyed] == ["R", "R"]
    assert [entry.laterality for entry in unkeyed] == [Laterality.LEFT, Laterality.RIGHT]
    assert any(issue.code == "unkeyed_registry_entries" for issue in report.issues)
    assert graph.exam("A").registry_entries == ()


def test_tumor_record_id_is_required_and_the_group_id_optional():
    with pytest.raises(ValueError):
        load_embed(registry=ROWS, columns={"registry": {"record_id": None}})
    graph = load_embed(registry=ROWS, magview=[POINTER], columns={"registry": {"registry_id": None}}).graph
    assert {entry.registry_id for entry in graph.registry_entries} == {None}
    assert graph.exam("A").registry_entries == ()


def test_entries_without_a_group_id_are_reached_only_exactly():
    graph = load_embed(registry=[{**ROWS[0], "cancer_outcome_registry_id": None}], magview=[POINTER]).graph
    entry = graph.registry_entry("P", "1")
    assert entry.registry_id is None and entry.group is None
    assert graph.exam("A").registry_entries == ()
    graph.attach(graph.exam("A"), entry)
    assert graph.exam("A").registry_references == {("P", "1")}
    assert entry.exams == (graph.exam("A"),)


def test_explicit_sequence_number_mapping_and_patient_scope():
    rows = [{**{key: value for key, value in row.items() if key != "TUMOR_RECORD_NUMBER"},
             "SEQUENCE_NUMBER": row["TUMOR_RECORD_NUMBER"]} for row in ROWS]
    rows.append({**rows[0], "empi_anon": "Q"})
    graph = load_embed(registry=rows, magview=[POINTER], columns={"registry": {"record_id": "SEQUENCE_NUMBER"}}).graph
    assert len(graph.registry_entries) == 3
    assert len(graph.exam("A").registry_entries) == 2
    assert graph.registry_entry("Q", "1").exams == ()


def test_group_pointer_reaches_later_tumors_and_refresh_can_clear_it():
    graph = load_embed(magview=[POINTER]).graph
    assert len(graph.records("exam_registry")) == 1  # Retained missing group pointer.
    load_embed(registry=[ROWS[0]], into=graph)
    load_embed(registry=[ROWS[1]], into=graph)
    assert len(graph.exam("A").registry_entries) == 2
    load_embed(magview=[{**POINTER, "cancer_outcome_registry_id": None}], into=graph)
    assert graph.exam("A").registry_entries == ()
    assert len(graph.registry_entries) == 2


def test_changing_the_group_id_moves_the_entry_between_groups():
    graph = load_embed(registry=ROWS, magview=[POINTER]).graph
    one = graph.registry_entry("P", "1")
    one.registry_id = "OTHER"
    assert graph.exam("A").registry_entries == (graph.registry_entry("P", "2"),)
    assert graph.registry_group("P", "OTHER") == (one,)
    load_embed(registry=[ROWS[0]], into=graph)
    assert one.registry_id == "R" and len(graph.exam("A").registry_entries) == 2


def test_exact_references_rekey_and_group_detachment():
    graph = load_embed(registry=ROWS, magview=[POINTER]).graph
    one, two = graph.registry_entry("P", "1"), graph.registry_entry("P", "2")
    exact = graph.register(Exam("EXACT", registry_references=[one.identity]))
    graph.rekey(one, record_id="3")
    assert exact.registry_references == {("P", "3")}
    assert graph.registry_entry("P", "1") is None
    assert set(graph.exam("A").registry_entries) == {one, two}
    graph.detach(graph.exam("A"), one)
    assert graph.exam("A").registry_entries == (two,)
    assert graph.exam("A").registry_group_references == set()
    assert graph.exam("A").registry_references == {("P", "2")}
    assert one.exams == (exact,)
    graph.remove(two)
    assert graph.exam("A").registry_entries == ()


def test_constructed_entries_join_group_pointers():
    graph = DatasetGraph()
    exam = graph.register(Exam("A", registry_group_references=[("P", "R")]))
    graph.register(CancerRegistryEntry("P", "1", registry_id="R"))
    graph.register(CancerRegistryEntry("P", "2", registry_id="R"))
    graph.register(CancerRegistryEntry("P", "3"))
    assert {entry.record_id for entry in exam.registry_entries} == {"1", "2"}
    with pytest.raises(ValueError):
        CancerRegistryEntry("P", "")


def test_registry_projection_copies_selections_and_graph_transfer_keep_tumors():
    graph = load_embed(registry=ROWS, magview=[POINTER]).graph
    assert {(item["record_id"], item["registry_id"]) for item in graph.records("registry")} == {("1", "R"), ("2", "R")}
    assert {item["record_id"] for item in graph.to_dict()["registry"]} == {"1", "2"}
    selected = graph.select(level="exam", predicate=lambda exam: True)
    assert len(selected.records("exam_registry")) == 2
    part = graph.partition(level="exam", key=lambda exam: exam.accession_number)["A"]
    assert len(part.exam("A").registry_entries) == 2
    assert len(part.records("exam_registry")) == 2
    for entry in part.registry_entries:
        assert entry is not graph.registry_entry(*entry.identity)
        assert entry.exams == (part.exam("A"),)
    destination = DatasetGraph()
    destination.register(graph.exam("A"))
    assert len(destination.registry_entries) == 2 and not graph.registry_entries


def test_decimal_code_text_reads_as_integer_codes():
    """S4-007 / S3-021: registry codes written ``"1.0"`` read as ``"1"``; laterality is NAACCR."""

    row = {"empi_anon": "P", "TUMOR_RECORD_NUMBER": 1.0, "LATERALITY": "2.0", "HISTOLOGY_ICDO3": "8500.0",
           "ESTROGEN_RECEPTOR": "1.0", "HER2": "30.0", "T_Stage": "T1c"}
    entry = load_embed(registry=[row]).graph.registry_entry("P", "1")
    assert (entry.source_laterality, entry.laterality) == ("2", Laterality.LEFT)
    assert (entry.histology, entry.estrogen_receptor.code, entry.her2.code, entry.t_stage) == ("8500", "1", "30", "T1c")


def _colliding(**second):
    return [ROWS[0], {**ROWS[0], "cancer_outcome_registry_id": "R2", "DATE_OF_DIAGNOSIS_ANON": "2021-07-01",
                      "LATERALITY": 1, "HISTOLOGY_ICDO3": 8520, **second}]


def test_one_tumor_number_in_two_groups_is_two_entries_never_merged():
    # #60: merging nulled both tumors' date, side and histology.
    report = load_embed(registry=_colliding(), magview=[POINTER])
    graph = report.graph

    first, second = graph.registry_record_entries("P", "1")
    assert (first.identity, second.identity) == (("P", "1", "R"), ("P", "1", "R2"))
    assert [str(e.diagnosis_date) for e in (first, second)] == ["2020-02-01", "2021-07-01"]
    assert (first.laterality, second.laterality) == (Laterality.LEFT, Laterality.RIGHT)
    assert not [issue for issue in report.issues if issue.code == "conflicting_value"]
    (ambiguous,) = [issue for issue in report.issues if issue.code == "ambiguous_registry_identity"]
    assert ambiguous.context["candidates"] == (first.identity, second.identity)
    with pytest.raises(AmbiguousLookupError) as raised:
        graph.registry_entry("P", "1")
    assert raised.value.candidates == (first, second)
    assert graph.exam("A").registry_entries == (first,)
    assert len(graph.table("registry")) == 2


def test_a_second_group_arriving_in_a_merge_load_splits_the_stored_entry():
    graph = load_embed(registry=[ROWS[0]], magview=[POINTER]).graph
    stored = graph.registry_entry("P", "1")
    report = load_embed(registry=_colliding()[1:], into=graph, mode="merge")

    assert stored.identity == ("P", "1", "R") and str(stored.diagnosis_date) == "2020-02-01"
    assert len(graph.registry_record_entries("P", "1")) == 2
    assert any(issue.code == "ambiguous_registry_identity" for issue in report.issues)
    assert graph.exam("A").registry_entries == (stored,)


def test_rows_without_a_group_join_a_single_group_but_not_a_collision():
    single = load_embed(registry=[ROWS[0], {**ROWS[0], "cancer_outcome_registry_id": None}]).graph
    assert [e.identity for e in single.registry_entries] == [("P", "1")]
    split = load_embed(registry=[*_colliding(), {**ROWS[0], "cancer_outcome_registry_id": None}]).graph
    assert sorted(e.identity for e in split.registry_entries) == [("P", "1"), ("P", "1", "R"), ("P", "1", "R2")]
