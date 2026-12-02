"""Source-value helpers shared by every EMBED adapter.

One rule decides what counts as missing: None, pandas ``NA``/``NaT``, NaN and
blank or whitespace-only strings. NumPy-like scalars are unboxed first, so the
adapters never need a runtime dependency on NumPy or pandas.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional, Set

from embed_data_graph.core.parsers import code, identifier, is_missing, scalar, source_code, text, whole_number
from embed_data_graph.core.source import Issue
from embed_data_graph.sources.embed.issue_codes import issue

__all__ = ["cell", "code", "identifier", "is_missing", "scalar", "source_code", "text", "whole_number"]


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

    return issue("rows_outside_graph", "Rows addressing entities absent from the target graph were not loaded", context={"table": table, "rows": rows})
