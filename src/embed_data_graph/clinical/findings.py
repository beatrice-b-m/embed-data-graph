"""Imaging findings and their record types.

Anatomy normalization warnings are load issues (``unknown_location_code`` and
the other MagView location codes), with the finding as their subject; the raw
codes stay in ``source_location_codes``/``source_depth_codes`` and
``source_values``.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Tuple, Union

from embed_data_graph.clinical.interpretations import ImagingInterpretation
from embed_data_graph.core.anatomy import AnatomicalPosition
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.identity import Space, SpaceIds
from embed_data_graph.core.entity import MutableEntity, Reference
from embed_data_graph.core.graph import _ensure_graph
from embed_data_graph.core.source import SourceRef, optional_source

if TYPE_CHECKING:
    from embed_data_graph.clinical.exams import Exam
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.clinical.pathology import Pathology, PathologySeverity
    from embed_data_graph.clinical.procedures import Procedure


class FindingRecordType(str, Enum):
    """Explicit semantic kind of a finding record.

    Members
    -------
    FINDING='finding',
    SYNTHETIC_CONTRALATERAL_NEGATIVE='synthetic_contralateral_negative'.
    """

    FINDING = "finding"
    SYNTHETIC_CONTRALATERAL_NEGATIVE = "synthetic_contralateral_negative"


class Finding(MutableEntity):
    """A radiologist-recorded imaging finding, keyed by accession and finding number.

    Parameters
    ----------
    accession_number : str
        Accession of the exam the finding belongs to; part of the key.
    finding_number : str
        Finding number within the accession, stored as text; part of the key.
        Side-split EMBED findings use opaque disambiguated numbers here.
        EMBED uses ``-9`` for a synthetic contralateral negative finding.
    laterality : Laterality or str
        Required, keyword-only: breast side, coerced from ``Laterality`` or its
        text. An attribute, not part of the key. Every parameter after the key
        is keyword-only, so the side and the number cannot be swapped.
    finding_type : str or None, optional
        Reported finding category. Default None.
    interpretation : ImagingInterpretation or None, optional
        Assessment and recommendation. Default None.
    anatomical_position : AnatomicalPosition or None, optional
        Reported anatomy, independent of image coordinates. Default None.
    source_location_codes, source_depth_codes, source_distance_codes : mapping, optional
        Raw source anatomy codes, copied into dicts.
    descriptors : mapping, optional
        Reported descriptors, copied into a dict. No diagnosis is inferred.
    metadata : mapping, optional
        Consumer metadata, copied into a dict.
    record_type : FindingRecordType, optional
        FINDING or SYNTHETIC_CONTRALATERAL_NEGATIVE. Default FINDING.
    source : SourceRef or None, optional
        Row the finding was read from. Anything else raises TypeError.
    source_finding_number : str or None, optional
        Original EMBED number when the loader disambiguates a repeated number
        by side; otherwise None. Not part of the key. Default None. Split
        ``finding_number`` values are opaque identifiers; use this field to
        recover the source number. Included in serialization and graph copies.

    Notes
    -----
    ``procedures`` and ``pathology`` are resolved by the graph from the keys
    those entities store; a finding without a graph has none.
    """

    kind = "finding"
    __key_fields__ = ("accession_number", "finding_number")
    _references = (Reference("accession_number", "exam"),)

    def _primary_ids(self, space: Space) -> SpaceIds:
        return SpaceIds(space, accession=self.accession_number)

    def _inherited_ids(self) -> Mapping[Space, SpaceIds]:
        exam = self.exam
        if exam is None:
            return {}
        return {space: SpaceIds(space, accession=ids.accession) for space, ids in exam._space_ids.items()}

    accession_number: str
    """Exam accession; part of the key."""
    finding_number: str
    """Finding number within the accession; part of the key."""
    source_finding_number: Optional[str]
    """Original source number for side-split findings, otherwise None."""
    laterality: Laterality
    """Breast side; an attribute, not part of the key."""
    finding_type: Optional[str]
    """Reported finding category."""
    interpretation: Optional[ImagingInterpretation]
    """Assessment and recommendation."""
    anatomical_position: Optional[AnatomicalPosition]
    """Reported anatomy, independent of image coordinates."""
    source_location_codes: Dict[str, Any]
    """Raw source location codes."""
    source_depth_codes: Dict[str, Any]
    """Raw source depth codes."""
    source_distance_codes: Dict[str, Any]
    """Raw source distance codes, including exceptional negative values."""
    descriptors: Dict[str, Any]
    """Reported descriptors."""
    metadata: Dict[str, Any]
    """Consumer metadata."""
    record_type: FindingRecordType
    """FINDING or SYNTHETIC_CONTRALATERAL_NEGATIVE."""
    source: Optional[SourceRef]
    """Row the finding was read from."""

    def __init__(
        self,
        accession_number: str,
        finding_number: str,
        *,
        laterality: Union[Laterality, str],
        finding_type: Optional[str] = None,
        interpretation: Optional[ImagingInterpretation] = None,
        anatomical_position: Optional[AnatomicalPosition] = None,
        source_location_codes: Optional[Mapping[str, Any]] = None,
        source_depth_codes: Optional[Mapping[str, Any]] = None,
        source_distance_codes: Optional[Mapping[str, Any]] = None,
        descriptors: Optional[Mapping[str, Any]] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        record_type: FindingRecordType = FindingRecordType.FINDING,
        source: Optional[SourceRef] = None,
        source_finding_number: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.accession_number = accession_number
        self.finding_number = finding_number
        self.source_finding_number = source_finding_number
        self.laterality = Laterality.coerce(laterality)
        self.finding_type = finding_type
        self.interpretation = interpretation
        self.anatomical_position = anatomical_position
        self.source_location_codes = dict(source_location_codes or {})
        self.source_depth_codes = dict(source_depth_codes or {})
        self.source_distance_codes = dict(source_distance_codes or {})
        self.descriptors = dict(descriptors or {})
        self.metadata = dict(metadata or {})
        self.record_type = record_type
        self.source = source

    def _coerce(self, name: str, value: Any) -> Any:
        if name == "accession_number":
            return _required_text(value, "accession_number")
        if name == "source_finding_number":
            return None if value is None else _identifier_text(value, name)
        if name == "finding_number":
            return _identifier_text(value, "finding_number")
        if name == "laterality":
            return Laterality.coerce(value)
        if name == "record_type":
            return FindingRecordType(value)
        if name == "source":
            return optional_source(value)
        if name in {"source_location_codes", "source_depth_codes", "source_distance_codes", "descriptors", "metadata"}:
            return dict(value or {})
        if name == "interpretation" and value is not None and not isinstance(value, ImagingInterpretation):
            raise TypeError("interpretation must be an ImagingInterpretation or None")
        return value

    @property
    def identity(self) -> Tuple[str, str]:
        """Return ``(accession_number, finding_number)``."""

        return self.accession_number, self.finding_number

    def _children(self, kind: str) -> Tuple[Any, ...]:
        graph = self.graph
        return graph.children(self, kind) if graph is not None else ()

    @property
    def exam(self) -> Optional["Exam"]:
        """The exam with this accession if registered, else None."""

        graph = self.graph
        return graph.exam(self.accession_number) if graph is not None else None

    @property
    def patient(self) -> Optional["Patient"]:
        """The patient owning this finding's exam if both are registered, else None."""

        exam = self.exam
        return exam.patient if exam is not None else None

    @property
    def procedures(self) -> Tuple["Procedure", ...]:
        """Procedures attached to this finding."""

        return self._children("procedure")

    @property
    def pathology(self) -> Tuple["Pathology", ...]:
        """Pathology attached to this finding or to any of its procedures, once each.

        A finding linked to several procedures (a biopsy, then a resection)
        sees each procedure's result; a procedure linked to several findings
        gives each of them the same result, since MagView reports pathology
        per procedure. Direct attachments come first, then procedures in
        order. An empty tuple means no pathology is attached, not a negative
        result.
        """

        via_procedures = (item for procedure in self.procedures for item in procedure.pathology)
        found: List["Pathology"] = []
        for item in (*self._children("pathology"), *via_procedures):
            if all(item is not existing for existing in found):
                found.append(item)
        return tuple(found)

    @property
    def most_severe_pathology_severity(self) -> Optional["PathologySeverity"]:
        """The most severe ``severity`` among ``pathology``: the lowest group.

        MagView's ``path_severity`` summarizes one procedure. A finding linked
        to several procedures (a biopsy, then a resection) can carry several,
        and this is the usual per-finding summary of them. ``PathologySeverity``
        is an inverse scale, so the most severe is the minimum. Bundles
        without a severity (none attached, or rows in conflict) are skipped.

        Returns
        -------
        PathologySeverity or None
            None when no linked bundle has a severity. That means no result is
            known, never a benign or negative one.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L", "bside": "L",
        ...        "type": "B", "procdate_anon": "2020-01-02", "path_severity": 4}
        >>> graph = load_embed(magview=[row, {**row, "type": "E", "procdate_anon": "2020-02-01",
        ...                                    "path_severity": 0}]).graph
        >>> graph.finding("A", "1").most_severe_pathology_severity
        <PathologySeverity.INVASIVE_BREAST_CANCER: 0>
        """

        found = [item.severity for item in self.pathology if item.severity is not None]
        return min(found) if found else None

    def add_procedure(self, procedure: "Procedure") -> "Procedure":
        """Attach a procedure to this finding and return it."""

        return _ensure_graph(self).attach(self, procedure)

    def add_pathology(self, pathology: "Pathology") -> "Pathology":
        """Attach a pathology bundle directly to this finding and return it."""

        return _ensure_graph(self).attach(self, pathology)

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "accession_number": self.accession_number,
            "finding_number": self.finding_number,
            "source_finding_number": self.source_finding_number,
            "laterality": self.laterality,
            "finding_type": self.finding_type,
            "record_type": self.record_type,
            "interpretation": self.interpretation,
            "anatomical_position": self.anatomical_position,
            "source_location_codes": self.source_location_codes,
            "source_depth_codes": self.source_depth_codes,
            "source_distance_codes": self.source_distance_codes,
            "descriptors": self.descriptors,
            "metadata": self.metadata,
            "source": self.source,
        }


def _required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _identifier_text(value: Any, name: str) -> str:
    if value is None:
        raise ValueError(f"{name} must be populated")
    normalized = str(value).strip()
    if not normalized:
        raise ValueError(f"{name} must be populated")
    return normalized
