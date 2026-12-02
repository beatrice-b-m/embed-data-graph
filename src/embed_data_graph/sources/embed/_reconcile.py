"""The one rule set for combining source rows that describe the same entity.

Every adapter groups rows by entity identity and then asks the same three
questions, answered here once:

``combine``
    What does this group of rows say about each supplied field? A field is
    supplied when its column is present in any row, even with a null. Null
    cells carry no fact. Populated values are optionally converted (an
    unreadable value becomes unknown and is reported once per field as
    ``value_parse``) and compared; when rows disagree, the field becomes
    unknown and one ``conflicting_value`` WARNING lists the candidates in
    first-seen order.
``for_mode``
    Which of those values does this load apply? Refresh applies every supplied
    field, so an explicit null clears; merge applies populated or conflicting
    ones and fills gaps.
``reconcile_merge``
    In merge mode, a populated value that contradicts the populated value
    already stored becomes unknown, with a ``conflicting_value`` WARNING whose
    context has ``reason="merge"``.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, Hashable, Iterable, List, Mapping, MutableMapping, Optional, Set, Tuple, Union

from embed_data_graph.core.parsers import ParseError, Parser, is_missing, scalar
from embed_data_graph.core.source import Issue
from embed_data_graph.sources.embed.issue_codes import issue

Converter = Union[Callable[[Any], Any], Parser[Any]]
Comparison = Callable[[Any], Optional[Hashable]]

__all__ = ["Converter", "combine", "for_mode", "is_unknown", "reconcile_merge", "same"]


def same(left: Any, right: Any) -> bool:
    """Compare source values, tolerating array-like and unorderable scalars."""

    try:
        equal = left == right
        if type(equal) is bool:
            return equal
        item = getattr(equal, "item", None)
        return bool(item()) if callable(item) else False
    except (TypeError, ValueError):
        return repr(left) == repr(right)


def is_unknown(value: Any) -> bool:
    """Return whether a stored value carries no populated fact."""

    return value is None or (isinstance(value, Enum) and value.name == "UNKNOWN")


def _subject(grain: Optional[str], key: Any) -> Optional[Tuple[str, Hashable]]:
    """The entity an issue about ``key`` concerns: only entity grains name one."""

    from embed_data_graph.core.graph import KINDS
    return (grain, key) if grain in KINDS else None


def _context(grain: Optional[str], key: Any, field: str, **extra: Any) -> Dict[str, Any]:
    return {**({"grain": grain} if grain else {}), "identity": key, "field": field, **extra}


def combine(
    rows: Iterable[Tuple[Mapping[str, Any], Mapping[str, Optional[str]]]],
    *,
    grain: Optional[str],
    key: Any,
    issues: List[Issue],
    convert: Optional[Mapping[str, Converter]] = None,
    compare: Optional[Comparison] = None,
) -> Tuple[Dict[str, Any], Set[str]]:
    """Combine the supplied fields of rows that describe one entity.

    Parameters
    ----------
    rows : iterable of (row, columns)
        Each row with its semantic-field-to-physical-column map. A field whose
        column is None, or missing from a row, is not supplied by that row.
    grain, key : str or None, object
        The entity's kind and identity, named in issues; grain None for rows
        with no entity identity.
    issues : list
        Receives ``value_parse`` and ``conflicting_value`` issues.
    convert : mapping, optional
        Field to converter. A ``Parser`` raises ``ParseError`` for a populated
        cell it cannot read and returns None for a value the source writes for
        "not reported", which then carries no fact. A plain converter returns
        the typed value, or None (or raises) when it cannot read a populated
        cell. Fields without one keep the unboxed cell.
    compare : callable, optional
        Maps a value to the key it is compared by; None means missing. Default
        compares values with ``same``.

    Returns
    -------
    values : dict
        Field to its single value, or None when missing or in conflict, for
        every supplied field, in first-supplied order.
    conflicts : set of str
        Fields whose rows supplied different populated values.
    """

    candidates: Dict[str, List[Any]] = {}
    keys: Dict[str, Set[Hashable]] = {}
    unparsed: Set[str] = set()
    for row, columns in rows:
        for field, column in columns.items():
            if column is None or column not in row:
                continue
            seen = candidates.setdefault(field, [])
            raw = scalar(row[column])
            if is_missing(raw):
                continue
            value = raw
            converter = (convert or {}).get(field)
            if isinstance(converter, Parser):
                try:
                    value = converter.parse(raw)
                except ParseError:
                    value = None
                    if field not in unparsed:
                        unparsed.add(field)
                        issues.append(issue("value_parse", "A populated value could not be parsed and became unknown", subject=_subject(grain, key), context=_context(grain, key, field, value=raw, parser=converter.name)))
                if value is None:
                    continue
            elif converter is not None:
                try:
                    value = converter(raw)
                except (TypeError, ValueError, OverflowError, ArithmeticError):
                    value = None
                if value is None:
                    if field not in unparsed:
                        unparsed.add(field)
                        issues.append(issue("value_parse", "A populated value could not be parsed and became unknown", subject=_subject(grain, key), context=_context(grain, key, field, value=raw)))
                    continue
            if compare is not None:
                compared = compare(value)
                if compared is None or compared in keys.setdefault(field, set()):
                    continue
                keys[field].add(compared)
                seen.append(value)
            elif not any(same(value, item) for item in seen):
                seen.append(value)
    values: Dict[str, Any] = {}
    conflicts: Set[str] = set()
    for field, seen in candidates.items():
        values[field] = seen[0] if len(seen) == 1 else None
        if len(seen) > 1:
            conflicts.add(field)
            issues.append(issue("conflicting_value", "Conflicting populated values became unknown", subject=_subject(grain, key), context=_context(grain, key, field, values=list(seen))))
    return values, conflicts


def for_mode(values: Mapping[str, Any], conflicts: Set[str], merge: bool) -> Dict[str, Any]:
    """Keep every supplied value in refresh; in merge only populated or conflicting ones."""

    return {name: value for name, value in values.items() if not merge or value is not None or name in conflicts}


def reconcile_merge(
    current: Mapping[str, Any],
    updates: MutableMapping[str, Any],
    *,
    grain: str,
    key: Any,
    issues: List[Issue],
) -> None:
    """Turn merged values that contradict populated current values into unknowns.

    Merge fills gaps; it must not silently overwrite one populated fact with
    another. Each such update becomes unknown (None, or the enum's UNKNOWN
    member) and a ``conflicting_value`` warning with ``reason="merge"`` is
    recorded. ``updates`` is modified in place.
    """

    for name, value in list(updates.items()):
        existing = current.get(name)
        if is_unknown(value) or is_unknown(existing) or same(existing, value):
            continue
        updates[name] = getattr(type(existing), "UNKNOWN", None) if isinstance(existing, Enum) else None
        issues.append(issue("conflicting_value", "Merged value conflicts with the current value and became unknown", subject=_subject(grain, key), context=_context(grain, key, name, values=[existing, value], reason="merge")))
