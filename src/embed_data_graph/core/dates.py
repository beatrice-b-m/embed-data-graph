"""One clinical date grammar shared by loading, validation and projection.

EMBED tables write dates as ISO text (optionally with a time and UTC offset),
as eight-digit ``YYYYMMDD`` text or integers (also ``YYYYMMDD.0``, the
text of a float-read cell), or as US ``MM/DD/YYYY`` text.
Typed inputs (``date``, ``datetime``, pandas ``Timestamp``) are accepted too.
The grammar is explicit: other ``fromisoformat`` extensions such as ISO week
dates are not dates here, so results are identical on every supported Python.

Two readings exist because they answer different questions:

* :func:`parse_clinical_day` returns the calendar day **as reported**, never
  shifted by a UTC offset. Identity, validation and as-of lookups use it, so
  an evening timestamp with an offset keeps its clinical day.
* :func:`parse_clinical_date` returns a naive UTC ``datetime`` that keeps the
  time of day and normalizes offsets. Tabular projection uses it.

Both return None for missing values (None, blank text, NaN, pandas ``NaT`` or
``NA``) and for text outside the grammar. Neither raises.

Examples
--------
>>> parse_clinical_day("2020-01-02T23:30:00-05:00")
datetime.date(2020, 1, 2)
>>> parse_clinical_date("2020-01-02T23:30:00-05:00")
datetime.datetime(2020, 1, 3, 4, 30)
>>> parse_clinical_day("03/04/2020"), parse_clinical_day(20200304)
(datetime.date(2020, 3, 4), datetime.date(2020, 3, 4))
>>> parse_clinical_day("20200304.0")
datetime.date(2020, 3, 4)
>>> parse_clinical_day("2020-W01-1") is None
True
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from embed_data_graph.core.source import is_null_scalar

_ISO = re.compile(
    r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})"
    r"(?:[T ](?P<H>\d{2}):(?P<M>\d{2})(?::(?P<S>\d{2})(?:\.(?P<f>\d{1,6}))?)?"
    r"(?P<tz>Z|[+-]\d{2}:?\d{2})?)?"
)
# A trailing ".0" is the text of a float-read YYYYMMDD cell (S3-012).
_COMPACT = re.compile(r"(?P<y>\d{4})(?P<m>\d{2})(?P<d>\d{2})(?:\.0+)?")
_US = re.compile(r"(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>\d{4})")


def _offset(text: Optional[str]) -> Optional[timezone]:
    if text is None:
        return None
    if text == "Z":
        return timezone.utc
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    return timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))


def _parse(value: Any) -> Optional[datetime]:
    """Return an aware or naive datetime as written, or None."""

    if is_null_scalar(value):
        return None
    if isinstance(value, datetime):
        return value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        value = str(value)
    elif isinstance(value, float):
        if not value.is_integer():
            return None
        value = str(int(value))
    elif not isinstance(value, str):
        item = getattr(value, "item", None)  # NumPy scalars
        return _parse(item()) if callable(item) else None
    text = value.strip()
    if not text:
        return None
    try:
        match = _ISO.fullmatch(text)
        if match:
            fraction = (match["f"] or "0").ljust(6, "0")
            return datetime(int(match["y"]), int(match["m"]), int(match["d"]),
                            int(match["H"] or 0), int(match["M"] or 0), int(match["S"] or 0),
                            int(fraction), tzinfo=_offset(match["tz"]))
        match = _COMPACT.fullmatch(text) or _US.fullmatch(text)
        if match:
            return datetime(int(match["y"]), int(match["m"]), int(match["d"]))
    except ValueError:  # impossible calendar values such as 2020-02-30
        return None
    return None


def parse_clinical_day(value: Any) -> Optional[date]:
    """Return the calendar day as reported, or None.

    Parameters
    ----------
    value : Any
        A date, datetime, pandas ``Timestamp``, ISO text (optionally with time
        and offset), ``YYYYMMDD`` text (optionally ``YYYYMMDD.0``) or
        integer, or ``MM/DD/YYYY`` text.

    Returns
    -------
    datetime.date or None
        The reported calendar day. A UTC offset never moves the day. None for
        missing values and for text outside the grammar.
    """

    parsed = _parse(value)
    return None if parsed is None else parsed.date()


def parse_clinical_date(value: Any) -> Optional[datetime]:
    """Return a naive UTC ``datetime`` that keeps the time of day, or None.

    Parameters
    ----------
    value : Any
        The same inputs as :func:`parse_clinical_day`.

    Returns
    -------
    datetime.datetime or None
        Offsets are converted to UTC and dropped; values without an offset are
        returned as written. Dates without a time are at midnight. None for
        missing values and for text outside the grammar. No range is enforced;
        projection applies its own pandas nanosecond bounds.
    """

    parsed = _parse(value)
    if parsed is None:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


__all__ = ["parse_clinical_date", "parse_clinical_day"]
