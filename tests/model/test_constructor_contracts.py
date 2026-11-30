"""B21: key stripping, source coercion and keyword-only constructors."""

import pytest

from embed_data_graph import Exam, Finding, Laterality, MammogramImage, Patient, RegionOfInterest, SourceRef


def test_image_and_roi_keys_are_stripped():
    assert MammogramImage(" I1 ").image_id == "I1"
    roi = RegionOfInterest((0, 0, 1, 1), " I1 ", " 0 ")
    assert (roi.image_id, roi.roi_key) == ("I1", "0")


@pytest.mark.parametrize("make", [
    lambda source: Patient("P", source=source),
    lambda source: Exam("A", source=source),
    lambda source: Finding("A", "1", laterality="L", source=source),
])
def test_source_must_be_a_source_ref(make):
    ref = SourceRef("scope", "t", 0)
    assert make(ref).source is ref
    assert make(None).source is None
    with pytest.raises(TypeError):
        make({"table": "t"})


def test_finding_side_cannot_be_passed_positionally():
    finding = Finding("A", "2", laterality=Laterality.RIGHT)
    assert finding.identity == ("A", "2") and finding.laterality is Laterality.RIGHT
    with pytest.raises(TypeError):
        Finding("A", "L", "2")  # type: ignore[misc]
    with pytest.raises(TypeError):
        Patient("P", "F")  # type: ignore[misc]
