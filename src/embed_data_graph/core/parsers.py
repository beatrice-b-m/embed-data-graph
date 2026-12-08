"""Scalar parsers: one declaration per way a raw source value becomes typed.

A ``Parser`` turns one raw source value into a typed value. A missing value
(None, NaN, pandas ``NA``/``NaT``, blank text) parses to None. A populated
value it cannot read raises ``ParseError``; it never becomes None silently.
Each parser also says how to compare raw values for conflict detection, what
its typed value is when unknown, which logical column type it projects to,
and, where one applies, its plausibility range for ``validate``.

The plain normalization functions here (``identifier``, ``text``, ``code``,
``source_code``, ``whole_number``, ``number``) are what the EMBED adapter
uses; the parsers wrap them so views can be declared over source columns.

Examples
--------
>>> NUMBER.parse("2.50")
2.5
>>> NUMBER.parse("  ") is None
True
>>> CLOCK_HOUR.plausible(13)
False
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from math import isfinite
from numbers import Integral, Real
from typing import Any, Callable, Dict, FrozenSet, Hashable, List, Mapping, Optional, Tuple, Type

from embed_data_graph.core.codes import Code, Vocabulary
from embed_data_graph.core.dates import parse_clinical_date, parse_clinical_day
from embed_data_graph.core.source import is_null_scalar

__all__ = [
    "BIRTH_YEAR",
    "CALENDAR_YEAR",
    "CLINICAL_DATETIME",
    "CLINICAL_DAY",
    "CLINICAL_DAY_TEXT",
    "CLOCK_HOUR",
    "CODE",
    "DICOM_MULTI_VALUE",
    "EXAM_AGE",
    "FLAG01",
    "HISTORY_AGE",
    "IDENTIFIER",
    "LIFE_EVENT_AGE",
    "MONTH",
    "NUMBER",
    "PIXEL_SPACING",
    "PLAUSIBILITY",
    "ParseError",
    "Parser",
    "TEXT",
    "WHOLE_NUMBER",
    "YES_NO",
    "code",
    "dicom_multi_value",
    "enum_parser",
    "identifier",
    "is_missing",
    "lenient_enum_parser",
    "number",
    "pixel_spacing",
    "plausibility_checks",
    "scalar",
    "source_code",
    "text",
    "vocabulary_parser",
    "whole_number",
]


class ParseError(ValueError):
    """A populated source value cannot be read by a parser."""


# -- plain normalization functions -------------------------------------------

def scalar(value: Any) -> Any:
    """Unbox a NumPy-like scalar through ``item()``; return other values unchanged."""

    if value is None or type(value) is str:
        return value
    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (str, bytes)):
        try:
            return item()
        except (TypeError, ValueError, OverflowError):
            return value
    return value


def is_missing(value: Any) -> bool:
    """Return whether a source value carries no fact: None, null scalars or blank text."""

    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return is_null_scalar(value)


def text(value: Any) -> Optional[str]:
    """Return stripped text, or None when missing."""

    if value is None:
        return None
    if type(value) is str:
        return value.strip() or None
    value = scalar(value)
    return None if is_missing(value) else str(value).strip()


def dicom_multi_value(value: Any) -> Optional[str]:
    r"""Return a DICOM multi-valued element as backslash text, or None when missing.

    Text is kept as written (stripped), whatever separator it uses. A
    sequence (a list or tuple from pydicom or parquet, or a NumPy array) is
    joined with the DICOM value separator ``\``, each value stripped, so every
    input format of one element gives the same text. An empty value inside
    a sequence is kept as an empty slot, so value positions do not shift.

    Parameters
    ----------
    value : object
        One raw cell.

    Returns
    -------
    str or None
        Backslash-separated values; None when missing or when every value of
        a sequence is empty.

    Examples
    --------
    >>> dicom_multi_value(["ORIGINAL", "PRIMARY"])
    'ORIGINAL\\PRIMARY'
    >>> dicom_multi_value(" ORIGINAL\\PRIMARY ")
    'ORIGINAL\\PRIMARY'
    """

    value = scalar(value)
    if is_missing(value):
        return None
    if isinstance(value, (str, bytes, bytearray)) or not hasattr(value, "__iter__"):
        return text(value)
    parts = [text(part) or "" for part in value]
    return "\\".join(parts) if any(parts) else None


def code(value: Any) -> Optional[str]:
    """Return a source code trimmed and uppercased for comparison, or None."""

    normalized = text(value)
    return None if normalized is None else normalized.upper()


_WHOLE_TEXT = re.compile(r"([+-]?\d+)\.0+")


def source_code(value: Any, *, uppercase: bool = True) -> Optional[str]:
    """Return a source code as comparable text, or None when missing.

    Whole numbers become their integer text, whether they arrive as numbers or
    as decimal text: ``2``, ``2.0`` and ``"2.0"`` all become ``"2"``, and
    ``"-5.0"`` becomes ``"-5"``. Only a trailing ``.0`` is removed, so leading
    zeros (``"030"``) and real decimals (``"1.5"``) are kept as written. Other
    text is trimmed and, unless ``uppercase`` is False, uppercased.

    Parameters
    ----------
    value : object
        A raw source cell: number, NumPy-like scalar or text.
    uppercase : bool, default True
        Uppercase text codes. False keeps the source case, for label-like
        codes such as the exam type ``"screening and diagnostic"``.

    Examples
    --------
    >>> source_code(1.0), source_code("1.0"), source_code(" b "), source_code("030")
    ('1', '1', 'B', '030')
    """

    value = scalar(value)
    if isinstance(value, Real) and not isinstance(value, bool) and isfinite(float(value)) \
            and float(value).is_integer():
        return str(int(float(value)))
    normalized = text(value)
    if normalized is None:
        return None
    whole = _WHOLE_TEXT.fullmatch(normalized)
    if whole is not None:
        return whole.group(1).lstrip("+") or "0"
    return normalized.upper() if uppercase else normalized


def identifier(value: Any) -> Optional[str]:
    """Return an identifier as stable text: ``1.0`` and ``1`` both become ``"1"``.

    Missing values, booleans and non-finite numbers return None.
    """

    if value is None:
        return None
    if type(value) is str:
        return value.strip() or None
    value = scalar(value)
    if is_missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, Integral):
        return str(int(value))
    if isinstance(value, Real):
        numeric = float(value)
        if not isfinite(numeric):
            return None
        return str(int(numeric)) if numeric.is_integer() else str(value)
    return str(value).strip()


def whole_number(value: Any) -> Optional[int]:
    """Return a whole number as int, or None when missing, fractional or not numeric."""

    value = scalar(value)
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return int(numeric) if isfinite(numeric) and numeric.is_integer() else None


def number(value: Any) -> Optional[float]:
    """Return a finite number (whole numbers as int), or None when not numeric."""

    value = scalar(value)
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not isfinite(numeric):
        return None
    return int(numeric) if numeric.is_integer() else numeric


_SPACING_SEPARATORS = re.compile(r"[,\\]")


def pixel_spacing(value: Any) -> Optional[Tuple[float, float]]:
    r"""Return a DICOM ``(row, column)`` spacing pair in mm, or None.

    Accepts every form EMBED writes: tuple-repr text with double or single
    quotes, or none (``("0.07", "0.07")``, ``('0.07', '0.07')``,
    ``(0.07, 0.07)``), list text, DICOM backslash text (``0.07\0.07``), and
    actual tuples, lists or other sequences of two numbers or numeric text.

    Parameters
    ----------
    value : object
        One raw cell.

    Returns
    -------
    tuple of (float, float) or None
        ``(row, column)`` spacing; None when missing or when the value is not
        exactly two finite positive numbers.

    Examples
    --------
    >>> pixel_spacing("('0.065', '0.07')")
    (0.065, 0.07)
    >>> pixel_spacing("0.1\\0.1")
    (0.1, 0.1)
    >>> pixel_spacing("0.1") is None
    True
    """

    value = scalar(value)
    if is_missing(value):
        return None
    parts: List[Any]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped[:1] in "([" and stripped[-1:] in ")]":
            stripped = stripped[1:-1]
        parts = [part.strip().strip("'\"").strip() for part in _SPACING_SEPARATORS.split(stripped)]
        if parts and parts[-1] == "":  # A one-element tuple's trailing comma.
            parts.pop()
    elif isinstance(value, (bytes, bytearray)) or not hasattr(value, "__iter__"):
        return None
    else:
        parts = list(value)
    if len(parts) != 2:
        return None
    pair: List[float] = []
    for part in parts:
        if isinstance(part, bool):
            return None
        try:
            numeric = float(scalar(part))
        except (TypeError, ValueError):
            return None
        if not isfinite(numeric) or numeric <= 0:
            return None
        pair.append(numeric)
    return pair[0], pair[1]


_YES_NO = {"YES": True, "Y": True, "NO": False, "N": False}


def _yes_no(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    return _YES_NO.get(code(value) or "")


# -- parsers -------------------------------------------------------------------

def _comparing(normalize: Callable[[Any], Any]) -> Callable[[Any], Hashable]:
    """Compare by ``normalize``; values it cannot read compare by ``repr``."""

    def compare(value: Any) -> Hashable:
        normalized = normalize(scalar(value))
        return normalized if normalized is not None else ("unparsed", repr(value))

    return compare


_compare_identifier = _comparing(identifier)


@dataclass(frozen=True)
class Parser[T]:
    """Turns one raw source value into a typed value.

    Attributes
    ----------
    name : str
        Parser name, used in ``value_parse`` issues.
    convert : callable
        Reads one populated, unboxed raw value; returns the typed value, or
        None when it cannot (``parse`` turns that into ``ParseError``).
    logical_type : str, optional
        Projection column type: ``"string"``, ``"integer"``, ``"number"``,
        ``"boolean"``, ``"datetime"`` or ``"scalar"`` (default).
    compare : callable, optional
        Normalizes a raw value for conflict tests, so ``1`` and ``"1"`` agree.
        Default compares identifier text.
    unknown : object, optional
        The typed value when the input is absent or in conflict. Default None;
        an enum parser uses its UNKNOWN member.
    bounds : callable, optional
        Returns the ``(minimum, maximum)`` plausibility range, read when
        ``validate`` runs so a range may depend on today's date. Default None:
        no range.
    not_reported : frozenset, optional
        ``compare`` keys of populated values that the source writes for "not
        reported", such as a life-event age of 0. They parse to None and are
        not errors; the raw value stays in ``source_values``. Default empty.
    """

    name: str
    convert: Callable[[Any], Optional[T]]
    logical_type: str = "scalar"
    compare: Callable[[Any], Hashable] = field(default=_compare_identifier)
    unknown: Optional[T] = None
    bounds: Optional[Callable[[], Tuple[float, float]]] = None
    not_reported: FrozenSet[Hashable] = frozenset()

    def parse(self, value: Any) -> Optional[T]:
        """Return the typed value; None for a missing or not-reported value.

        Raises
        ------
        ParseError
            ``value`` is populated but this parser cannot read it.
        """

        value = scalar(value)
        if is_missing(value):
            return None
        if self.not_reported and self.compare(value) in self.not_reported:
            return None
        parsed = self.convert(value)
        if parsed is None:
            raise ParseError(f"{self.name} cannot parse {value!r}")
        return parsed

    def plausible(self, value: Any) -> bool:
        """Whether a typed value is finite and inside ``bounds``; True with no bounds."""

        if self.bounds is None:
            return True
        if not isinstance(value, Real) or not isfinite(float(value)):
            return False
        lower, upper = self.bounds()
        return lower <= float(value) <= upper


def _flag01(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    return {1: True, 0: False}.get(whole_number(value))  # type: ignore[arg-type]


IDENTIFIER: Parser[str] = Parser("identifier", identifier, "string")
"""Identifier text; ``1.0`` and ``1`` agree."""
TEXT: Parser[str] = Parser("text", text, "string")
"""Stripped text."""
DICOM_MULTI_VALUE: Parser[str] = Parser("dicom_multi_value", dicom_multi_value, "string",
                                         compare=_comparing(dicom_multi_value))
"""DICOM multi-valued element as backslash text, from text or any sequence
(``dicom_multi_value``); the spellings of one value agree."""
CODE: Parser[str] = Parser("code", code, "string", compare=_comparing(code))
"""Trimmed, uppercased source code without a vocabulary."""
NUMBER: Parser[float] = Parser("number", number, "number", compare=_comparing(number))
"""Finite number; whole numbers become int."""
WHOLE_NUMBER: Parser[int] = Parser("whole_number", whole_number, "integer",
                                   compare=_comparing(whole_number))
"""Whole number; ``"3.0"`` reads as 3, ``"3.5"`` fails."""
FLAG01: Parser[bool] = Parser("flag01", _flag01, "boolean")
"""DICOM/EMBED 0/1 flag as bool; True and False pass through."""
YES_NO: Parser[bool] = Parser("yes_no", _yes_no, "boolean", compare=_comparing(_yes_no))
"""``YES``/``NO`` text flag (``Y``/``N`` too, any case) as bool, such as DICOM
``BreastImplantPresent``; True and False pass through. A missing value is None,
never False."""
PIXEL_SPACING: Parser[Tuple[float, float]] = Parser("pixel_spacing", pixel_spacing, "scalar",
                                                     compare=_comparing(pixel_spacing))
"""DICOM ``(row, column)`` spacing in mm, from tuple or list text with any
quoting, backslash text, or a sequence (``pixel_spacing``); the spellings of one
pair agree."""
CLINICAL_DAY: Parser[date] = Parser("clinical_day", parse_clinical_day, "datetime",
                                    compare=_comparing(parse_clinical_day))
"""Reported calendar day, by the shared clinical date grammar."""
CLINICAL_DAY_TEXT: Parser[str] = Parser("clinical_day", lambda value: None if (day := parse_clinical_day(value))
                                         is None else day.isoformat(), "datetime",
                                         compare=_comparing(parse_clinical_day))
"""Reported calendar day as ISO ``YYYY-MM-DD`` text, for attributes typed ``str``
such as ``Exam.exam_date``; a datetime64 cell and its CSV text give one value."""
CLINICAL_DATETIME: Parser[datetime] = Parser("clinical_datetime", parse_clinical_date, "datetime",
                                             compare=_comparing(parse_clinical_date))
"""Naive-UTC instant, by the shared clinical date grammar."""


def vocabulary_parser(vocabulary: Vocabulary, *, uppercase: bool = True) -> Parser[Code]:
    """Parser decoding a source code to a ``Code`` with its vocabulary meaning.

    The raw value is read with ``source_code`` for both decoding and
    comparison, so ``3``, ``3.0`` and ``"3.0"`` decode to the same ``Code("3")``
    and never conflict. Unknown codes are kept with ``meaning=None``; they are
    not parse errors.

    Parameters
    ----------
    vocabulary : Vocabulary
        The code list that supplies meanings.
    uppercase : bool, default True
        Uppercase the decoded code text; False keeps label-like codes in the
        source case. The lookup and the comparison ignore case either way.

    Examples
    --------
    >>> from embed_data_graph.core.codes import Vocabulary
    >>> density = vocabulary_parser(Vocabulary("density", {"3": "Heterogeneously dense"}))
    >>> density.parse("3.0").meaning
    'Heterogeneously dense'
    >>> density.compare(3) == density.compare("3.0")
    True
    """

    def convert(value: Any) -> Optional[Code]:
        return vocabulary.decode(source_code(value, uppercase=uppercase))

    return Parser(f"code:{vocabulary.name}", convert, "string",
                  compare=_comparing(source_code))


def enum_parser[E: Enum](enum: Type[E]) -> Parser[E]:
    """Parser reading a coercible enum; unrecognized text is a parse error.

    The enum's ``coerce`` classmethod is used, and its UNKNOWN member is the
    parser's unknown value. A value that coerces to UNKNOWN without spelling
    it is unrecognized, so ``parse`` raises ``ParseError``.
    """

    unknown = getattr(enum, "UNKNOWN", None)
    coerce: Callable[[Any], E] = getattr(enum, "coerce")

    def convert(value: Any) -> Optional[E]:
        result = coerce(value)
        if unknown is not None and result is unknown and code(value) not in {"UNKNOWN", str(unknown.value).upper()}:
            return None
        return result

    return Parser(f"enum:{enum.__name__}", convert, "string", unknown=unknown)


def lenient_enum_parser[E: Enum](enum: Type[E]) -> Parser[E]:
    """Parser reading a coercible enum that never fails on a populated value.

    For source columns whose valid codes outnumber the enum, such as DICOM
    ``ViewPosition`` (``XCCM``, ``AT``, ``SPECIMEN`` ...) or EMBED
    ``FinalImageType`` (``ROI_SSC``, ``other``). An unrecognized code reads as
    the UNKNOWN member and is not a ``value_parse`` error; the code itself is
    kept by a text view of the same column and in ``source_values``.

    Examples
    --------
    >>> from embed_data_graph.core.primitives import ViewPosition
    >>> lenient_enum_parser(ViewPosition).parse("XCCM")
    <ViewPosition.UNKNOWN: 'UNKNOWN'>
    """

    unknown = getattr(enum, "UNKNOWN", None)
    coerce: Callable[[Any], E] = getattr(enum, "coerce")
    return Parser(f"lenient_enum:{enum.__name__}", coerce, "string", compare=_comparing(code), unknown=unknown)


# -- plausibility ranges (CORE-10) -----------------------------------------------

HISTORY_AGE: Parser[float] = Parser("history_age", number, "number", bounds=lambda: (0, 130))
"""Reported age in a patient history, 0–130."""
LIFE_EVENT_AGE: Parser[float] = Parser("life_event_age", number, "number", compare=_comparing(number),
                                       not_reported=frozenset({0}))
"""Reported age at menarche, menopause or first pregnancy; 0 means not reported."""
EXAM_AGE: Parser[float] = Parser("exam_age", number, "number", compare=_comparing(number), bounds=lambda: (1, 89))
"""Patient age at exam; EMBED top-codes at 89, and zero is a data-quality error."""
BIRTH_YEAR: Parser[int] = Parser("birth_year", whole_number, "integer", bounds=lambda: (1800, date.today().year))
"""Birth year, 1800 to the current year."""
CALENDAR_YEAR: Parser[float] = Parser("calendar_year", number, "number", bounds=lambda: (1, 9999))
"""Reported calendar year."""
MONTH: Parser[float] = Parser("month", number, "number", bounds=lambda: (1, 12))
"""Reported month, 1–12."""
CLOCK_HOUR: Parser[int] = Parser("clock_hour", whole_number, "integer", bounds=lambda: (1, 12))
"""Clock-face hour, 1–12."""

PLAUSIBILITY: Mapping[str, Mapping[str, Parser[Any]]] = {
    "Exam": {"patient_age": EXAM_AGE},
    "Patient": {"birth_year": BIRTH_YEAR},
    "HistoryTimeEstimate": {"age": HISTORY_AGE, "year": CALENDAR_YEAR, "month": MONTH},
    "ClockFacePosition": {"hour": CLOCK_HOUR},
}
"""Plausibility-checked fields by the name of the class that declares them.

``validate`` applies a range only to the class it belongs to, so a consumer
attribute that happens to be called ``hour`` is not checked as a clock hour.
"""


def plausibility_checks(obj: Any) -> Tuple[Tuple[str, Parser[Any]], ...]:
    """The ``(field, parser)`` range checks that apply to ``obj``, subclasses included."""

    checks: Dict[str, Parser[Any]] = {}
    for klass in reversed(type(obj).__mro__):
        checks.update(PLAUSIBILITY.get(klass.__name__, {}))
    return tuple(checks.items())
