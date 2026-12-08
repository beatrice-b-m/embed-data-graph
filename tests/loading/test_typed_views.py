"""CORE2-7: exam and image attributes are parsed views of the stored raw values."""

from datetime import datetime
import pytest

from embed_data_graph import DatasetGraph, Exam, MammogramImage, load_embed
from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS
from embed_data_graph.sources.embed.views import VIEWS

PATH = "cohort1/P1/S/SE/U1.dcm"


@pytest.mark.parametrize("kind, cls, grain", [("exam", Exam, "exams"), ("image", MammogramImage, "images")])
def test_every_view_sets_an_annotated_attribute_from_a_bound_field(kind, cls, grain):
    hints = {name for klass in cls.__mro__ for name in getattr(klass, "__annotations__", {})}
    for view in VIEWS[kind]:
        assert view.attribute in hints, view
        assert view.field in DEFAULT_COLUMNS[grain], view


def test_typed_values_come_from_the_stored_raw_values():
    exam = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "20200102", "tissueden": "2.0"}]).graph.exam("A")
    assert exam.source_values.raw("studydate_anon") == "20200102"
    assert (exam.exam_date, exam.density.code) == ("2020-01-02", "2")


def test_spellings_of_one_value_from_two_tables_agree():
    report = load_embed(exams=[{"acc_anon": "A", "studydate_anon": datetime(2020, 1, 2), "age_at_study_anon": 61}],
                        magview=[{"acc_anon": "A", "empi_anon": "P", "studydate_anon": "2020-01-02",
                                  "age_at_study_anon": "61.0"}])
    assert "conflicting_value" not in {issue.code for issue in report.issues}
    exam = report.graph.exam("A")
    assert (exam.exam_date, exam.patient_age) == ("2020-01-02", 61)


def test_real_disagreement_names_the_parsed_candidates():
    report = load_embed(exams=[{"acc_anon": "A", "Rows": 1, "studydate_anon": "2020-01-02"},
                               {"acc_anon": "A", "studydate_anon": "2020-01-03"}])
    (conflict,) = [issue for issue in report.issues if issue.code == "conflicting_value"]
    assert conflict.subject == ("exam", "A")
    assert conflict.context == {"grain": "exam", "identity": "A", "field": "exam_date",
                                "values": ["2020-01-02", "2020-01-03"]}
    assert report.graph.exam("A").exam_date is None


def test_merge_fills_gaps_and_turns_contradictions_unknown():
    graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2020-01-02"}]).graph
    load_embed(exams=[{"acc_anon": "A", "studydate_anon": None, "desc": "MG screen"}], into=graph, mode="merge")
    assert (graph.exam("A").exam_date, graph.exam("A").description) == ("2020-01-02", "MG screen")
    report = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2021-01-01"}], into=graph, mode="merge")
    (conflict,) = [issue for issue in report.issues if issue.code == "conflicting_value"]
    assert conflict.context["reason"] == "merge" and graph.exam("A").exam_date is None


def test_refresh_null_clears_and_an_absent_column_keeps():
    graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2020-01-02", "desc": "MG"}]).graph
    load_embed(exams=[{"acc_anon": "A", "studydate_anon": None}], into=graph)
    assert (graph.exam("A").exam_date, graph.exam("A").description) == (None, "MG")


def test_an_original_space_graph_reads_the_original_partner_column():
    rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1",
             "studydate_anon": "2020-01-01", "studydate": "2021-06-06"}]
    graph = load_embed(magview=rows, spaces=("anon", "orig"), into=DatasetGraph(primary_space="orig")).graph
    assert graph.exam("X1").exam_date == "2021-06-06"
    # Without an original date the shifted anonymized one is never used.
    del rows[0]["studydate"]
    graph = load_embed(magview=rows, spaces=("anon", "orig"), into=DatasetGraph(primary_space="orig")).graph
    assert graph.exam("X1").exam_date is None


def test_image_views_without_a_path_reach_the_image_by_its_id():
    report = load_embed(images=[{"image_id": "D1", "derived_from": "U1", "Rows": "10"}],
                        columns={"images": {"image_id": "image_id", "derived_from": "derived_from"}})
    assert report.graph.image("D1").height == 10


def test_frame_count_reads_number_of_frames_and_uids_come_from_their_columns():
    two_d, dbt = (load_embed(images=[{"SOPInstanceUID_anon": "U1", "anon_dicom_path": PATH, "FinalImageType": kind,
                                      "ImagesInAcquisition": 5, "NumberOfFrames": frames,
                                      "StudyInstanceUID_anon": "S", "SeriesInstanceUID_anon": "SE"}]).graph.images[0]
                  for kind, frames in (("2D", 1), ("3D", 7)))
    assert (two_d.frame_count, dbt.frame_count) == (1, 7)
    assert (dbt.study_instance_uid, dbt.series_instance_uid) == ("S", "SE")
