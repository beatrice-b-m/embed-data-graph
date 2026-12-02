"""C3 / CORE2-4: scalar parsers and plausibility ranges."""

from datetime import date

import pytest

from embed_data_graph import Laterality, Patient, validate
from embed_data_graph.core.anatomy import ClockFacePosition
from embed_data_graph.core.codes import Vocabulary
from embed_data_graph.core.parsers import (
    CLINICAL_DAY, FLAG01, IDENTIFIER, NUMBER, PIXEL_SPACING, WHOLE_NUMBER, YES_NO, ParseError, enum_parser,
    source_code, vocabulary_parser,
)


@pytest.mark.parametrize("parser, raw, expected", [
    (IDENTIFIER, 1.0, "1"), (NUMBER, " 2.5 ", 2.5), (NUMBER, "3", 3), (WHOLE_NUMBER, "3.0", 3),
    (FLAG01, "1", True), (FLAG01, 0, False), (FLAG01, "1.0", True), (FLAG01, "0.0", False),
    (CLINICAL_DAY, "20200102", date(2020, 1, 2)),
    (YES_NO, "YES", True), (YES_NO, " no ", False), (YES_NO, False, False),
    (WHOLE_NUMBER, "999999999.0", 999999999), (WHOLE_NUMBER, "-1", -1),
])
def test_parse(parser, raw, expected):
    assert parser.parse(raw) == expected


@pytest.mark.parametrize("parser", [IDENTIFIER, NUMBER, FLAG01, CLINICAL_DAY, YES_NO, PIXEL_SPACING])
def test_missing_is_none_not_an_error(parser):
    for missing in (None, "", "  ", float("nan")):
        assert parser.parse(missing) is None


@pytest.mark.parametrize("parser, raw", [(NUMBER, "abc"), (WHOLE_NUMBER, "3.5"), (FLAG01, "2"),
                                         (CLINICAL_DAY, "not a date"), (YES_NO, "MAYBE"), (YES_NO, "1"),
                                         (PIXEL_SPACING, "0.07"), (PIXEL_SPACING, "('0.07', 'x')"),
                                         (PIXEL_SPACING, "(0.07, 0.07, 0.07)"), (PIXEL_SPACING, "(0, 0.07)")])
def test_unreadable_values_raise(parser, raw):
    with pytest.raises(ParseError, match=parser.name):
        parser.parse(raw)


@pytest.mark.parametrize("raw", ['("0.07", "0.065")', "('0.07', '0.065')", "(0.07, 0.065)", "[0.07, 0.065]",
                                 "0.07\\0.065", ("0.07", "0.065"), [0.07, 0.065], ('0.07', 0.065)])
def test_pixel_spacing_reads_every_observed_form_as_row_then_column(raw):
    assert PIXEL_SPACING.parse(raw) == (0.07, 0.065)
    assert PIXEL_SPACING.compare(raw) == PIXEL_SPACING.compare("('0.07', '0.065')")


def test_compare_treats_spellings_of_one_value_as_equal():
    assert NUMBER.compare("1") == NUMBER.compare(1.0) and NUMBER.compare(0) == NUMBER.compare("0")
    assert IDENTIFIER.compare(" A1 ") == IDENTIFIER.compare("A1")
    assert NUMBER.compare("x") != NUMBER.compare("y")


def test_enum_and_vocabulary_parsers():
    side = enum_parser(Laterality)
    assert side.parse("L") is Laterality.LEFT and side.unknown is Laterality.UNKNOWN
    with pytest.raises(ParseError):
        side.parse("sideways")
    decoded = vocabulary_parser(Vocabulary("demo", {"B": "Biopsy"})).parse(" b ")
    assert decoded.meaning == "Biopsy"


@pytest.mark.parametrize("raw, expected", [
    (1, "1"), (1.0, "1"), ("1.0", "1"), (" 22.00 ", "22"), ("-5.0", "-5"), ("030", "030"), ("1.5", "1.5"),
    (" b ", "B"), (None, None), ("  ", None),
])
def test_source_code_reads_whole_numbers_as_integer_text(raw, expected):
    assert source_code(raw) == expected


def test_vocabulary_parser_decodes_and_compares_through_source_code():
    density = vocabulary_parser(Vocabulary("density", {"3": "Heterogeneously dense"}))
    decoded = {density.parse(raw) for raw in (3, 3.0, "3", "3.0")}
    assert len(decoded) == 1 and decoded.pop().meaning == "Heterogeneously dense"
    assert len({density.compare(raw) for raw in (3, 3.0, "3", "3.0")}) == 1
    label = vocabulary_parser(Vocabulary("type", {"SCREEN": "Screening"}), uppercase=False)
    assert label.parse("Screen").code == "Screen" and label.compare("Screen") == label.compare("SCREEN")


def test_ranges_apply_only_to_the_declaring_class():
    class Visit:
        hour = 30

    assert validate(Visit()).issues == ()
    assert [issue.code for issue in validate(ClockFacePosition(13)).issues] == ["plausible_hour"]

    class ResearchPatient(Patient):
        pass

    assert [i.code for i in validate(ResearchPatient("P", birth_year=1700)).issues] == ["plausible_birth_year"]
