"""embed_box: the one conversion to EMBED inclusive coordinates (Q8, B20)."""

import math
import random

import pytest

from embed_data_graph import Box, RegionOfInterest, embed_box


def notebook_embed_box(coordinates, height, width):
    """The validated rule from embed-roi-curation's run-curation.ipynb, verbatim."""
    if not all(math.isfinite(v) for v in coordinates):
        return None
    y0, x0, y1, x1 = (round(v) if abs(v - round(v)) < 1e-6 else v for v in coordinates)

    def axis(lo, hi, size):
        first = math.floor(lo)
        last = first if hi <= lo else math.ceil(hi) - 1
        return max(0, first), min(size - 1, last)

    (top, bottom), (left, right) = axis(y0, y1, height), axis(x0, x1, width)
    if top > bottom or left > right:
        return None
    return [int(top), int(left), int(bottom), int(right)]


def test_matches_the_validated_notebook_rule():
    rng = random.Random(0)
    for _ in range(5000):
        box = tuple(rng.choice([rng.uniform(-20, 120), float(rng.randint(-20, 120)),
                                rng.randint(0, 100) + rng.choice([1e-7, -1e-7, 0.5])]) for _ in range(4))
        assert embed_box(box, 100, 80) == notebook_embed_box(box, 100, 80), box


@pytest.mark.parametrize("inclusive", [(0, 0, 0, 0), (10, 20, 30, 50), (0, 0, 99, 79), (5, 7, 5, 7)])
def test_round_trips_every_integer_embed_box(inclusive):
    roi = RegionOfInterest.from_embed_coordinates(inclusive, image_id="I", roi_key="0")
    assert embed_box(roi.coordinates, 100, 80) == list(inclusive)
    assert embed_box(roi.box, 100, 80) == list(inclusive)


def test_points_lines_inverted_and_unusable_boxes():
    assert embed_box((5, 5, 5, 5), 100, 100) == [5, 5, 5, 5]          # point
    assert embed_box((5, 2, 5, 9), 100, 100) == [5, 2, 5, 8]          # horizontal line
    assert embed_box((9, 5, 5, 9), 100, 100) == [9, 5, 9, 8]          # inverted axis covers its start
    assert embed_box((-10, -10, 5, 5), 100, 100) == [0, 0, 4, 4]      # clipped
    assert embed_box((200, 200, 300, 300), 100, 100) is None          # wholly outside
    assert embed_box((float("nan"), 0, 1, 1), 100, 100) is None       # not finite
    assert embed_box(Box(1.0000004, 2, 3, 4), 100, 100) == [1, 2, 2, 3]  # snapped noise


def test_wrong_argument_types_raise():
    with pytest.raises(TypeError):
        embed_box(("a", 0, 1, 1), 100, 100)
    with pytest.raises(TypeError):
        embed_box((0, 1, 1), 100, 100)
