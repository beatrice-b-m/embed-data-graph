"""Mutable pathology bundles and cancer-registry entries."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Any, Dict, Hashable, Iterable, Mapping, Optional, Set, Tuple, Union

from embed_data_graph.core.codes import Code
from embed_data_graph.core.dates import parse_clinical_day
from embed_data_graph.core.identity import Space, SpaceIds
from embed_data_graph.core.parsers import source_code
from embed_data_graph.core.entity import MutableEntity, Reference
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.source import SourceRef, optional_source

if TYPE_CHECKING:
    from embed_data_graph.clinical.exams import Exam
    from embed_data_graph.clinical.findings import Finding
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity




class PathologySeverity(IntEnum):
    """EMBED ``path_severity`` groups; lower values are more severe.

    The scale is inverse: 0 is the most severe group. Never select the numeric
    maximum as the most severe result. Code 5 is non-breast cancer, which is
    not benign or cancer-free (older public documentation used 5 for normal
    tissue). Code 6 is invalid and has no member; it is kept only as
    ``raw_severity`` and flagged by ``validate``. A missing severity means no
    pathology is attached, not a benign or negative result.

    Members
    -------
    INVASIVE_BREAST_CANCER=0, IN_SITU_BREAST_CANCER=1, HIGH_RISK_LESION=2,
    BORDERLINE_LESION=3, BENIGN=4, NON_BREAST_CANCER=5.
    """

    INVASIVE_BREAST_CANCER = 0
    IN_SITU_BREAST_CANCER = 1
    HIGH_RISK_LESION = 2
    BORDERLINE_LESION = 3
    BENIGN = 4
    NON_BREAST_CANCER = 5


@dataclass(frozen=True)
class PathologyObservation:
    """One pathology descriptor code reported in a numbered source slot.

    Slot position and repeated values are kept as reported; neither implies
    weight or chronology.

    Attributes
    ----------
    descriptor : Code
        Reported descriptor code with its meaning. Text is accepted as a code
        without meaning.
    source_slot : str
        Non-empty source slot name, such as ``"path1"``.
    source_ordinal : int
        One-based slot number.
    source : SourceRef or None, optional
        Row the descriptor was read from. Default None.
    """

    descriptor: Code
    """Reported descriptor code and its meaning."""
    source_slot: str
    """Source slot name, such as ``path1``."""
    source_ordinal: int
    """One-based slot number."""
    source: Optional[SourceRef] = None
    """Row the descriptor was read from."""

    def __post_init__(self) -> None:
        descriptor = Code.coerce(self.descriptor)
        if descriptor is None:
            raise ValueError("descriptor must be a non-empty code")
        object.__setattr__(self, "descriptor", descriptor)
        object.__setattr__(self, "source_slot", _required_text(self.source_slot, "source_slot"))
        if (
            isinstance(self.source_ordinal, bool)
            or not isinstance(self.source_ordinal, int)
            or self.source_ordinal < 1
        ):
            raise ValueError("source_ordinal must be a positive integer")
        object.__setattr__(self, "source", optional_source(self.source))

    @property
    def identity(self) -> Tuple[str, int]:
        """Return ``(source_slot, source_ordinal)``."""

        return self.source_slot, self.source_ordinal


class Pathology(MutableEntity):
    """A pathology bundle: reported diagnosis fields and descriptor slots.

    MagView pathology is one result per procedure and finding, keyed
    ``("procedure", ProcedureIdentity, (accession, finding_number))`` with the
    finding number as reported; a row that names no finding is keyed by the
    procedure alone, ``("procedure", ProcedureIdentity)``. An explicitly keyed
    record is keyed ``(patient_id, record_id)``. The identity is never derived
    from a row position, report date or diagnosis text.

    Parameters
    ----------
    identity : hashable or None, optional
        Explicit key. When None, ``patient_id`` and ``record_id`` must both be
        supplied and form ``(patient_id, record_id)``.
    diagnosis, result_category : str or None, optional
        Reported diagnosis text and result category. No diagnosis is inferred.
        EMBED has no such columns, so ``load_embed`` leaves them None unless a
        custom binding names one, for example ``columns={"pathology":
        {"diagnosis": "my_column"}}``. Use ``severity`` and ``descriptors``
        for EMBED pathology.
    malignant : bool or None, optional
        Reported malignancy flag; None means unknown, not False. Populated only
        by a custom binding, like ``diagnosis``.
    severity : PathologySeverity or None, optional
        EMBED severity group (inverse scale). None means no severity attached.
    raw_severity : Any, optional
        Severity as supplied, kept even when invalid (such as code 6).
    report_documented_date : str or None, optional
        Provisional pathology report date; never a diagnosis or event date.
        The loader stores the reported day as ISO ``YYYY-MM-DD`` text, or the
        stripped text when it is outside the clinical date grammar.
    descriptors : iterable of PathologyObservation, optional
        Descriptor slots in source order, duplicates kept.
    biopsy_location : Code or None, optional
        Reported biopsy location, MagView ``loc``: clock hours and location
        letters from the breast-location list, comma-separated and unordered,
        so a list keeps its ``tokens`` and any unlisted ones in ``unknown``.
        Not an image coordinate; the side is the procedure's laterality.
        None means not recorded. Keyword-only. Default: None.
    procedure_references, finding_references, exam_references : iterable, optional
        Keys of the procedures, findings ``(accession, finding_number)`` and
        exams (accessions) the bundle is attached to. Targets may be missing.
    source : SourceRef or None, optional
        Row the bundle was read from.
    metadata, payload : mapping, optional
        Consumer metadata and uninterpreted source payload, copied into dicts.
    patient_id, record_id : optional, keyword-only
        Explicit record key used when ``identity`` is None.

    Raises
    ------
    TypeError
        No usable identity, or the identity is unhashable.

    Notes
    -----
    ``patient_id``, ``procedure_identity`` and ``record_id`` are read-only
    views of the key. A procedure-keyed bundle (MagView pathology, one per
    procedure) sets ``procedure_identity``; a record-keyed one sets
    ``record_id``; any other explicit identity leaves them all None.

    Examples
    --------
    >>> bundle = Pathology(patient_id="P1", record_id="report1")
    >>> bundle.identity, bundle.patient_id, bundle.record_id, bundle.procedure_identity
    (('P1', 'report1'), 'P1', 'report1', None)
    """

    kind = "pathology"
    __key_fields__ = ("identity",)

    def _primary_ids(self, space: Space) -> SpaceIds:
        return SpaceIds(space, patient_id=self.patient_id)

    def _inherited_ids(self) -> Mapping[Space, SpaceIds]:
        patient = self.patient
        if patient is None:
            return {}
        return {space: SpaceIds(space, patient_id=ids.patient_id) for space, ids in patient._space_ids.items()}
    _references = (
        Reference("procedure_references", "procedure", many=True),
        Reference("finding_references", "finding", many=True),
        Reference("exam_references", "exam", many=True),
    )

    identity: Hashable
    """Key of the bundle."""
    diagnosis: Optional[str]
    """Reported diagnosis text; None means absent. No diagnosis is inferred.
    Populated only by a custom ``columns=`` binding; EMBED has no such column."""
    result_category: Optional[str]
    """Reported result category. Populated only by a custom ``columns=`` binding."""
    malignant: Optional[bool]
    """Reported malignancy flag; None means unknown, not False. Populated only by
    a custom ``columns=`` binding."""
    severity: Optional[PathologySeverity]
    """EMBED severity group; None means no severity attached, not negative."""
    raw_severity: Any
    """Severity as supplied, kept even when invalid."""
    report_documented_date: Optional[str]
    """Provisional report date; never a diagnosis or event date."""
    descriptors: Tuple[PathologyObservation, ...]
    """Descriptor slots in source order."""
    biopsy_location: Optional[Code]
    """Reported biopsy location (MagView ``loc``) as breast-location codes; None
    means not recorded."""
    procedure_references: Set[Hashable]
    """Keys of procedures the bundle is attached to."""
    finding_references: Set[Tuple[str, str]]
    """Keys of findings the bundle is attached to."""
    exam_references: Set[str]
    """Accessions of exams the bundle is attached to."""

    def __init__(
        self,
        identity: Optional[Hashable] = None,
        diagnosis: Optional[str] = None,
        result_category: Optional[str] = None,
        malignant: Optional[bool] = None,
        severity: Optional[PathologySeverity] = None,
        raw_severity: Any = None,
        report_documented_date: Optional[str] = None,
        descriptors: Iterable[PathologyObservation] = (),
        procedure_references: Optional[Iterable[Hashable]] = None,
        finding_references: Optional[Iterable[Tuple[str, str]]] = None,
        exam_references: Optional[Iterable[str]] = None,
        source: Optional[SourceRef] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        payload: Optional[Mapping[str, Any]] = None,
        *,
        patient_id: Optional[str] = None,
        record_id: Optional[Hashable] = None,
        biopsy_location: Optional[Code] = None,
    ) -> None:
        super().__init__()
        if identity is None:
            if patient_id is None or record_id is None:
                raise TypeError("Pathology requires an identity or both patient_id and record_id")
            identity = (patient_id, record_id)
        self.identity = identity
        self.diagnosis = diagnosis
        self.result_category = result_category
        self.malignant = malignant
        self.severity = severity
        self.raw_severity = raw_severity
        self.report_documented_date = report_documented_date
        self.descriptors = tuple(descriptors)
        self.biopsy_location = biopsy_location
        self.procedure_references = set(procedure_references or ())
        self.finding_references = set(finding_references or ())
        self.exam_references = set(exam_references or ())
        self.source = source
        self.metadata = dict(metadata or {})
        self.payload = dict(payload or {})

    def _coerce(self, name: str, value: Any) -> Any:
        if name == "identity":
            try:
                hash(value)
            except TypeError as exc:
                raise TypeError("Pathology identity must be hashable") from exc
        elif name == "descriptors":
            return tuple(value or ())
        elif name == "biopsy_location":
            return Code.coerce(value)
        elif name == "procedure_references":
            return set(value or ())
        elif name == "finding_references":
            return {(str(accession), str(number)) for accession, number in value or ()}
        elif name == "exam_references":
            return {str(accession) for accession in value or ()}
        elif name == "source":
            return optional_source(value)
        elif name in {"metadata", "payload"}:
            return dict(value or {})
        return value

    def add_descriptor(self, descriptor: PathologyObservation) -> PathologyObservation:
        """Append a descriptor slot without deduplicating and return it."""

        self.descriptors = (*self.descriptors, descriptor)
        return descriptor

    @property
    def patient_id(self) -> Optional[str]:
        """Patient the bundle belongs to, decoded from its key.

        The procedure's patient for a procedure-keyed bundle, the explicit
        ``patient_id`` for a record-keyed one, else None. Read-only: change the
        key with ``graph.rekey``.
        """

        return self._scope_patient_id()

    @property
    def procedure_identity(self) -> Optional["ProcedureIdentity"]:
        """The procedure a ``("procedure", ProcedureIdentity, ...)`` key names, else None.

        Present for MagView pathology, which belongs to the procedure it was
        reported for. The procedure entity itself may be missing from the
        graph; resolve it with ``graph.procedure(bundle.procedure_identity)``.
        """

        identity = self.identity
        if isinstance(identity, tuple) and len(identity) == 2 and identity[0] == "procedure":
            return identity[1]
        return None

    @property
    def record_id(self) -> Optional[Hashable]:
        """The ``record_id`` of a ``(patient_id, record_id)`` key, else None."""

        identity = self.identity
        if (isinstance(identity, tuple) and len(identity) == 2 and identity[0] != "procedure"
                and isinstance(identity[0], str)):
            return identity[1]
        return None

    @property
    def procedures(self) -> Tuple["Procedure", ...]:
        """Registered procedures this bundle is attached to."""

        graph = self.graph
        return graph.parents(self, "procedure") if graph is not None else ()

    @property
    def findings(self) -> Tuple["Finding", ...]:
        """Registered findings this bundle is attached to directly."""

        graph = self.graph
        return graph.parents(self, "finding") if graph is not None else ()

    @property
    def exams(self) -> Tuple["Exam", ...]:
        """Registered exams this bundle is attached to directly.

        Exams reached through a procedure or finding are not included.
        """

        graph = self.graph
        return graph.parents(self, "exam") if graph is not None else ()

    @property
    def patient(self) -> Optional["Patient"]:
        """The patient ``patient_id`` names if registered, else None."""

        graph = self.graph
        patient_id = self.patient_id
        return graph.patient(patient_id) if graph is not None and patient_id else None

    def _scope_patient_id(self) -> Optional[str]:
        # Identity is (patient_id, record_id) or ("procedure", ProcedureIdentity).
        identity = self.identity
        if isinstance(identity, tuple) and len(identity) == 2 and identity[0] == "procedure":
            return getattr(identity[1], "patient_id", None)
        if isinstance(identity, tuple) and len(identity) == 2 and isinstance(identity[0], str):
            return identity[0]
        return None

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "identity": self.identity,
            "diagnosis": self.diagnosis,
            "result_category": self.result_category,
            "malignant": self.malignant,
            "severity": self.severity,
            "raw_severity": self.raw_severity,
            "report_documented_date": self.report_documented_date,
            "descriptors": self.descriptors,
            "biopsy_location": self.biopsy_location,
            "procedure_references": self.procedure_references,
            "finding_references": self.finding_references,
            "exam_references": self.exam_references,
            "source": self.source,
            "metadata": self.metadata,
            "payload": self.payload,
        }


_REGISTRY_SIDES = {1: Laterality.RIGHT, 2: Laterality.LEFT, 4: Laterality.BILATERAL}


class RegistryFacts:
    """Typed views of the registry fields an entry's ``payload`` holds.

    The properties read the mapped payload on each access, so they follow the
    loader's refresh, merge and conflict rules, and are None (or UNKNOWN) when
    a field is unbound, missing or conflicting. Codes are kept as reported;
    no severity, stage ordering or outcome is inferred.
    """

    payload: Dict[str, Any]

    @property
    def diagnosis_date(self) -> Optional[str]:
        """Registry diagnosis date as ISO ``YYYY-MM-DD`` text, or None.

        Read with the clinical date grammar, so ``20200102``, ``"2020-01-02
        00:00:00"`` and a datetime give one day; text outside the grammar is
        None here and stays in ``payload``.

        Day-precise but sometimes the cancer surgery date rather than an
        earlier positive biopsy, so it can fall after the first pathology
        evidence; keep its registry source with it.
        """

        day = parse_clinical_day(self.payload.get("diagnosis_date"))
        return None if day is None else day.isoformat()

    @property
    def laterality(self) -> Laterality:
        """Tumor side from the registry laterality code.

        The column holds NAACCR laterality codes, not side letters: 1, 2
        and 4 are right, left and bilateral. Every other code (0 not paired,
        3 one side unspecified, 5 midline, 9 unknown) and a missing value are
        UNKNOWN; the code itself is ``source_laterality``.
        """

        code = _whole(self.payload.get("laterality"))
        return _REGISTRY_SIDES.get(code, Laterality.UNKNOWN) if code is not None else Laterality.UNKNOWN

    @property
    def source_laterality(self) -> Optional[str]:
        """Registry NAACCR laterality code as reported; ``"1.0"`` reads as ``"1"``."""

        return _code_text(self.payload.get("laterality"))

    @property
    def histology(self) -> Optional[str]:
        """ICD-O-3 histology code, such as ``"8500"``."""

        return _code_text(self.payload.get("histology"))

    @property
    def behavior(self) -> Optional[str]:
        """ICD-O-3 behavior code, such as ``"3"``."""

        return _code_text(self.payload.get("behavior"))

    @property
    def icdo3(self) -> Optional[str]:
        """``histology/behavior`` when both are reported, such as ``"8500/3"``."""

        if self.histology is None or self.behavior is None:
            return None
        return f"{self.histology}/{self.behavior}"

    @property
    def primary_site(self) -> Optional[str]:
        """ICD-O-3 primary site code, such as ``"C504"``."""

        return _code_text(self.payload.get("primary_site"))

    @property
    def t_stage(self) -> Optional[str]:
        """Reported T stage as text."""

        return _code_text(self.payload.get("t_stage"))

    @property
    def n_stage(self) -> Optional[str]:
        """Reported N stage as text."""

        return _code_text(self.payload.get("n_stage"))

    @property
    def m_stage(self) -> Optional[str]:
        """Reported M stage as text."""

        return _code_text(self.payload.get("m_stage"))

    @property
    def stage_group(self) -> Optional[str]:
        """Reported stage group as text."""

        return _code_text(self.payload.get("stage_group"))

    @property
    def estrogen_receptor(self) -> Optional[Code]:
        """Registry ER code without a meaning.

        0 negative, 1 positive, 7 ordered, 9 unavailable. Code 30 also
        occurs: the collaborative-stage "030 borderline" code passed through
        without mapping. Decimal text such as ``"1.0"`` reads as ``"1"``.
        """

        return Code.coerce(_code_text(self.payload.get("estrogen_receptor")))

    @property
    def progesterone_receptor(self) -> Optional[Code]:
        """Registry PR code without a meaning, on the ER code scale (code 30 included)."""

        return Code.coerce(_code_text(self.payload.get("progesterone_receptor")))

    @property
    def her2(self) -> Optional[Code]:
        """Registry HER2 code without a meaning, on the ER code scale.

        Code 30 is the collaborative-stage "030 borderline" code passed
        through without mapping; it occurs in ER and PR as well.
        """

        return Code.coerce(_code_text(self.payload.get("her2")))

    @property
    def vital_status(self) -> Optional[str]:
        """Reported vital status code as text."""

        return _code_text(self.payload.get("vital_status"))


def _whole(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else None


def _code_text(value: Any) -> Optional[str]:
    """Return a reported code as text, keeping its case.

    Whole numbers read as integer text whether they arrive as numbers or as
    decimal text (S4-007): ``8500.0`` and ``"1.0"`` read as ``"8500"`` and
    ``"1"``. Booleans and missing values are None.
    """

    if isinstance(value, bool):
        return None
    return source_code(value, uppercase=False)


class CancerRegistryEntry(RegistryFacts, MutableEntity):
    """One tumor record of a patient in the cancer registry.

    Keyed by the patient and the registry's tumor record number
    (``TUMOR_RECORD_NUMBER``), which is expected to be unique per patient.
    The registry group ID (``cancer_outcome_registry_id``) is a nullable
    attribute: it is often missing, several tumors can share it, and it is
    what MagView exams point at. An entry is a reference to a registry
    record, not itself a diagnosis or outcome.

    When one patient's tumor number appears under several registry groups,
    the rows are different tumors that share an identity. They are never
    merged: each group's entry is keyed ``(patient_id, record_id,
    identity_group)`` with ``identity_group`` set to that group ID, and the
    load reports ``ambiguous_registry_identity``. ``identity_group`` is None,
    and the key the usual pair, for every other entry.

    Parameters
    ----------
    patient_id : str
        Patient the tumor record belongs to; part of the key.
    record_id : str
        Tumor record ID within that patient; part of the key.
    payload : mapping, optional
        Registry facts, copied into a new dict. Default None gives an empty dict.
    metadata : mapping, optional
        Consumer metadata, copied into a new dict. Default None gives an empty dict.
    source : SourceRef or None, optional
        Row the entry was read from. Default None.
    registry_id : str or None, optional, keyword-only
        Registry group ID. Default None: the entry is in no group, so no
        group pointer reaches it. Not part of the key; changing it moves the
        entry between groups.
    identity_group : str or None, optional, keyword-only
        Registry group ID that separates this entry from another tumor of
        the same patient and record ID; part of the key when set. Default
        None: the record ID alone identifies the tumor.

    Raises
    ------
    ValueError
        ``patient_id`` or ``record_id`` is empty or not a string, or a
        supplied ``registry_id`` or ``identity_group`` is.

    Notes
    -----
    Exams reach entries two ways: ``Exam.registry_references`` holds exact
    entry keys, and ``Exam.registry_group_references`` holds
    ``(patient_id, registry_id)`` group pointers that reach every entry of
    that group, including ones registered later. Payload and metadata are
    mutable; graph copies independently copy them. No tumor outcome is
    inferred.

    Examples
    --------
    >>> entry = CancerRegistryEntry("P", "1", registry_id="R")
    >>> entry.identity, entry.registry_id
    (('P', '1'), 'R')
    """

    kind = "registry"
    __key_fields__ = ("patient_id", "record_id", "identity_group")
    _alias_fields = frozenset({"registry_id"})

    def _primary_ids(self, space: Space) -> SpaceIds:
        return SpaceIds(space, patient_id=self.patient_id)

    def _inherited_ids(self) -> Mapping[Space, SpaceIds]:
        patient = self.patient
        if patient is None:
            return {}
        return {space: SpaceIds(space, patient_id=ids.patient_id) for space, ids in patient._space_ids.items()}

    patient_id: str
    """Patient the tumor record belongs to; part of the key."""
    record_id: str
    """Tumor record ID within the patient; part of the key."""
    registry_id: Optional[str]
    """Registry group ID that MagView exams point at, or None."""
    identity_group: Optional[str]
    """Group ID keeping this tumor apart from another with its record ID, or None."""
    payload: Dict[str, Any]
    """Explicitly mapped registry fields."""
    metadata: Dict[str, Any]
    """Consumer metadata."""

    def __init__(
        self,
        patient_id: str,
        record_id: str,
        payload: Optional[Mapping[str, Any]] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        source: Optional[SourceRef] = None,
        *,
        registry_id: Optional[str] = None,
        identity_group: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.patient_id = patient_id
        self.record_id = record_id
        self.registry_id = registry_id
        self.identity_group = identity_group
        self.payload = dict(payload or {})
        self.metadata = dict(metadata or {})
        self.source = source

    def _coerce(self, name: str, value: Any) -> Any:
        if name in {"patient_id", "record_id"}:
            return _required_text(value, name)
        if name in {"registry_id", "identity_group"}:
            return None if value is None else _required_text(value, name)
        if name in {"payload", "metadata"}:
            return dict(value or {})
        if name == "source":
            return optional_source(value)
        return value

    def _key_with(self, overrides: Mapping[str, Any]) -> Union[Tuple[str, str], Tuple[str, str, str]]:
        patient_id = overrides.get("patient_id", self.patient_id)
        record_id = overrides.get("record_id", self.record_id)
        group = overrides.get("identity_group", self.__dict__.get("identity_group"))
        return (patient_id, record_id) if group is None else (patient_id, record_id, group)

    @property
    def record_key(self) -> Tuple[str, str]:
        """``(patient_id, record_id)``, shared by entries kept apart by ``identity_group``."""

        return self.patient_id, self.record_id

    @property
    def identity(self) -> Union[Tuple[str, str], Tuple[str, str, str]]:
        """``(patient_id, record_id)``, or ``(patient_id, record_id, identity_group)`` when set."""

        return self._key_with({})

    @property
    def group(self) -> Optional[Tuple[str, str]]:
        """``(patient_id, registry_id)``, the group pointer that reaches this entry, or None."""

        return None if self.registry_id is None else (self.patient_id, self.registry_id)

    @property
    def exams(self) -> Tuple["Exam", ...]:
        """Registered exams assigned to this entry, exactly or through its group."""

        graph = self.graph
        return graph.parents(self, "exam") if graph is not None else ()

    @property
    def patient(self) -> Optional["Patient"]:
        """The patient with this entry's ``patient_id`` if registered, else None."""

        graph = self.graph
        return graph.patient(self.patient_id) if graph is not None else None

    def _scope_patient_id(self) -> Optional[str]:
        return self.patient_id

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "patient_id": self.patient_id,
            "record_id": self.record_id,
            "registry_id": self.registry_id,
            "payload": self.payload,
            "metadata": self.metadata,
            "source": self.source,
        }


def _required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()
