"""DatasetGraph.empty_like keeps every configuration field (#65)."""

import copy

from embed_data_graph import DatasetGraph, load_embed


def two_space_graph():
    row = {"SOPInstanceUID": "1.2.3", "orig_dicom_path": "/phi/P1/1.10/1.20/1.2.3.dcm",
           "anon_dicom_path": "/anon/E1/9.10/9.20/9.8.7.dcm", "PatientID": "P1", "AccessionNumber": "A1",
           "empi_anon": "E1", "acc_anon": "C1", "Rows": 10, "Columns": 10}
    return load_embed(images=[row], into=DatasetGraph("site-a", primary_space="orig"),
                      spaces=("anon", "orig")).graph


def test_empty_like_copies_configuration_and_no_entities():
    graph = two_space_graph()
    empty = graph.empty_like()
    assert (empty.source_scope, empty.primary_space, empty.contains_phi) == ("site-a", "orig", True)
    assert (empty.images, empty.exams, empty.load_issues) == ((), (), ())
    assert graph.images


def test_empty_like_accepts_a_copied_image_from_its_source_graph():
    graph = two_space_graph()
    assert graph.partition(level="image", key=lambda image: []) == {}
    empty = graph.empty_like()
    image = empty.register(copy.deepcopy(graph.images[0]))
    assert empty.image(image.image_id) is image


def test_empty_like_keeps_the_phi_label_of_an_anon_graph_that_read_original_columns():
    row = {"anon_dicom_path": "/anon/E1/9.10/9.20/9.8.7.dcm", "orig_dicom_path": "/phi/P1/1.10/1.20/1.2.3.dcm",
           "empi_anon": "E1", "PatientID": "P1"}
    graph = load_embed(images=[row], spaces=("anon", "orig")).graph
    assert graph.contains_phi and graph.empty_like().contains_phi
