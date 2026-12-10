"""Every issue code ``load_embed`` can emit, with its fixed severity.

``ISSUE_SEVERITY`` is the registry: one entry per code. Severities mean:

ERROR
    A row, or a fact on it, could not be represented as the source states it;
    something is kept aside (an unresolved record, an unlinked row) or lost.
WARNING
    The row loaded, but a value became unknown or was read with a caveat.
INFO
    Expected handling worth counting, such as sentinel accessions.

The adapter builds issues only through ``issue``, whose ``code`` parameter is
typed with ``IssueCode``, so a type checker rejects an unregistered code; a
test checks that ``IssueCode`` and the registry list the same codes and that
every code literal in the adapter is registered.

Examples
--------
>>> ISSUE_SEVERITY["conflicting_value"]
<IssueSeverity.WARNING: 'warning'>
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Hashable, Literal, Mapping, Optional, Tuple, cast, get_args

from embed_data_graph.core.source import Issue, IssueSeverity, SourceRef

__all__ = ["ISSUE_SEVERITY", "IssueCode", "issue"]

IssueCode = Literal[
    # rows and tables
    "unsupported_table", "row_not_mapping", "invalid_dataframe_records", "invalid_dataframe_index",
    "missing_source_key", "source_key_callback_failed", "unusable_source_key", "duplicate_source_key",
    "rows_outside_graph", "invalid_accession", "invalid_accession_context", "repeated_header_rows", "default_level_columns",
    # identity
    "missing_patient_identity", "missing_exam_identity", "missing_finding_identity",
    "missing_body_measurement_identity", "missing_medication_history_identity",
    "missing_reported_procedure_history_identity", "missing_cancer_history_identity",
    "duplicate_finding_number", "unexpected_finding_number", "unkeyed_merge_requires_identity",
    "exam_patient_conflict", "series_patient_conflict",
    "incomplete_procedure_identity", "incomplete_pathology_identity",
    "unknown_procedure_laterality", "possible_duplicate_procedure",
    "ambiguous_finding_reference", "incomplete_registry_identity", "incomplete_registry_assignment",
    "unkeyed_registry_entries", "registry_merge_requires_record_id", "ambiguous_registry_identity",
    "incomplete_medication_history_identity", "incomplete_procedure_history_identity",
    "history_merge_requires_record_id",
    # identity spaces
    "undetermined_table_version", "table_version_mismatch", "ambiguous_phi_pair", "missing_primary_identity",
    # values
    "value_parse", "conflicting_value", "conflicting_history_field",
    "conflicting_body_measurement",
    "history_known_on_unresolved",
    "unknown_medication_history_category", "unknown_procedure_history_category",
    "unknown_medication_history_code", "unknown_procedure_history_code",
    "unknown_procedure_history_result", "unknown_cancer_history_subject",
    "exceptional_finding_distance", "unknown_frame_count",
    # MagView location normalization
    "unsupported_laterality", "unknown_location_code", "unknown_depth_code", "conflicting_depth_code",
    "conflicting_clock_code", "conflicting_clock_quadrant", "conflicting_location_category",
    "conflicting_ml", "conflicting_si", "conflicting_depth",
    # images and ROIs
    "image_registration_failed",
    "conflicting_image_identity", "ambiguous_image_locator", "missing_image_identity_columns",
    "incomplete_image_identity", "image_identity_upgraded",
    "invalid_roi_collection", "conflicting_roi_collections", "unresolved_roi_identity", "roi_image_collision",
]
"""Literal type of every registered code."""

_E, _W, _I = IssueSeverity.ERROR, IssueSeverity.WARNING, IssueSeverity.INFO

ISSUE_SEVERITY: Mapping[str, IssueSeverity] = MappingProxyType({
    "unsupported_table": _E, "row_not_mapping": _E, "invalid_dataframe_records": _E, "invalid_dataframe_index": _E,
    "missing_source_key": _W, "source_key_callback_failed": _W, "unusable_source_key": _W, "duplicate_source_key": _W,
    "rows_outside_graph": _I, "invalid_accession": _E, "invalid_accession_context": _I,
    "repeated_header_rows": _I,
    "default_level_columns": _I,
    "missing_patient_identity": _E, "missing_exam_identity": _E, "missing_finding_identity": _E,
    "missing_body_measurement_identity": _E, "missing_medication_history_identity": _E,
    "missing_reported_procedure_history_identity": _E, "missing_cancer_history_identity": _E,
    "duplicate_finding_number": _E, "unexpected_finding_number": _W, "unkeyed_merge_requires_identity": _E,
    "exam_patient_conflict": _E, "series_patient_conflict": _E,
    "incomplete_procedure_identity": _E, "incomplete_pathology_identity": _E,
    "unknown_procedure_laterality": _I, "possible_duplicate_procedure": _W,
    "ambiguous_finding_reference": _E, "incomplete_registry_identity": _E, "incomplete_registry_assignment": _E,
    "unkeyed_registry_entries": _I, "registry_merge_requires_record_id": _W,
    "ambiguous_registry_identity": _W,
    "incomplete_medication_history_identity": _E, "incomplete_procedure_history_identity": _E,
    "history_merge_requires_record_id": _E,
    "undetermined_table_version": _W, "table_version_mismatch": _W, "ambiguous_phi_pair": _W,
    "missing_primary_identity": _E,
    "value_parse": _W, "conflicting_value": _W, "conflicting_history_field": _E,
    "conflicting_body_measurement": _W,
    "history_known_on_unresolved": _W,
    "unknown_medication_history_category": _W, "unknown_procedure_history_category": _W,
    "unknown_medication_history_code": _W, "unknown_procedure_history_code": _W,
    "unknown_procedure_history_result": _W, "unknown_cancer_history_subject": _W,
    "exceptional_finding_distance": _W, "unknown_frame_count": _I,
    "unsupported_laterality": _W, "unknown_location_code": _W, "unknown_depth_code": _W, "conflicting_depth_code": _W,
    "conflicting_clock_code": _W, "conflicting_clock_quadrant": _W, "conflicting_location_category": _W,
    "conflicting_ml": _W, "conflicting_si": _W, "conflicting_depth": _W,
    "image_registration_failed": _E,
    "conflicting_image_identity": _W, "ambiguous_image_locator": _W, "missing_image_identity_columns": _W,
    "incomplete_image_identity": _W, "image_identity_upgraded": _I,
    "invalid_roi_collection": _E, "conflicting_roi_collections": _E,
    "unresolved_roi_identity": _E, "roi_image_collision": _E,
})
"""Read-only map from every issue code ``load_embed`` emits to its severity."""

assert set(ISSUE_SEVERITY) == set(get_args(IssueCode))


def registered(code: str) -> IssueCode:
    """Return ``code`` as an ``IssueCode`` after checking it is registered.

    For codes that travel through another value first, such as a MagView
    normalization warning or a table-shape error.

    Raises
    ------
    KeyError
        ``code`` is not in the registry: a library bug, caught by the tests.
    """

    if code not in ISSUE_SEVERITY:
        raise KeyError(f"unregistered issue code {code!r}")
    return cast(IssueCode, code)


def issue(
    code: IssueCode,
    message: str,
    *,
    subject: Optional[Tuple[str, Hashable]] = None,
    source: Optional[SourceRef] = None,
    context: Optional[Mapping[str, Any]] = None,
) -> Issue:
    """Build a load issue with the registered severity and an explicit subject.

    Parameters
    ----------
    code : IssueCode
        Registered code; its severity comes from ``ISSUE_SEVERITY``.
    message : str
        Human-readable explanation; not a stable interface.
    subject : (kind, key), optional
        The entity the issue is about: an entity kind (``"exam"``) and its key.
        None when the issue concerns a table or a row with no identity.
    source, context : optional
        The physical row and structured detail, as on ``Issue``.
    """

    return Issue(code, message, ISSUE_SEVERITY[code], source, dict(context or {}), subject=subject)
