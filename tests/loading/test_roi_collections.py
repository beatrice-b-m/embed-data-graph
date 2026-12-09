import pytest

from embed_data_graph import DatasetGraph, MammogramImage, RegionOfInterest, load_embed

PATH = "/data/cohort1/P/study/series/SOP.dcm"


def test_supplied_depth_flag_is_retained_without_inventing_frames():
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]", ROI_depth_derived=True)]).graph
    roi = graph.rois[0]
    assert roi.frame_indices == ()
    assert roi.frame_provenance == "source_derived"
    assert roi.frame_derivation_method == "ROI_depth_derived"
    load_embed(images=[row(ROI_coords="[(1,2,10,20)]", ROI_frames="[3,4]", ROI_depth_derived=1)], into=graph)
    assert graph.rois[0].frame_indices == (3, 4)



def row(**fields):
    return {"SOPInstanceUID_anon": "SOP", "anon_dicom_path": PATH, "acc_anon": "A", "Rows": 100, "Columns": 100, **fields}


def test_metadata_projects_singleton_roi_with_zero_ordinal():
    report = load_embed(images=(item for item in [row(ROI_coords="[(1,2,10,20)]")]))
    image = report.graph.source_image("SOP")
    assert image.image_id == "SOP"
    assert len(image.rois) == 1
    roi = image.rois[0]
    assert roi.roi_key == "0" and roi.collection_position == 0
    assert roi.coordinates == (1, 2, 11, 21)
    assert report.graph.roi_at_source(PATH, 0) is roi


def test_relocation_and_source_reload_after_toolkit_rekey():
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]")]).graph
    image = graph.source_image("SOP")
    image.rekey(image_id="processed")
    relocated = PATH.replace("/data", "/new")
    load_embed(images=[row(anon_dicom_path=relocated, Rows=200)], into=graph)
    assert graph.source_image("SOP") is image and len(graph.images) == 1
    assert image.height == 200 and image.image_id == "processed"
    assert graph.roi_at_source(relocated, 0) is image.rois[0]
    assert graph.roi_at_source(PATH, 0) is image.rois[0]
    assert graph.roi("processed", "0") is image.rois[0]


def test_explicit_uid_binding_and_a_row_naming_another_id_updates_the_sop_image():
    maps = {"images": {"source_sop_instance_uid": "uid", "image_id": "toolkit"}}
    report = load_embed(images=[row(uid="explicit")], columns=maps)
    graph, image = report.graph, report.graph.source_image("explicit")
    assert image is not None and graph.source_image("SOP") is None
    load_embed(images=[row(uid="explicit", toolkit="other", Rows=50)], columns=maps, into=graph)
    assert graph.source_image("explicit") is image and len(graph.images) == 1
    assert graph.image("other") is None and image.height == 50


@pytest.mark.parametrize("roi_input", [None, "missing"])
def test_missing_or_null_collection_preserves_annotations(roi_input):
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]")]).graph
    roi = graph.rois[0]
    fields = {} if roi_input == "missing" else {"ROI_coords": None}
    load_embed(images=[row(**fields)], into=graph)
    assert graph.rois == (roi,)


def test_empty_collection_clears_but_empty_table_does_not_address_images():
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]")]).graph
    load_embed(rois=[], into=graph)
    assert len(graph.rois) == 1
    load_embed(rois=[row(ROI_coords="[]")], into=graph)
    assert not graph.rois and graph.roi_at_source(PATH, 0) is None


def test_malformed_or_conflicting_collection_preserves_old_but_metadata_updates():
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]")]).graph
    old = graph.rois[0]
    report = load_embed(images=[row(Rows=200, ROI_coords="oops")], into=graph)
    assert report.issues and graph.rois == (old,) and graph.source_image("SOP").height == 200
    report = load_embed(images=[row(ROI_coords="[]"), row(ROI_coords="[(2,3,4,5)]")], into=graph)
    assert any(i.code == "conflicting_roi_collections" for i in report.issues)
    assert graph.rois == (old,)


def test_repeated_equal_collections_deduplicate_rows_not_annotation_slots():
    collection = "[(1,2,3,4),(1,2,3,4)]"
    graph = load_embed(images=[row(ROI_coords=collection), row(ROI_coords=collection)]).graph
    assert len(graph.rois) == 2
    assert [roi.roi_key for roi in graph.rois] == ["0", "1"]


