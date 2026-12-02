"""EMBED normalization for verified procedures and pathology evidence."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Optional

from embed_data_graph.clinical.pathology import (
    PathologyObservation,
    PathologySeverity,
)
from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.dates import parse_clinical_day
from embed_data_graph.core.source import Issue, SourceRef
from embed_data_graph.sources.embed.issue_codes import issue
from embed_data_graph.sources.embed._values import cell, identifier, source_code, text
from embed_data_graph.sources.embed.vocabulary import BREAST_LOCATION, PATHOLOGY_DESCRIPTOR, PROCEDURE_TYPE


def physical_columns(columns: Mapping[str, Optional[str]], fields: Iterable[str]) -> dict[str, Optional[str]]:
    """Map semantic identity fields to the physical columns bound to them.

    ``performed_date`` falls back to the ``procedure_date`` binding, as
    ``normalize_procedure`` reads it. An unbound field maps to None. Missing-
    identity issues carry this as ``context["columns"]`` so a researcher can
    tell a mapping error from blank source values.
    """

    result: dict[str, Optional[str]] = {}
    for name in fields:
        physical = columns.get(name)
        if physical is None and name == "performed_date":
            physical = columns.get("procedure_date")
        result[name] = physical
    return result


def normalize_procedure(
    row: Mapping[str, Any],
    columns: Mapping[str, Optional[str]],
    source: Optional[SourceRef] = None,
) -> tuple[Optional[Procedure], tuple[Issue, ...]]:
    """Normalize one performed procedure without guessing missing identity.

    Parameters
    ----------
    row : mapping
        Source column names to raw values; not mutated.
    columns : mapping
        Semantic field names to physical columns; None bindings omit fields.
        Use the matching map from resolve_columns for EMBED defaults.
    source : SourceRef or None
        Physical diagnostic provenance, not clinical identity.

    Returns
    -------
    Procedure or None, tuple of Issue
        Resolved entity only with complete patient/date/type/known-side identity.
        Missing components produce None and an incomplete_procedure_identity issue.

    Notes
    -----
    No graph is mutated, no files are read and no scientific validity is inferred.
    """

    patient_id = identifier(cell(row, columns.get("patient_id")))
    raw_date = cell(row, columns.get("performed_date", columns.get("procedure_date")))
    performed_date, date_unparsed = canonical_procedure_date(raw_date)
    procedure_type = PROCEDURE_TYPE.decode(source_code(cell(row, columns.get("procedure_type"))))
    laterality = Laterality.coerce(text(cell(row, columns.get("laterality"))))
    missing = tuple(
        name
        for name, value in (
            ("patient_id", patient_id),
            ("performed_date", performed_date),
            ("procedure_type", procedure_type),
            (
                "laterality",
                None if laterality is Laterality.UNKNOWN else laterality,
            ),
        )
        if value is None
    )
    if missing:
        return None, (
            issue("incomplete_procedure_identity", "procedure evidence cannot establish its governed identity", source=source, context={"missing_fields": missing, "columns": physical_columns(columns, missing)}),
        )
    assert patient_id is not None
    assert performed_date is not None
    assert procedure_type is not None
    identity = ProcedureIdentity(
        patient_id=patient_id,
        performed_date=performed_date,
        procedure_type=procedure_type,
        laterality=laterality,
    )
    issues: tuple[Issue, ...] = ()
    if date_unparsed:
        issues = (
            issue("value_parse", "A populated value could not be parsed and became unknown", source=source, subject=("procedure", identity), context={"grain": "procedure", "identity": identity, "field": "performed_date", "value": raw_date}),
        )
    return Procedure(identity=identity, sources=[] if source is None else [source]), issues


def normalize_pathology(
    row: Mapping[str, Any],
    columns: Mapping[str, Optional[str]],
    source: Optional[SourceRef] = None,
) -> tuple[dict[str, Any], tuple[PathologyObservation, ...]]:
    """Normalize reported pathology fields and ordered descriptor slots.

    Parameters
    ----------
    row : mapping
        Source column names to raw values; not mutated.
    columns : mapping
        Semantic field names to physical columns; None bindings omit fields.
        Use the matching map from resolve_columns for EMBED defaults.
    source : SourceRef or None
        Physical diagnostic provenance, not clinical identity.

    Returns
    -------
    dict, tuple of PathologyObservation
        Supplied non-null Pathology fields (``diagnosis``, ``result_category``,
        ``malignant``, ``severity``, ``raw_severity``,
        ``report_documented_date``, ``biopsy_location``), and descriptor slots 1-10 in slot order
        with duplicates kept. A severity outside the 0-5 scale is kept only as
        ``raw_severity``. ``report_documented_date`` is ISO ``YYYY-MM-DD``
        text, or absent when the source text is outside the clinical date
        grammar. No clinical event identity is inferred.
    """

    observations = tuple(
        PathologyObservation(
            descriptor=descriptor,
            source_slot=column,
            source_ordinal=index,
            source=source,
        )
        for index in range(1, 11)
        if (column := columns.get(f"descriptor_{index}")) is not None
        if (descriptor := PATHOLOGY_DESCRIPTOR.decode(source_code(cell(row, column)))) is not None
    )
    raw_severity = cell(row, columns.get("severity"))
    values = {
        "diagnosis": text(cell(row, columns.get("diagnosis"))),
        "result_category": text(cell(row, columns.get("result_category"))),
        "malignant": _optional_bool(cell(row, columns.get("malignant"))),
        "severity": _severity(raw_severity),
        "raw_severity": raw_severity,
        # The reported day as ISO text (S3-014). Unreadable text is None here;
        # the loader reports it with value_parse and the raw text stays in
        # source_values.
        "report_documented_date": _iso_day(cell(row, columns.get("report_documented_date"))),
        # MagView loc: breast-location codes, comma-separated (S4-009).
        "biopsy_location": BREAST_LOCATION.decode(source_code(cell(row, columns.get("biopsy_location")))),
    }
    return {name: value for name, value in values.items() if value is not None}, observations


def _severity(raw: Any) -> Optional[PathologySeverity]:
    """Return the governed severity for a whole-number code 0-5, else None."""

    if raw is None or isinstance(raw, bool):
        return None
    try:
        numeric = float(raw)
    except (TypeError, ValueError):
        return None
    if not numeric.is_integer() or int(numeric) not in PathologySeverity._value2member_map_:
        return None
    return PathologySeverity(int(numeric))


def _optional_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    text = "" if value is None else str(value).strip().upper()
    if text in {"Y", "YES", "TRUE", "1", "MALIGNANT"}:
        return True
    if text in {"N", "NO", "FALSE", "0", "BENIGN"}:
        return False
    return None


def _iso_day(value: Any) -> Optional[str]:
    day = parse_clinical_day(value)
    return None if day is None else day.isoformat()


def canonical_procedure_date(value: Any) -> tuple[Optional[str], bool]:
    """Return a procedure date as identity text and whether it failed to parse.

    A date in the clinical grammar (ISO, ``YYYYMMDD``, ``MM/DD/YYYY``, or a typed
    date or timestamp) becomes its reported day in ISO ``YYYY-MM-DD``, so every
    input form of one date gives one procedure identity. Text outside the
    grammar keeps its stripped form, as before, and is flagged as unparsed.
    Missing values give ``(None, False)``.
    """

    day = parse_clinical_day(value)
    if day is not None:
        return day.isoformat(), False
    raw = text(value)
    return raw, raw is not None


__all__ = ["canonical_procedure_date", "normalize_pathology", "normalize_procedure", "physical_columns"]
