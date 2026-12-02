"""MagView location and depth codes, normalized through load_embed."""

from __future__ import annotations

from typing import Optional

import pytest

from embed_data_graph import Finding, load_embed
from embed_data_graph.core.anatomy import (
    AnatomicalLocationCategory,
    DepthThird,
    MedialLateralAxis,
    SuperiorInferiorAxis,
)
from embed_data_graph.core.primitives import Laterality


def finding(side: str, location: Optional[str], depth: Optional[str] = None) -> Finding:
    row = {"empi_anon": "P", "acc_anon": "A", "numfind": "1", "side": side, "location": location, "depth": depth}
    result = load_embed(magview=[row]).graph.finding("A", "1")
    assert result is not None
    return result


def warning_codes(item: Finding) -> set[str]:
    """Codes of the load issues about this finding (MODEL-10: warnings are issues)."""

    assert item.graph is not None
    return {issue.code for issue in item.graph.load_issues if issue.subject == ("finding", item.key)}


def position(item: Finding):
    assert item.anatomical_position is not None
    return item.anatomical_position


def test_clock_mapping_is_laterality_aware() -> None:
    left, right = position(finding("L", "3")), position(finding("R", "3"))

    assert left.clock_position.hour == 3
    assert left.quadrant.ml is MedialLateralAxis.LATERAL
    assert right.quadrant.ml is MedialLateralAxis.MEDIAL
    assert left.quadrant.si is SuperiorInferiorAxis.CENTRAL
    assert right.quadrant.si is SuperiorInferiorAxis.CENTRAL


def test_location_column_clock_code_uses_clock_mapping() -> None:
    item = finding("L", "10")

    assert position(item).clock_position.hour == 10
    assert position(item).quadrant.ml is MedialLateralAxis.MEDIAL
    assert position(item).quadrant.si is SuperiorInferiorAxis.SUPERIOR
    assert item.source_location_codes == {"location": "10"} and not warning_codes(item)


def test_explicit_depth_takes_precedence_over_location_default() -> None:
    item = finding("R", "S", depth="P")

    assert position(item).location_category is AnatomicalLocationCategory.SUBAREOLAR
    assert position(item).quadrant.ml is MedialLateralAxis.CENTRAL
    assert position(item).quadrant.si is SuperiorInferiorAxis.CENTRAL
    assert position(item).quadrant.depth is DepthThird.POSTERIOR
    assert "conflicting_depth" in warning_codes(item)


def test_named_retroareolar_location_is_preserved() -> None:
    result = position(finding("L", "retroareolar"))

    assert result.location_category is AnatomicalLocationCategory.RETROAREOLAR
    assert result.quadrant.ml is MedialLateralAxis.CENTRAL
    assert result.quadrant.si is SuperiorInferiorAxis.CENTRAL
    assert result.quadrant.depth is DepthThird.ANTERIOR


def test_named_central_location_is_preserved() -> None:
    result = position(finding("R", "C"))

    assert result.location_category is AnatomicalLocationCategory.CENTRAL
    assert result.quadrant.ml is MedialLateralAxis.CENTRAL
    assert result.quadrant.si is SuperiorInferiorAxis.CENTRAL


def test_named_axillary_tail_location_is_preserved() -> None:
    result = position(finding("L", "T"))

    assert result.location_category is AnatomicalLocationCategory.AXILLARY_TAIL
    assert result.quadrant.si is SuperiorInferiorAxis.SUPERIOR
    assert result.quadrant.depth is DepthThird.POSTERIOR


def test_unknown_codes_are_reported_without_failing() -> None:
    item = finding("L", "??", depth="deep")

    assert position(item).laterality is Laterality.LEFT
    assert position(item).quadrant.ml is MedialLateralAxis.UNKNOWN
    assert position(item).quadrant.depth is DepthThird.UNKNOWN
    assert {"unknown_location_code", "unknown_depth_code"}.issubset(warning_codes(item))


def test_clock_quadrant_conflict_warns_and_prefers_clock_axes() -> None:
    item = finding("L", "3,IN")

    assert position(item).clock_position.hour == 3
    assert position(item).quadrant.ml is MedialLateralAxis.LATERAL
    assert position(item).quadrant.si is SuperiorInferiorAxis.CENTRAL
    assert "conflicting_clock_quadrant" in warning_codes(item)


@pytest.mark.parametrize("depth", ["1", "5", "9", 9.0])
def test_grid_depth_codes_are_known_but_name_no_third(depth) -> None:
    """S4-008: digits 1-9 are the catalog's 1A-3C grid codes."""

    item = finding("L", "UO", depth=depth)
    assert "unknown_depth_code" not in warning_codes(item)
    assert position(item).quadrant.depth is DepthThird.UNKNOWN


def test_location_issues_name_the_field_and_raw_value() -> None:
    item = finding("L", "??", depth="deep")
    assert item.graph is not None
    found = {(issue.code, issue.context["field"], issue.context["value"]) for issue in item.graph.load_issues}
    assert {("unknown_location_code", "location", "??"), ("unknown_depth_code", "depth", "deep")} <= found