def test_explicit_roi_rows_override_only_addressed_automatic_collections():
    graph = load_embed(images=[row(ROI_coords="[(1,2,3,4)]")], rois=[row(ROI_coords="[]")]).graph
    assert not graph.rois
    load_embed(images=[row(ROI_coords="[(1,2,3,4)]")], rois=[row(ROI_coords=None)], into=graph)
    assert not graph.rois


def test_roi_only_shell_preserves_parent_metadata_and_later_resolves():
    graph = load_embed(rois=[row(ROI_coords="[(1,2,3,4)]")]).graph
    image, roi = graph.images[0], graph.rois[0]
    load_embed(images=[row(Rows=123)], into=graph)
    assert graph.source_image("SOP") is image
    assert image.rois == (roi,) and image.height == 123
    load_embed(rois=[row(ROI_coords="[]")], into=graph)
    assert image.height == 123


def test_collection_replacement_under_merge_removes_manual_and_old_objects():
    graph = load_embed(images=[row(ROI_coords="[(1,2,3,4)]")]).graph
    image = graph.images[0]
    old = image.rois[0]
    manual = image.add_roi(RegionOfInterest((0,0,1,1), image.image_id, "manual"))
    load_embed(images=[row(ROI_coords="[(2,3,4,5)]")], mode="merge", into=graph)
    assert len(image.rois) == 1 and old.graph is None and manual.graph is None
    assert image.rois[0] is not old
    graph.register(manual)
    assert manual in image.rois


def test_invalid_path_can_load_explicit_identity_and_frame_facts_are_not_inferred():
    report = load_embed(images=[row(anon_dicom_path="invalid", uid="U", ImagesInAcquisition=10, FinalImageType="DBT", ROI_coords="[(0,0,1,1)]")], columns={"images":{"source_sop_instance_uid":"uid"}})
    assert report.graph.source_image("U") is not None
    assert report.graph.rois[0].source_frame_indices == ()
    assert [issue.code for issue in report.issues] == ["missing_image_identity_columns"]


def test_unbound_image_fields_and_merge_null_fields_preserve_current_values():
    graph = DatasetGraph()
    image = graph.register(MammogramImage("SOP", source_sop_instance_uid="SOP", height=123))
    load_embed(images=[row()], columns={"images":{"height":None}}, into=graph)
    assert image.height == 123
    load_embed(images=[row(Rows=None)], mode="merge", into=graph)
    assert image.height == 123
def test_depth_flags_align_with_each_roi_and_malformed_flags_preserve_snapshot():
    graph = load_embed(images=[row(ROI_coords="[(1,2,3,4),(5,6,7,8)]", ROI_frames="[[2],[3]]", ROI_depth_derived="[True,False]")]).graph
    first, second = graph.rois
    assert first.frame_provenance == "source_derived"
    assert second.frame_provenance == "source_supplied"
    assert first.frame_indices == (2,) and second.frame_indices == (3,)
    result = load_embed(images=[row(ROI_coords="[(1,2,3,4),(5,6,7,8)]", ROI_depth_derived="[True]")], into=graph)
    assert graph.rois == (first, second)
    assert any(issue.code == "invalid_roi_collection" for issue in result.issues)


def test_coordinate_frame_id_is_not_a_column_and_a_set_label_survives_reload():
    # No EMBED table has a coordinate-frame column; the label is set on objects.
    with pytest.raises(ValueError):
        load_embed(images=[row()], columns={"images": {"coordinate_frame_id": "frame"}})
    with pytest.raises(ValueError):
        load_embed(images=[row()], columns={"rois": {"coordinate_frame_id": "frame"}})
    graph = load_embed(images=[row(ROI_coords="[(1,2,10,20)]")]).graph
    image = graph.source_image("SOP")
    assert image.coordinate_frame_id is None and image.rois[0].coordinate_frame_id is None
    image.update(coordinate_frame_id="caller-frame")
    load_embed(images=[row(Rows=200)], into=graph)
    assert image.coordinate_frame_id == "caller-frame" and image.height == 200
