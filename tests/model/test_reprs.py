"""UX-1: notebook-friendly reprs that show keys and counts only."""

from embed_data_graph import Code, DatasetGraph, Exam, Finding, Patient, RegionOfInterest, TableCounts, load_embed


def test_entity_reprs_show_keys_only():
    exam = Exam("A1", patient_id="P1", description="secret text", metadata={"x": 1})
    assert repr(exam) == "Exam(accession_number='A1')"
    assert repr(Finding("A1", "2", laterality="L")) == "Finding(accession_number='A1', finding_number='2')"
    assert repr(RegionOfInterest((0, 0, 1, 1), "I", "0")) == "RegionOfInterest(image_id='I', roi_key='0')"
    assert repr(Code("B", "Biopsy")) == "Code('B', 'Biopsy')" and repr(Code("9")) == "Code('9')"


def test_graph_selection_and_report_reprs_summarize():
    graph = DatasetGraph(source_scope="demo")
    graph.register(Patient("P"))
    assert repr(graph).startswith("DatasetGraph(patient=1, exam=0,")
    assert repr(graph).endswith("source_scope='demo', primary_space='anon', contains_phi=False)")
    assert repr(graph.select(level="patient", predicate=bool)) == "Selection(level='patient', selected=1)"
    report = load_embed(exams=[{"acc_anon": "A1"}, {"acc_anon": "A2"}])
    assert "rows=(exams=2)" in repr(report) and "issues=(" in repr(report)


def test_counts_cover_supplied_tables_and_skipped_rows():
    graph = load_embed(exams=[{"acc_anon": "A1", "empi_anon": "P1"}]).graph
    report = load_embed(exams=[{"acc_anon": "A1", "empi_anon": "P1"}, {"acc_anon": "A2", "empi_anon": "P2"}],
                        patients=[], into=graph, parents="existing")
    assert list(report.counts) == ["patients", "exams"]
    assert report.counts["exams"] == TableCounts(rows=2, outside_graph=1)
    assert report.counts["patients"] == TableCounts(rows=0)
