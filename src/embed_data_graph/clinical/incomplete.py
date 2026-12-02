"""Source records retained without inventing clinical identities.

UnkeyedFinding, InvalidAccessionRecord, UnkeyedRegistryEntry and
UnresolvedClinicalRecord keep EMBED rows whose identity is incomplete or
invalid. They are values owned by an exam or patient, never graph entities.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Dict, Mapping, Optional, Tuple

from embed_data_graph.clinical.interpretations import ImagingInterpretation
from embed_data_graph.clinical.pathology import PathologyObservation, PathologySeverity, RegistryFacts
from embed_data_graph.core.codes import Code
from embed_data_graph.core.entity import plain_value
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.source import SourceRef, optional_source


@dataclass
class UnkeyedFinding:
    """An assessment row on a known exam without a finding number.

    Attributes
    ----------
    accession_number : str
        Known parent exam; no finding identity is invented.
    interpretation : ImagingInterpretation or None
        Assessment and recommendation as reported.
    descriptors : dict
        Semantic descriptor names to codes; owned copy supplied by the loader.
        The tabular ``unresolved`` view projects them as the same typed
        descriptor columns as ``findings``.
    source : SourceRef or None
        Optional physical evidence, never clinical identity.
    laterality : Laterality
        Always UNKNOWN: a missing number cannot establish a side-level finding.
    reported_laterality : Laterality, optional
        Side reported by this row, independent of finding identity. Default
        UNKNOWN for direct construction. The EMBED loader reads a supplied
        null side as BILATERAL, just as for keyed findings; absent/unbound
        columns and unrecognized codes stay UNKNOWN.
        This source fact may be used for side-level assessment review.
    finding_number : None
        Explicitly missing.
    reason : str
        Machine-readable issue code. Records are snapshot values, not entities;
        repeated identical rows remain separate. Refresh replaces the addressed
        exam/table snapshot; merge appends every incoming row with a diagnostic
        because no clinical identity can deduplicate repeated loads.
    """

    accession_number: str
    interpretation: Optional[ImagingInterpretation] = None
    descriptors: Dict[str, Any] = field(default_factory=dict)
    source: Optional[SourceRef] = None
    reported_laterality: Laterality = Laterality.UNKNOWN
    laterality: Laterality = field(default=Laterality.UNKNOWN, init=False)
    finding_number: None = field(default=None, init=False)
    reason: str = field(default="missing_finding_identity", init=False)

    def __post_init__(self) -> None:
        self.reported_laterality = Laterality.coerce(self.reported_laterality)


@dataclass
class InvalidAccessionRecord:
    """A row whose accession is configured as invalid, retained under its patient.

    Attributes
    ----------
    patient_id : str or None
        Reported patient; None records remain graph-level unresolved records.
    accession_number : str
        Invalid source value, never registered as an exam key.
    table : str
        Input table name.
    values : dict
        Mapped semantic values, keyed as ``grain.field`` for wide MagView rows.
        Includes explicit nulls; no physical column names or consumer metadata.
    source : SourceRef or None
        Physical evidence only.
    reason : str
        ``invalid_accession``. These are snapshot records, without semantic IDs;
        refresh replaces each addressed patient/table snapshot. Merge appends
        every incoming row and emits a diagnostic; repeated loads retain repeats.
        Reported procedure/pathology facts are also retained as typed
        UnresolvedClinicalRecord values in the patient and graph views; the
        raw wrapper and typed facts represent the same source evidence.
    """

    patient_id: Optional[str]
    accession_number: str
    table: str
    values: Dict[str, Any]
    source: Optional[SourceRef] = None
    reason: str = field(default="invalid_accession", init=False)


@dataclass
class UnkeyedRegistryEntry(RegistryFacts):
    """A patient's cancer-registry record that has no tumor record ID.

    Registry rows without a tumor record ID are real registry records, but no
    exam can be assigned to them and no key identifies them across loads. Their
    group ID, if any, stays in ``payload["registry_id"]``. The
    owning ``Patient`` stores them as a snapshot in
    ``Patient.unkeyed_registry_entries``; they are values, not graph entities,
    and are never inferred to be the same record as a keyed entry.

    Parameters
    ----------
    payload : mapping, optional
        Explicitly mapped registry fields (including ``registry_id``),
        copied into a dict. Default empty.
    source : SourceRef or None, optional
        Row the record was read from. Default None.

    Examples
    --------
    >>> entry = UnkeyedRegistryEntry({"diagnosis_date": "2020-03-01"})
    >>> entry.to_dict()
    {'payload': {'diagnosis_date': '2020-03-01'}, 'source': None}
    """

    payload: Dict[str, Any] = field(default_factory=dict)
    """Explicitly mapped registry fields."""
    source: Optional[SourceRef] = None
    """Row the record was read from."""

    def __post_init__(self) -> None:
        if self.payload is not None and not isinstance(self.payload, Mapping):
            raise TypeError("payload must be a mapping")
        self.payload = dict(self.payload or {})
        self.source = optional_source(self.source)

    def to_dict(self) -> Dict[str, Any]:
        """Return the record as JSON-compatible values."""

        return {"payload": plain_value(self.payload), "source": plain_value(self.source)}


@dataclass
class UnresolvedClinicalRecord:
    """A procedure or pathology row whose clinical identity could not be resolved.

    A procedure needs its patient, date, type and a known side to be a
    ``Procedure``; pathology needs a record ID or such a procedure. Rows that
    lack them are kept as these records so the patient can still reach their
    results. Missing parts stay missing: an absent procedure side is UNKNOWN
    and is never filled in from a finding's side. Invalid-accession rows also
    use these records (reason ``"invalid_accession"``), even when procedure
    identity fields are complete; their reported accession is retained but
    never creates an exam or clinical entity.

    Parameters
    ----------
    kind : {"procedure", "pathology"}
        Which grain the row could not resolve.
    reason : str
        Issue code explaining why, such as ``"incomplete_procedure_identity"``
        or ``"invalid_accession"``.
    patient_id : str or None, optional
        Patient named by the row. Default None.
    laterality : Laterality, optional
        Procedure side as reported; default UNKNOWN when missing.
    performed_date : str or None, optional
        Reported procedure date. Default None.
    procedure_type : Code or None, optional
        Reported procedure type. Default None.
    severity : PathologySeverity or None, optional
        Pathology severity group for pathology rows. Default None.
    raw_severity : Any, optional
        Severity as supplied, including out-of-scale codes. Default None.
        Projected as the ``unresolved`` table's ``raw_severity`` column.
    report_documented_date : str or None, optional
        Provisional pathology report date. Default None.
    descriptors : tuple of PathologyObservation, optional
        Pathology descriptor slots in slot order. Default empty.
    payload : mapping, optional
        The source row as supplied, copied into a dict. Default empty.

    accession_number, finding_number : str or None, optional
        Identifiers reported by the source row, independent of its resolved
        attachment. Default None; no missing identifier is inferred.

    Notes
    -----
    A missing severity is not a benign result. These records are not graph
    entities and have no identity across loads; each load replaces the records
    of the attachments it addresses.
    """

    kind: str
    """``"procedure"`` or ``"pathology"``."""
    reason: str
    """Issue code explaining why the identity is unresolved."""
    patient_id: Optional[str] = None
    """Patient named by the row."""
    laterality: Laterality = Laterality.UNKNOWN
    """Procedure side as reported; UNKNOWN when missing."""
    performed_date: Optional[str] = None
    """Reported procedure date."""
    procedure_type: Optional[Code] = None
    """Reported procedure type."""
    severity: Optional[PathologySeverity] = None
    """Pathology severity group; None is not a benign result."""
    raw_severity: Any = None
    """Severity as supplied."""
    report_documented_date: Optional[str] = None
    """Provisional pathology report date."""
    descriptors: Tuple[PathologyObservation, ...] = ()
    """Pathology descriptor slots in slot order."""
    payload: Dict[str, Any] = field(default_factory=dict)
    """The source row as supplied."""

    accession_number: Optional[str] = None
    """Exam accession reported by the row, or None."""
    finding_number: Optional[str] = None
    """Finding number reported by the row, or None."""

    def __post_init__(self) -> None:
        if self.kind not in {"procedure", "pathology"}:
            raise ValueError("kind must be 'procedure' or 'pathology'")
        self.reason = _required_text(self.reason, "reason")
        self.laterality = Laterality.coerce(self.laterality)
        self.procedure_type = Code.coerce(self.procedure_type)
        self.descriptors = tuple(self.descriptors)
        self.payload = dict(self.payload or {})

    def to_dict(self) -> Dict[str, Any]:
        """Return the record as JSON-compatible values."""

        return {item.name: plain_value(getattr(self, item.name)) for item in fields(self)}


def _required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()
