"""Breast-imaging exams and their per-breast views."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, FrozenSet, Iterable, Mapping, Optional, Set, Tuple

from embed_data_graph.clinical.incomplete import UnkeyedFinding
from embed_data_graph.core.codes import Code
from embed_data_graph.core.source import SourceRef, optional_source
from embed_data_graph.core.identity import Space, SpaceIds
from embed_data_graph.core.entity import MutableEntity, Reference, readonly_mapping
from embed_data_graph.core.graph import _ensure_graph
from embed_data_graph.core.primitives import Laterality

if TYPE_CHECKING:
    from embed_data_graph.clinical.findings import Finding
    from embed_data_graph.clinical.pathology import CancerRegistryEntry, Pathology
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.clinical.procedures import Procedure
    from embed_data_graph.imaging.images import MammogramImage


@dataclass(frozen=True)
class BreastSide:
    """The findings, images, procedures and pathology of one breast within an exam.

    Computed from the exam on each access, so it always reflects current
    laterality. A bilateral finding or procedure appears on both sides.
    Procedures are placed by their own side (``identity.laterality``), not by
    the side of the findings they are linked to, which can differ.

    What cannot be placed on a side is listed on both sides as *possible*,
    never dropped: a procedure of UNKNOWN side, its pathology and pathology
    attached to the exam itself may concern either breast, and an image
    without a single known side may show either. Treat a ``possible_*``
    entry as "this breast may have it", not as a confirmed fact, and not its
    absence as a negative result.

    Attributes
    ----------
    accession_number : str
        The exam's accession.
    laterality : Laterality
        LEFT or RIGHT.
    findings : tuple of Finding
        Findings on this side in the exam's order.
    images : tuple of MammogramImage
        Images of this side in the exam's order.
    procedures : tuple of Procedure
        The exam's procedures (attached to it or to its findings) whose side
        is this one or BILATERAL.
    pathology : tuple of Pathology
        Pathology of those procedures, plus pathology attached directly to a
        finding on this side, once each.
    possible_procedures : tuple of Procedure
        The exam's procedures of UNKNOWN side; listed on both sides.
    possible_pathology : tuple of Pathology
        Pathology of those procedures and pathology attached directly to the
        exam, not already in ``pathology``; listed on both sides.
    possible_images : tuple of MammogramImage
        Images whose laterality is not a single side (UNKNOWN or BILATERAL);
        listed on both sides.

    Examples
    --------
    >>> from embed_data_graph import Laterality, load_embed
    >>> row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "side": "L",
    ...        "procdate_anon": "2021-04-02", "type": "B", "bside": None, "path_severity": 0}
    >>> sides = load_embed(magview=[row]).graph.exam("A").breast_sides
    >>> [(side.value, len(view.pathology), len(view.possible_pathology)) for side, view in sides.items()]
    [('L', 0, 1), ('R', 0, 1)]
    """

    accession_number: str
    """The exam's accession."""
    laterality: Laterality
    """LEFT or RIGHT."""
    findings: Tuple["Finding", ...] = ()
    """Findings on this side."""
    images: Tuple["MammogramImage", ...] = ()
    """Images of this side."""
    procedures: Tuple["Procedure", ...] = ()
    """Procedures on this side or bilateral, placed by the procedure's own side."""
    pathology: Tuple["Pathology", ...] = ()
    """Pathology of this side's procedures and of this side's findings, once each."""
    possible_procedures: Tuple["Procedure", ...] = ()
    """Procedures of UNKNOWN side, which may concern this breast."""
    possible_pathology: Tuple["Pathology", ...] = ()
    """Pathology that may concern this breast: unknown-side procedures' and the exam's own."""
    possible_images: Tuple["MammogramImage", ...] = ()
    """Images without a single known side, which may show this breast."""


def _description_laterality(description: Optional[str]) -> Laterality:
    """Return the breasts an exam description names, checked in a fixed order.

    The description is lowercased: a leading ``bi`` token (after optional
    whitespace) or the substring ``bil`` means BILATERAL, otherwise ``left`` means LEFT, otherwise ``right`` means RIGHT,
    otherwise UNKNOWN. The order settles descriptions that name several sides;
    this is the rule the EMBED cohort pipelines have used on ``desc``.
    """

    text = (description or "").lower()
    if "bil" in text or re.match(r"\s*bi\b", text):
        return Laterality.BILATERAL
    if "left" in text:
        return Laterality.LEFT
    if "right" in text:
        return Laterality.RIGHT
    return Laterality.UNKNOWN


