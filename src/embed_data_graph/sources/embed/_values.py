"""Source-value helpers shared by every EMBED adapter.

One rule decides what counts as missing: None, pandas ``NA``/``NaT``, NaN and
blank or whitespace-only strings. NumPy-like scalars are unboxed first, so the
adapters never need a runtime dependency on NumPy or pandas.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Iterable, Mapping, MutableMapping, Optional, Set

from embed_data_graph.core.parsers import code, identifier, is_missing, scalar, text, whole_number
from embed_data_graph.core.source import Issue, IssueSeverity

__all__ = ["cell", "code", "identifier", "is_missing", "scalar", "text", "whole_number"]


def cell(row: Mapping[str, Any], column: Optional[str]) -> Any:
    """Return the row's unboxed value for a bound column, or None when missing."""

    if column is None:
        return None
    value = row.get(column)
    if value is None:
        return None
    if type(value) is str:
        return value if value.strip() else None
    value = scalar(value)
    return None if is_missing(value) else value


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


def reconcile_merge(
    current: Mapping[str, Any],
    updates: MutableMapping[str, Any],
    *,
    grain: str,
    key: Any,
    issues: list[Issue],
) -> None:
    """Turn merged values that contradict populated current values into unknowns.

    Merge fills gaps; it must not silently overwrite one populated fact with
    another. For each populated update whose field already holds a different
    populated value, the update becomes unknown (None, or the enum's UNKNOWN
    member) and a warning is recorded.
    ``updates`` is modified in place.
    """

    for name, value in list(updates.items()):
        existing = current.get(name)
        if is_unknown(value) or is_unknown(existing) or same(existing, value):
            continue
        # An enum field becomes its UNKNOWN member rather than None.
        updates[name] = getattr(type(existing), "UNKNOWN", None) if isinstance(existing, Enum) else None
        issues.append(
            Issue(
                code=f"conflicting_{grain}_{name}",
                message="Merged value conflicts with the current value and became unknown",
                severity=IssueSeverity.WARNING,
                context={"identity": key, "field": name, "values": [existing, value]},
            )
        )


Claims = Dict[str, Dict[str, Set[str]]]
"""Source patient claims one invocation supplied: accession to table to IDs."""


def record_claims(claims: Claims, accession: str, table: str, patient_ids: Iterable[str]) -> None:
    """Record the patient IDs that ``table``'s rows claim for an exam."""

    claims.setdefault(accession, {}).setdefault(table, set()).update(patient_ids)


def outside_graph_issue(table: str, rows: int) -> Issue:
    """Report rows that ``parents="existing"`` did not load, one issue per table.

    The rows address a patient, exam or image that is absent from the target
    graph. Skipping them is requested behavior, so the severity is INFO.
    """

    return Issue(
        code="rows_outside_graph",
        message="Rows addressing entities absent from the target graph were not loaded",
        severity=IssueSeverity.INFO,
        context={"table": table, "rows": rows},
    )
