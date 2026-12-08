"""ROIs from image rows take source_path from the image's binding (I-7)."""

from embed_data_graph import load_embed

ROW = {"SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/anon/cohort1/P/S/SE/1.2.3.dcm", "SOPInstanceUID": "9", "orig_dicom_path": "/orig/x/y/z/9.dcm",
       "empi_anon": "P", "acc_anon": "A", "ROI_coords": "[(10, 20, 30, 50)]"}


def test_original_space_load_puts_rois_on_the_original_path():
    graph = load_embed(images=[ROW], columns={"images": {"source_path": "orig_dicom_path"}}).graph
    (image,) = graph.images
    assert image.source_path == "/orig/x/y/z/9.dcm"
    assert [roi.source_path for roi in image.rois] == ["/orig/x/y/z/9.dcm"]


def test_default_binding_is_unchanged():
    graph = load_embed(images=[ROW]).graph
    assert [roi.source_path for roi in graph.rois] == ["/anon/cohort1/P/S/SE/1.2.3.dcm"]