class Exam(MutableEntity):
    """A breast-imaging exam, keyed by accession number.

    Parameters
    ----------
    accession_number : str
        Non-empty exam accession.
    patient_id : str or None, optional
        Owning patient. When given, it is also recorded as a source claim.
        Default None.
    exam_date : str or None, optional
        Exam date as supplied, conventionally ISO ``YYYY-MM-DD``; any form of the
        clinical date grammar (see ``core.dates``) is read as a date. Default None.
    description : str or None, optional
        Source exam (procedure) description. Default None.
    density : Code or None, optional
        Breast tissue density with its meaning (EMBED ``1``-``4``, ``5``
        normal male); not an ordinal scale. Default None.
    exam_type : Code or None, optional
        Exam type derived from the description, such as ``screening``.
    visit_type : Code or None, optional
        Visit type with its meaning. Default None.
    modality : Code or None, optional
        Exam modality with its meaning. Default None.
        Text is accepted for these four as a code without meaning.
    patient_age : float or None, optional
        Patient age in years at the exam, top-coded to 89 in EMBED. Default None.
    asserted_patient_ids : iterable of str, optional
        Source patient claims. A single claim with no ``patient_id`` makes
        that patient the owner; conflicting claims leave the exam unowned.
    linked_accessions : iterable of str, optional
        Accessions of exams in the same imaging episode (never prior or
        follow-up exams). Targets may be missing.
    registry_references : iterable of tuple of str, optional
        Exact registry entry keys, each naming one tumor record:
        ``(patient_id, record_id)``, or ``(patient_id, record_id,
        identity_group)`` for a tumor number shared across registry groups.
    owner_explicit : bool, optional
        Whether ``patient_id`` was chosen explicitly and survives later source
        claims. Default False.
    metadata : mapping, optional
        Consumer metadata, copied into a dict.
    source : SourceRef or None, optional
        Row the exam was read from. Anything else raises TypeError.
    location_id : str or None, optional
        Opaque identifier of the exam location (EMBED ``loc_num_anon``); no
        site, facility or ordering is implied. Default None.

    accession_type : str or None, optional
        Source accession category; default None.
    total_left_findings, total_right_findings : float or None, optional
        Reported finding totals, without recomputation; default None.
    registry_group_references : iterable of (str, str), optional
        Registry group pointers ``(patient_id, registry_id)``, as MagView's
        ``cancer_outcome_registry_id`` supplies them. Each reaches every
        registry entry of that patient with that ``registry_id``, including
        entries registered later.

    Notes
    -----
    Collections such as ``findings`` are resolved by the owning graph from the
    keys that related entities store; an exam without a graph has none. Adding
    a child to an exam without a graph first registers the exam in a new one.

    Examples
    --------
    >>> from embed_data_graph import Exam, Finding
    >>> exam = Exam("A1")
    >>> finding = exam.add_finding(Finding("A1", "1", laterality="B"))
    >>> sorted(side.value for side in exam.breast_sides)
    ['L', 'R']
    """

    kind = "exam"
    __key_fields__ = ("accession_number",)

    def _primary_ids(self, space: Space) -> SpaceIds:
        return SpaceIds(space, accession=self.accession_number)
    _references = (
        Reference("patient_id", "patient"),
        Reference("linked_accessions", "exam", "association", many=True),
        Reference("registry_references", "registry", "child", many=True),
        Reference("registry_group_references", "registry_group", "child", many=True),
    )

    @classmethod
    def _indexed_fields(cls) -> FrozenSet[str]:
        return super()._indexed_fields() | {"asserted_patient_ids"}

    accession_number: str
    """Exam accession; the registry key."""
    patient_id: Optional[str]
    """Owning patient, or None when unowned or claims conflict."""
    exam_date: Optional[str]
    """Exam date as supplied."""
    description: Optional[str]
    """Source exam description."""
    density: Optional[Code]
    """Breast tissue density and its meaning; not an ordinal scale."""
    exam_type: Optional[Code]
    """Exam type derived from the description, such as ``screening``."""
    visit_type: Optional[Code]
    """Visit type and its meaning."""
    modality: Optional[Code]
    """Exam modality and its meaning."""
    patient_age: Optional[float]
    """Patient age in years at the exam; EMBED top-codes ages of 90 or more to 89."""
    accession_type: Optional[str]
    """Source accession category, including non_magview when supplied."""
    total_left_findings: Optional[float]
    """Reported left finding count; None when absent or conflicting."""
    total_right_findings: Optional[float]
    """Reported right finding count; None when absent or conflicting."""
    location_id: Optional[str]
    """Opaque exam-location identifier; no site or ordering is implied."""
    asserted_patient_ids: Set[str]
    """Source patient claims; not a choice of owner."""
    linked_accessions: Set[str]
    """Accessions of same-episode exams this exam lists."""
    registry_references: Set[Tuple[str, ...]]
    """Exact registry entry keys: ``(patient_id, record_id[, identity_group])``."""
    registry_group_references: Set[Tuple[str, str]]
    """Registry group pointers ``(patient_id, registry_id)``; each reaches every
    entry of that group, including entries registered later."""
    metadata: Dict[str, Any]
    """Consumer metadata."""
    source: Optional[SourceRef]
    """Row the exam was read from."""

    def __init__(
        self,
        accession_number: str,
        patient_id: Optional[str] = None,
        exam_date: Optional[str] = None,
        description: Optional[str] = None,
        density: Optional[Code] = None,
        exam_type: Optional[Code] = None,
        visit_type: Optional[Code] = None,
        modality: Optional[Code] = None,
        patient_age: Optional[float] = None,
        asserted_patient_ids: Optional[Iterable[str]] = None,
        linked_accessions: Optional[Iterable[str]] = None,
        registry_references: Optional[Iterable[Tuple[str, ...]]] = None,
        owner_explicit: bool = False,
        metadata: Optional[Mapping[str, Any]] = None,
        source: Optional[SourceRef] = None,
        location_id: Optional[str] = None,
        accession_type: Optional[str] = None,
        total_left_findings: Optional[float] = None,
        total_right_findings: Optional[float] = None,
        registry_group_references: Optional[Iterable[Tuple[str, str]]] = None,
    ) -> None:
        super().__init__()
        self.accession_number = accession_number
        claims = set(asserted_patient_ids or ())
        if patient_id is not None:
            claims.add(patient_id)
        elif len(claims) == 1:
            patient_id = next(iter(claims))
        self.patient_id = patient_id
        self.asserted_patient_ids = claims
        self.exam_date = exam_date
        self.description = description
        self.density = Code.coerce(density)
        self.exam_type = Code.coerce(exam_type)
        self.visit_type = Code.coerce(visit_type)
        self.modality = Code.coerce(modality)
        self.patient_age = patient_age
        self.location_id = location_id
        self.accession_type = accession_type
        self.total_left_findings = total_left_findings
        self.total_right_findings = total_right_findings
        self.linked_accessions = set(linked_accessions or ())
        self.registry_references = set(registry_references or ())
        self.registry_group_references = set(registry_group_references or ())
        self._owner_explicit = bool(owner_explicit)
        # Which loader tables asserted which claims; see load_embed.
        self._claim_sources: Dict[str, FrozenSet[str]] = {}
        self.metadata = dict(metadata or {})
        self.source = source
        self._unkeyed_findings: Dict[str, Tuple[UnkeyedFinding, ...]] = {}

    @property
    def unkeyed_findings(self) -> Tuple[UnkeyedFinding, ...]:
        """Assessment rows lacking finding numbers, grouped by source table.

        These snapshot records have UNKNOWN side and retain their assessment
        and descriptors. They are separate from keyed ``findings`` and must be
        included in exam-level assessment review. No identity is synthesized.
        """

        return tuple(item for table in sorted(self._unkeyed_findings)
                     for item in self._unkeyed_findings[table])

    def replace_unkeyed_findings(self, table: str, records: Iterable[UnkeyedFinding]) -> None:
        """Replace this exam's unkeyed-finding snapshot from one source table.

        Parameters
        ----------
        table : str
            The ``load_embed`` table the rows came from.
        records : iterable of UnkeyedFinding
            The complete new snapshot; empty clears the table's records.

        Notes
        -----
        Mutates this exam only. ``load_embed`` keeps
        ``graph.unresolved_records`` in step; a caller editing a loaded exam
        by hand owns that consistency.
        """

        stored = tuple(records)
        if stored:
            self._unkeyed_findings[table] = stored
        else:
            self._unkeyed_findings.pop(table, None)

    @property
    def contested(self) -> bool:
        """Whether multiple patients claim this exam, even with an explicit owner."""

        return len(self.asserted_patient_ids) > 1

    def _coerce(self, name: str, value: Any) -> Any:
        if name == "accession_number":
            return _required_text(value, "accession_number")
        if name == "patient_id":
            return None if value is None else _required_text(value, "patient_id")
        if name in {"asserted_patient_ids", "linked_accessions"}:
            return {_required_text(item, "identifier") for item in value or ()}
        if name in {"registry_references", "registry_group_references"}:
            result = set()
            for key in value or ():
                if len(key) != 2:
                    raise ValueError(f"{name} hold (patient_id, identifier) pairs")
                result.add(tuple(_required_text(part, "registry reference") for part in key))
            return result
        if name == "metadata":
            return dict(value or {})
        if name in {"density", "exam_type", "visit_type", "modality"}:
            return Code.coerce(value)
        if name == "source":
            return optional_source(value)
        return value

    def _prepare_update(self, values: Dict[str, Any]) -> Dict[str, Any]:
        # A caller changing the owner chooses it explicitly; claim
        # reconciliation passes _owner_explicit itself.
        if "patient_id" in values and "_owner_explicit" not in values:
            values["_owner_explicit"] = True
        return values

    def _renamed_reference(self, field: str) -> Dict[str, Any]:
        # A rekeyed patient keeps its exams even though the source claims
        # still name the old ID.
        return {"_owner_explicit": True} if field == "patient_id" else {}

    @property
    def owner_explicit(self) -> bool:
        """Whether ``patient_id`` was chosen explicitly and survives source claims."""

        return bool(self.__dict__.get("_owner_explicit", False))

    # -- related entities --------------------------------------------------

    def _children(self, kind: str) -> Tuple[Any, ...]:
        graph = self.graph
        return graph.children(self, kind) if graph is not None else ()

    @property
    def patient(self) -> Optional["Patient"]:
        """The owning patient if registered, else None."""

        graph = self.graph
        return graph.patient(self.patient_id) if graph is not None and self.patient_id else None

    @property
    def findings(self) -> Tuple["Finding", ...]:
        """Findings of this exam."""

        return self._children("finding")

    @property
    def images(self) -> Tuple["MammogramImage", ...]:
        """Images of this exam."""

        return self._children("image")

    @property
    def procedures(self) -> Tuple["Procedure", ...]:
        """Procedures attached to this exam or to any of its findings, once each."""

        return _unique([*self._children("procedure"), *(p for f in self.findings for p in f.procedures)])

    @property
    def pathology(self) -> Tuple["Pathology", ...]:
        """Pathology attached to this exam, its procedures or its findings, once each."""

        return _unique(
            [
                *self._children("pathology"),
                *(item for procedure in self.procedures for item in procedure.pathology),
                *(item for finding in self.findings for item in finding.pathology),
            ]
        )

    @property
    def registry_entries(self) -> Tuple["CancerRegistryEntry", ...]:
        """Assigned registry entries: exact references plus every member of each group pointer.

        Entries are live and deduplicated; missing targets contribute no object
        and resolve when registered later.
        """

        return self._children("registry")

    @property
    def linked_exams(self) -> Tuple["Exam", ...]:
        """Registered exams linked to this one from either side."""

        graph = self.graph
        return graph.linked_exams(self) if graph is not None else ()

    @property
    def imaged_laterality(self) -> Laterality:
        """Which breasts this exam imaged, derived from its description on each access.

        No EMBED column records the imaged breasts. The description is
        searched case-insensitively: a leading ``bi`` token (after optional
        whitespace) or the substring ``bil`` is BILATERAL, else ``left`` is LEFT, else ``right`` is RIGHT, else
        UNKNOWN. Findings and images are never used: a finding side lists a
        breast with a finding, and image metadata may cover only part of an
        exam. UNKNOWN never defaults to a side; ``imaged_laterality.expand()``
        gives the imaged sides, or () when unknown.

        Unlike ``breast_sides``, a finding-free imaged breast is included and
        a finding does not make a breast imaged.

        Examples
        --------
        >>> Exam("A1", description="MG Diagnostic Left w/ Tomo").imaged_laterality
        <Laterality.LEFT: 'L'>
        >>> Exam("A2", description="MG Screening Bilateral").imaged_laterality.expand()
        (<Laterality.LEFT: 'L'>, <Laterality.RIGHT: 'R'>)
        """

        return _description_laterality(self.description)

    @property
    def breast_sides(self) -> Mapping[Laterality, BreastSide]:
        """Left and right views of this exam, keyed LEFT then RIGHT.

        A side is listed when it has a finding, an image or a procedure. When
        anything cannot be placed on a side (a procedure of UNKNOWN side, its
        pathology, pathology attached to the exam itself, or an image without
        a single side), both sides are listed and carry it in their
        ``possible_*`` fields: a breast that may have a result is never shown
        as having none. See ``BreastSide``.
        """

        def empty() -> Dict[str, list]:
            return {"findings": [], "images": [], "procedures": [], "pathology": []}

        sides: Dict[Laterality, Dict[str, list]] = {}
        for finding in self.findings:
            for side in finding.laterality.expand():
                items = sides.setdefault(side, empty())
                items["findings"].append(finding)
                items["pathology"].extend(finding._children("pathology"))
        possible_images = []
        for image in self.images:
            if image.laterality.is_unilateral:
                sides.setdefault(image.laterality, empty())["images"].append(image)
            else:
                possible_images.append(image)
        possible_procedures = []
        for procedure in self.procedures:
            placed = procedure.identity.laterality.expand()
            if not placed:
                possible_procedures.append(procedure)
            for side in placed:
                items = sides.setdefault(side, empty())
                items["procedures"].append(procedure)
                items["pathology"].extend(procedure.pathology)
        possible_pathology = _unique([*(item for procedure in possible_procedures for item in procedure.pathology),
                                      *self._children("pathology")])
        if possible_procedures or possible_pathology or possible_images:
            for side in (Laterality.LEFT, Laterality.RIGHT):
                sides.setdefault(side, empty())
        views = {}
        for side, items in sorted(sides.items(), key=lambda item: item[0].value):
            pathology = _unique(items["pathology"])
            views[side] = BreastSide(
                self.accession_number, side, tuple(items["findings"]), tuple(items["images"]),
                procedures=_unique(items["procedures"]), pathology=pathology,
                possible_procedures=tuple(possible_procedures),
                possible_pathology=tuple(item for item in possible_pathology
                                         if all(item is not placed for placed in pathology)),
                possible_images=tuple(possible_images))
        return readonly_mapping(views)

    # -- building ----------------------------------------------------------

    def add_finding(self, finding: "Finding") -> "Finding":
        """Attach a finding with this accession and return it.

        Raises
        ------
        ValueError
            The finding has another accession, or its key is already taken.
        """

        return _ensure_graph(self).attach(self, finding)

    def add_image(self, image: "MammogramImage") -> "MammogramImage":
        """Attach an image to this exam and return it.

        Raises
        ------
        ValueError
            The image has another accession, or its key or SOP UID is taken.
        """

        return _ensure_graph(self).attach(self, image)

    def add_procedure(self, procedure: "Procedure") -> "Procedure":
        """Attach a procedure directly to this exam and return it."""

        return _ensure_graph(self).attach(self, procedure)

    def add_pathology(self, pathology: "Pathology") -> "Pathology":
        """Attach a pathology bundle directly to this exam and return it."""

        return _ensure_graph(self).attach(self, pathology)

    def add_registry_entry(self, entry: "CancerRegistryEntry") -> "CancerRegistryEntry":
        """Assign a cancer-registry entry to this exam and return it."""

        return _ensure_graph(self).attach(self, entry)

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "accession_number": self.accession_number,
            "patient_id": self.patient_id,
            "asserted_patient_ids": self.asserted_patient_ids,
            "owner_explicit": self.owner_explicit,
            "exam_date": self.exam_date,
            "description": self.description,
            "density": self.density,
            "exam_type": self.exam_type,
            "visit_type": self.visit_type,
            "modality": self.modality,
            "patient_age": self.patient_age,
            "location_id": self.location_id,
            "accession_type": self.accession_type,
            "unkeyed_findings": self.unkeyed_findings,
            "total_left_findings": self.total_left_findings,
            "total_right_findings": self.total_right_findings,
            "linked_accessions": self.linked_accessions,
            "registry_references": self.registry_references,
            "registry_group_references": self.registry_group_references,
            "metadata": self.metadata,
            "source": self.source,
        }


def _required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _unique(items: Iterable[Any]) -> Tuple[Any, ...]:
    seen: Set[int] = set()
    result = []
    for item in items:
        if id(item) not in seen:
            seen.add(id(item))
            result.append(item)
    return tuple(result)
