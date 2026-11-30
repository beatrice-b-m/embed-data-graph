"""UX-4c: Code.matches replaces the silent ``code == "S"`` trap."""

import pytest

from embed_data_graph import Code


def test_matches_text_ignoring_case_and_whitespace():
    code = Code("S", "Suspicious")
    assert code.matches("S") and code.matches(" s ") and code.matches("M", "S")
    assert not code.matches("M") and not code.matches()
    assert code != "S"


def test_multi_part_codes_match_as_sets():
    code = Code("B,U", tokens=("B", "U"))
    assert code.matches("U, B") and code.matches("b,u")
    assert not code.matches("B")
    assert code.matches(Code("U,B", tokens=("U", "B")))


def test_non_text_candidates_raise():
    with pytest.raises(TypeError):
        Code("1").matches(1)  # type: ignore[arg-type]
