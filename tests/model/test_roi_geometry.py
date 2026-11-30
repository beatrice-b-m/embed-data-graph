from embed_data_graph import MammogramImage, RegionOfInterest, ImageModality


def roi(coordinates, *, image_id="img-1", source_value="0", **fields):
    return RegionOfInterest(coordinates, image_id, source_value, **fields)


def test_roi_uses_canonical_half_open_yxyx_geometry() -> None:
    observed = roi((10, 20, 30, 50))

    assert observed.y_min == 10
    assert observed.x_min == 20
    assert observed.y_stop == 30
    assert observed.x_stop == 50
    assert observed.box.as_tuple() == (10, 20, 30, 50)
    assert not hasattr(observed, "y_max") and not hasattr(observed, "x_max")
    assert observed.height == 20
    assert observed.width == 30
    assert observed.area == 600
    assert observed.centroid == (20, 35)


def test_embed_roi_factory_preserves_inclusive_source_geometry():
    observed = RegionOfInterest.from_embed_coordinates((100,200,150,250), image_id="I", roi_key="0")
    assert observed.coordinates == (100,200,151,251)
    assert observed.area == 2601
    assert observed.source_coordinates == (100,200,150,250)
    pixel = RegionOfInterest.from_embed_coordinates((5,7,5,7), image_id="I", roi_key="1")
    assert pixel.area == 1


def test_image_identity_and_supplied_dbt_dimensions():
    image = MammogramImage("I", modality="dbt", height=2048, width=1536, frame_count=72, source_sop_instance_uid="SOP")
    assert image.modality is ImageModality.DBT
    assert image.identity == "I" and image.image_shape == (2048,1536)
    assert image.frame_count == 72
