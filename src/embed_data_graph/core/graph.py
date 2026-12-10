"""DatasetGraph: owns entities and resolves the keys they store into objects."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Dict,
    FrozenSet,
    Hashable,
    Iterable,
    List,
    Literal,
    Mapping,
    Optional,
    Set,
    Tuple,
    TypeVar,
    cast,
    overload,
)

from embed_data_graph.core.entity import MutableEntity, Reference
from embed_data_graph.core.identity import Space, check_space
from embed_data_graph.core.source import Issue, UnresolvedReference
from embed_data_graph.core.tabular import Scalar, SourceColumns, TableName, TableSchema

if TYPE_CHECKING:
    from pandas import DataFrame  # type: ignore[import-untyped]
    from embed_data_graph.clinical.exams import Exam
    from embed_data_graph.clinical.findings import Finding
    from embed_data_graph.clinical.pathology import CancerRegistryEntry, Pathology
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity
    from embed_data_graph.core.selection import Selection
    from embed_data_graph.core.validation import ValidationResult
    from embed_data_graph.imaging.images import MammogramImage
    from embed_data_graph.imaging.rois import RegionOfInterest

_EntityT = TypeVar("_EntityT", bound=MutableEntity)

KINDS = ("patient", "exam", "finding", "procedure", "pathology", "registry", "image", "roi")
"""Registry kinds, one per entity class."""

Level = Literal["patient", "exam", "finding", "procedure", "pathology", "registry", "image", "roi"]


class AmbiguousLookupError(LookupError):
    """A single-result lookup matched several entities.

    Lookups that return one entity or None raise this instead of choosing
    one or answering None: None means *nothing matches*, so it must not
    stand for *several match*. Every match is kept in ``candidates``; the
    graph is not changed.

    Attributes
    ----------
    candidates : tuple
        Every matching entity, in index order.

    Examples
    --------
    >>> from embed_data_graph import AmbiguousLookupError, CancerRegistryEntry, DatasetGraph
    >>> graph = DatasetGraph()
    >>> for group in ("G1", "G2"):
    ...     _ = graph.register(CancerRegistryEntry("P", "1", registry_id=group, identity_group=group))
    >>> try:
    ...     graph.registry_entry("P", "1")
    ... except AmbiguousLookupError as error:
    ...     print([entry.identity for entry in error.candidates])
    [('P', '1', 'G1'), ('P', '1', 'G2')]
    """

    candidates: Tuple[Any, ...]
    """Every matching entity, in index order."""

    def __init__(self, message: str, candidates: Iterable[Any]) -> None:
        super().__init__(message)
        self.candidates = tuple(candidates)


class DatasetGraph:
    """Owns entities, resolves their key references and keeps lookup indexes.

    Entities store the keys of related entities (a finding stores its exam's
    accession). The graph resolves those keys through indexes, so entities can
    be registered in any order and a relationship appears as soon as both ends
    are present. A key whose target is absent is reported by
    ``unresolved_references`` rather than rejected.

    Parameters
    ----------
    source_scope : str or None, optional
        Default label for SourceRef diagnostics created by loads into this
        graph. None or empty means ``"in-memory"``.
    primary_space : {"anon", "orig"}, optional
        Identity space of every key, typed field and default lookup. Default
        ``"anon"``, the anonymized EMBED identifiers. ``"orig"`` keys entities
        by original (PHI) identifiers; ``load_embed`` then reads the
        original-space partner of each default ``*_anon`` binding. Fixed for
        the graph's lifetime and kept by pickle, partitions and selections.

    Attributes
    ----------
    load_issues : tuple of Issue
        Deduplicated diagnostics from loads into this graph. Historical issues
        remain after corrections; the ``issues`` table projects exactly these.
        Partitions retain entity-addressed issues.
    unresolved_records : dict
        Source payload snapshots whose clinical identity could not be resolved,
        keyed by the attachment the adapter could establish. They are not
        entities or inferred events.

    Raises
    ------
    ValueError
        ``primary_space`` is not ``"anon"`` or ``"orig"``.

    Notes
    -----
    Lookups return live objects or None. Collection properties are tuples in
    registration order; a rekeyed entity moves to the end. The graph opens no
    files and owns no pixels.

    Identifiers in the other space are indexed separately per space, so
    ``graph.patient(pid, space="orig")`` never matches an anonymized ID, even
    one with the same text.

    ``repr(graph)`` shows entity counts, ``source_scope``, ``primary_space``
    and ``contains_phi``; it never shows identifiers or values.

    Examples
    --------
    >>> from embed_data_graph import DatasetGraph, Exam, Finding
    >>> graph = DatasetGraph()
    >>> finding = graph.register(Finding("A1", "1", laterality="L"))
    >>> exam = graph.register(Exam("A1"))
    >>> exam.findings == (finding,)
    True
    """

    def __init__(self, source_scope: Optional[str] = None, *, primary_space: Space = "anon") -> None:
        self._primary_space: Space = check_space(primary_space, "primary_space")
        self._read_phi = False
        # An explicit columns= binding read an original column as a primary key:
        # keys may be PHI, so without_space never clears this.
        self._phi_keys = False
        # Column names each load classified per identity space (names only), so
        # without_space can drop them from row snapshots.
        self._space_columns: Dict[str, Set[str]] = {}
        # load_embed calls into this graph; orders source-value provenance.
        self._loads = 0
        self.source_scope = source_scope or "in-memory"
        self._entities: Dict[str, Dict[Hashable, Any]] = {kind: {} for kind in KINDS}
        self._referrers: Dict[Tuple[str, Hashable], Dict[Tuple[int, str], MutableEntity]] = defaultdict(dict)
        self._aliases: Dict[str, Dict[Hashable, MutableEntity]] = defaultdict(dict)
        # Secondary-space identifiers, ``index@space -> value -> holders``. A value
        # may be held by several entities (a data fact); lookups then decline.
        self._space_holders: Dict[str, Dict[Hashable, Dict[int, MutableEntity]]] = defaultdict(dict)
        self._scoped: Dict[str, Dict[int, MutableEntity]] = defaultdict(dict)
        self._context: Set[int] = set()
        self.unresolved_records: Dict[Any, Any] = {}
        self.load_issues: Tuple[Issue, ...] = ()
        self._claimants: Dict[str, Dict[int, Exam]] = defaultdict(dict)
        self._registry_groups: Dict[Tuple[str, str], Dict[int, MutableEntity]] = defaultdict(dict)
        self._registry_records: Dict[Tuple[str, str], Dict[int, MutableEntity]] = defaultdict(dict)

    # -- pickling ------------------------------------------------------------

    def __repr__(self) -> str:
        counts = ", ".join(f"{kind}={len(self._entities[kind])}" for kind in KINDS)
        # The PHI label is always shown, so a notebook says at a glance whether
        # the graph may hold original identifiers.
        return (f"DatasetGraph({counts}, source_scope={self.source_scope!r}, "
                f"primary_space={self._primary_space!r}, contains_phi={self.contains_phi})")

    def __getstate__(self) -> Dict[str, Any]:
        # Indexes are keyed by object identity, which does not survive pickling
        # or deepcopy, so only entities and plain state are kept; the indexes
        # are rebuilt from them on load.
        return {
            "source_scope": self.source_scope,
            "primary_space": self._primary_space,
            "read_phi": self._read_phi,
            "phi_keys": self._phi_keys,
            "space_columns": {space: sorted(names) for space, names in self._space_columns.items()},
            "loads": self._loads,
            "entities": [list(self._entities[kind].values()) for kind in KINDS],
            "context": [(entity.kind, entity.key) for kind in KINDS
                        for entity in self._entities[kind].values() if id(entity) in self._context],
            "unresolved_records": self.unresolved_records,
            "load_issues": self.load_issues,
        }

    def __setstate__(self, state: Dict[str, Any]) -> None:
        self.__init__(state["source_scope"], primary_space=state["primary_space"])  # type: ignore[misc]
        self._read_phi = state["read_phi"]
        self._phi_keys = state.get("phi_keys", False)
        self._space_columns = {space: set(names) for space, names in state.get("space_columns", {}).items()}
        self._loads = state.get("loads", 0)
        for entities in state["entities"]:
            for entity in entities:
                self._index(entity)
        self._context = {id(self._entities[kind][key]) for kind, key in state["context"]}
        self.unresolved_records = state["unresolved_records"]
        self.load_issues = state["load_issues"]

    # -- identity spaces -----------------------------------------------------

    @property
    def primary_space(self) -> Space:
        """Identity space of every key, typed field and default lookup.

        Set by ``DatasetGraph(primary_space=...)`` and fixed for the graph's
        lifetime. Default ``"anon"``.
        """
        return self._primary_space

    @property
    def contains_phi(self) -> bool:
        """True when this graph may hold original-space (PHI) identifiers.

        True for an ``orig``-primary graph, while any entity holds
        original-space identifiers in ``ids``, and once a load into this
        graph, or into the graph it was copied from, read an original-space
        column: a requested ``orig`` space or an explicit ``columns=``
        binding of an original-space column. It is a label, not an access
        control. A graph that read original columns stays True, except in
        the copy ``without_space("orig")`` returns, which is False unless
        its keys themselves came from original columns (an ``orig``-primary
        graph or an explicit ``columns=`` binding). Kept by pickle,
        partitions and selections.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph
        >>> DatasetGraph().contains_phi, DatasetGraph(primary_space="orig").contains_phi
        (False, True)
        """
        return self._primary_space == "orig" or self._read_phi or self._phi_keys or any(
            holders for index, holders in self._space_holders.items() if index.endswith("@orig"))

    def without_space(self, space: Space) -> DatasetGraph:
        """Return a deep copy with every identifier and raw value of ``space`` removed.

        Use ``graph.without_space("orig")`` to share a graph loaded with
        original identifiers (``load_embed(spaces=("anon", "orig"))``) with
        people who may not see PHI. The copy has:

        - no ``entity.ids[space]`` entries, and no ``space=`` index for that
          space, so those lookups return None;
        - no source-value column tagged with that space;
        - no column a load classified in that space inside the row snapshots
          of ``unresolved_records`` and of issue contexts;
        - no ``load_issues`` about that space's identifiers: those whose
          context ``space`` or ``partner_space`` is ``space``, or whose
          ``field`` is under ``ids.<space>.``.

        Removing ``"orig"`` from an anonymized-primary graph makes
        ``contains_phi`` False, unless an explicit ``columns=`` binding
        keyed entities by original columns (the curation remap): those keys
        are the entities' identity and stay, and so does the label.

        Parameters
        ----------
        space : {"anon", "orig"}
            The non-primary space to remove.

        Returns
        -------
        DatasetGraph
            A new, independent graph with the same primary space, scope,
            entities, keys and typed fields, and the remaining issues and
            unresolved records. This graph is not modified.

        Raises
        ------
        ValueError
            ``space`` is unknown or is the primary space (keys live there),
            or consumer state on an entity cannot be deep-copied.

        Notes
        -----
        A correctness convenience for approved servers, not a redaction
        tool. It removes what the library tagged with ``space``: identifier
        slots, columns a load classified in that space, and issues about
        it. Unclassified columns and free text (``comment``, descriptions,
        report text) are not inspected. Outputs leaving the server still go
        through the usual anonymization review.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1"}]
        >>> graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
        >>> shared = graph.without_space("orig")
        >>> graph.contains_phi, shared.contains_phi
        (True, False)
        >>> shared.exam("X1", space="orig") is None, list(shared.exam("A1").ids)
        (True, ['anon'])
        """

        from embed_data_graph.core.source_store import LayoutPool

        if check_space(space) == self._primary_space:
            raise ValueError(f"Cannot remove the primary space {space!r}: every key is in it")
        try:
            state = deepcopy(self.__getstate__())
        except Exception as exc:
            raise ValueError("Consumer state cannot be independently copied; provide a __deepcopy__ hook") from exc
        # Strip the copied entities before indexing, so indexes are rebuilt
        # without the space and registration order is kept.
        pool = LayoutPool()
        for entities in state["entities"]:
            for entity in entities:
                if space in entity._space_ids:
                    object.__setattr__(entity, "_space_ids",
                                       {name: ids for name, ids in entity._space_ids.items() if name != space})
                segments = tuple(segment.without_space(space, pool) for segment in entity._source_segments)
                if any(new is not old for new, old in zip(segments, entity._source_segments)):
                    object.__setattr__(entity, "_source_segments", segments)
        output = DatasetGraph.__new__(DatasetGraph)
        output.__setstate__(state)
        names = frozenset(output._space_columns.pop(space, ()))
        if names:
            for entries in output.unresolved_records.values():
                for entry in entries:
                    _drop_columns_in_place(entry, names)
            for patient in output._values("patient"):
                for records in getattr(patient, "_unresolved_clinical", {}).values():
                    for record in records:
                        _drop_columns_in_place(record, names)
        output.load_issues = tuple(
            replace(issue, context=_without_columns(dict(issue.context), names)) if names else issue
            for issue in output.load_issues if not _about_space(issue, space))
        if space == "orig":
            output._read_phi = False
        return output

    def _space_index(self, index: str, space: Optional[Space]) -> Optional[str]:
        """Alias index name for ``space``: None for the primary space's own registry."""

        if space is None or check_space(space) == self._primary_space:
            return None
        return f"{index}@{space}"

    def _space_holders_of(self, index: str, value: Hashable) -> Tuple[MutableEntity, ...]:
        """Every entity holding ``value`` in a secondary-space or non-unique index, in index order."""

        return tuple(self._space_holders.get(index, {}).get(value, {}).values())

    def _space_lookup(self, index: str, value: Hashable) -> Any:
        """The one entity holding ``value`` in a secondary or non-unique index, or None for none.

        Raises AmbiguousLookupError, naming every holder, when several hold it.
        """

        holders = self._space_holders_of(index, value)
        if len(holders) > 1:
            raise AmbiguousLookupError(f"{len(holders)} entities hold {value!r} in {index}", holders)
        return holders[0] if holders else None

    def _set_space_ids(self, entity: MutableEntity, ids: Any) -> None:
        """Store or clear (None) the entity's identifiers in one secondary space.

        ``ids`` is a ``SpaceIds`` whose space is not the primary space. Several
        entities may hold the same secondary identifier.
        """

        from embed_data_graph.core.identity import SpaceIds

        stored = dict(entity._space_ids)
        space = ids.space if isinstance(ids, SpaceIds) else ids
        if space == self._primary_space:
            raise ValueError("secondary identifiers cannot be stored in the primary space")
        if isinstance(ids, SpaceIds):
            stored[space] = ids
        else:
            stored.pop(space, None)
        self._apply_update(entity, {"_space_ids": stored})

    # -- registries ----------------------------------------------------------

    def _values(self, kind: str) -> Tuple[Any, ...]:
        return tuple(self._entities[kind].values())

    @property
    def patients(self) -> Tuple[Patient, ...]:
        """Registered patients in registration order."""
        return self._values("patient")

    @property
    def exams(self) -> Tuple[Exam, ...]:
        """Registered exams in registration order."""
        return self._values("exam")

    @property
    def findings(self) -> Tuple[Finding, ...]:
        """Registered findings in registration order."""
        return self._values("finding")

    @property
    def procedures(self) -> Tuple[Procedure, ...]:
        """Registered procedures in registration order."""
        return self._values("procedure")

    @property
    def pathology(self) -> Tuple[Pathology, ...]:
        """Registered pathology bundles in registration order."""
        return self._values("pathology")

    @property
    def registry_entries(self) -> Tuple[CancerRegistryEntry, ...]:
        """Registered cancer-registry entries in registration order."""
        return self._values("registry")

    @property
    def images(self) -> Tuple[MammogramImage, ...]:
        """Registered images in registration order."""
        return self._values("image")

    @property
    def rois(self) -> Tuple[RegionOfInterest, ...]:
        """Registered regions of interest in registration order."""
        return self._values("roi")

    @overload
    def get(self, kind: Literal["patient"], key: Any) -> Optional[Patient]: ...
    @overload
    def get(self, kind: Literal["exam"], key: Any) -> Optional[Exam]: ...
    @overload
    def get(self, kind: Literal["finding"], key: Any) -> Optional[Finding]: ...
    @overload
    def get(self, kind: Literal["procedure"], key: Any) -> Optional[Procedure]: ...
    @overload
    def get(self, kind: Literal["pathology"], key: Any) -> Optional[Pathology]: ...
    @overload
    def get(self, kind: Literal["registry"], key: Any) -> Optional[CancerRegistryEntry]: ...
    @overload
    def get(self, kind: Literal["image"], key: Any) -> Optional[MammogramImage]: ...
    @overload
    def get(self, kind: Literal["roi"], key: Any) -> Optional[RegionOfInterest]: ...
    @overload
    def get(self, kind: Level, key: Any) -> Optional[MutableEntity]: ...

    def get(self, kind: Level, key: Any) -> Optional[MutableEntity]:
        """Return the entity of ``kind`` with exactly ``key``, or None.

        Parameters
        ----------
        kind : Level
            One of the eight entity kinds: ``"patient"``, ``"exam"``,
            ``"finding"``, ``"procedure"``, ``"pathology"``, ``"registry"``,
            ``"image"`` or ``"roi"``. A literal kind gives a precisely typed
            result.
        key : object
            The entity's exact key; no coercion is applied. Prefer the typed
            lookups (``patient``, ``exam``, ``finding``, ...), which normalize.

        Returns
        -------
        entity or None
            The registered entity, or None when no entity has that key.

        Raises
        ------
        ValueError
            ``kind`` is not one of the eight kinds; the message lists them.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph, Patient
        >>> graph = DatasetGraph()
        >>> graph.get("patient", "P") is None
        True
        """

        try:
            registry = self._entities[kind]
        except KeyError:
            raise ValueError(f"Unknown entity kind {kind!r}; valid kinds: {', '.join(KINDS)}") from None
        return registry.get(key)

    def patient(self, patient_id: str, *, space: Optional[Space] = None) -> Optional[Patient]:
        """Return the patient with ``patient_id``, or None.

        Parameters
        ----------
        patient_id : str
            Patient identifier in ``space``.
        space : {"anon", "orig"} or None, optional
            Identity space of ``patient_id``. Default None, or the primary
            space, looks up the key; the other space looks up identifiers a
            load paired with the patient.

        Returns
        -------
        Patient or None
            The patient, or None when no patient holds the identifier.

        Raises
        ------
        ValueError
            ``space`` is not an identity space.
        AmbiguousLookupError
            Several patients hold the identifier in the secondary space; the
            lookup never picks one, and ``candidates`` names them all.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph, Patient
        >>> graph = DatasetGraph()
        >>> patient = graph.register(Patient("P1"))
        >>> graph.patient("P1") is patient, graph.patient("P1", space="orig")
        (True, None)
        """
        index = self._space_index("patient", space)
        if index is not None:
            return self._space_lookup(index, patient_id)  # type: ignore[no-any-return]
        return self.get("patient", patient_id)

    def exam(self, accession: str, *, space: Optional[Space] = None) -> Optional[Exam]:
        """Return the exam with ``accession``, or None.

        ``space`` selects the identity space of ``accession`` as in
        ``patient``; default None is the primary space. A secondary accession
        held by several exams raises ``AmbiguousLookupError`` naming them;
        None means no exam holds it.
        """
        index = self._space_index("exam", space)
        if index is not None:
            return self._space_lookup(index, accession)  # type: ignore[no-any-return]
        return self.get("exam", accession)

    def finding(self, accession: str, finding_number: Any, *, space: Optional[Space] = None) -> Optional[Finding]:
        """Return the finding ``(accession, str(finding_number))``, or None.

        ``space`` selects the identity space of ``accession``, resolved
        through the exam; default None is the primary space. Finding numbers
        are the same in every space. A secondary accession held by several
        exams raises ``AmbiguousLookupError`` whose ``candidates`` are those
        exams' findings with this number.
        """
        if self._space_index("exam", space) is not None:
            try:
                exam = self.exam(accession, space=space)
            except AmbiguousLookupError as error:
                number = str(finding_number)
                findings = [self.get("finding", (holder.accession_number, number)) for holder in error.candidates]
                raise AmbiguousLookupError(f"{len(error.candidates)} exams hold accession {accession!r} in "
                                           f"{space}", [item for item in findings if item is not None]) from None
            if exam is None:
                return None
            accession = exam.accession_number
        return self.get("finding", (accession, str(finding_number)))

    def procedure(self, identity: ProcedureIdentity) -> Optional[Procedure]:
        """Return the procedure with this ProcedureIdentity, or None.

        A plain ``(patient_id, performed_date, procedure_type, laterality)``
        tuple is converted to a ``ProcedureIdentity`` first; any other value
        raises ``TypeError`` instead of silently finding nothing.
        """
        from embed_data_graph.clinical.procedures import ProcedureIdentity

        if not isinstance(identity, ProcedureIdentity):
            if isinstance(identity, tuple) and len(identity) == 4:
                identity = ProcedureIdentity(*identity)
            else:
                raise TypeError("procedure() takes a ProcedureIdentity or a 4-tuple of its fields")
        return self.get("procedure", identity)

    def image(self, image_id: str) -> Optional[MammogramImage]:
        """Return the image with model ``image_id``, or None."""
        return self.get("image", image_id)

    def roi(self, image_id: str, roi_key: Any) -> Optional[RegionOfInterest]:
        """Return the ROI ``(image_id, str(roi_key))``, or None."""
        return self.get("roi", (image_id, str(roi_key)))

    def registry_entry(self, patient_id: str, record_id: Any) -> Optional[CancerRegistryEntry]:
        """Look up the patient's registry entry with this tumor record ID.

        Parameters
        ----------
        patient_id : str
            Patient identifier.
        record_id : object
            Tumor record identifier (``TUMOR_RECORD_NUMBER``), converted to text.

        Returns
        -------
        CancerRegistryEntry or None
            The one live entry with this patient and record ID, whatever its
            ``identity_group``. None only when the patient has no entry with
            this record ID. Use ``registry_group`` for the entries sharing a
            registry group ID.

        Raises
        ------
        AmbiguousLookupError
            Several entries share this patient and record ID (one tumor
            number under several registry groups; see
            ``CancerRegistryEntry``). ``candidates`` holds all of them;
            ``registry_record_entries`` returns them without raising.
        """
        found = self.registry_record_entries(patient_id, record_id)
        if len(found) > 1:
            raise AmbiguousLookupError(
                f"{len(found)} registry entries share patient {patient_id!r} and record {str(record_id)!r}", found)
        return found[0] if found else None

    def registry_record_entries(self, patient_id: str, record_id: Any) -> Tuple[CancerRegistryEntry, ...]:
        """Every registry entry with this patient and tumor record ID.

        Parameters
        ----------
        patient_id : str
            Patient identifier.
        record_id : object
            Tumor record identifier, converted to text.

        Returns
        -------
        tuple of CancerRegistryEntry
            Live entries in registration order: empty for none, one in the
            usual case, several when the record ID appears under several
            registry groups.
        """
        return cast("Tuple[CancerRegistryEntry, ...]",
                    tuple(self._registry_records.get((patient_id, str(record_id)), {}).values()))

    def registry_group(self, patient_id: str, registry_id: Any) -> Tuple[CancerRegistryEntry, ...]:
        """Return the patient's registry entries with this registry group ID.

        Parameters
        ----------
        patient_id : str
            Patient identifier.
        registry_id : object
            Registry group identifier (``cancer_outcome_registry_id``),
            converted to text.

        Returns
        -------
        tuple of CancerRegistryEntry
            Live entries in registration order; empty when none is registered.
            This is what an exam's group pointer ``(patient_id, registry_id)``
            reaches.
        """
        return cast("Tuple[CancerRegistryEntry, ...]", self._resolve_reference("registry_group", (patient_id, str(registry_id))))

    def source_image(self, sop_uid: str, *, space: Optional[Space] = None) -> Optional[MammogramImage]:
        """Return the original (non-derived) image with this source SOP UID, or None.

        ``space`` selects the identity space of ``sop_uid``; default None is
        the primary space. Each space has its own index, so a UID that is
        equal in both spaces finds each space's image. A secondary UID held by
        several images raises ``AmbiguousLookupError`` naming them; None
        means no image holds it.
        """
        index = self._space_index("sop", space)
        if index is not None:
            return self._space_lookup(index, sop_uid)  # type: ignore[no-any-return]
        return self._aliases["sop"].get(sop_uid)  # type: ignore[return-value]

    def image_at_path(self, path: str, *, space: Optional[Space] = None) -> Optional[MammogramImage]:
        """Return the original image with this source path alias, or None.

        ``space`` selects the identity space of ``path``; default None is the
        primary space. A path is a location alias, not an identity, so several
        images may record it: in any space that raises
        ``AmbiguousLookupError`` naming every holder instead of choosing one.
        None means no image holds it.
        """
        index = self._space_index("path", space)
        return self._space_lookup(index if index is not None else "path", path)  # type: ignore[no-any-return]

    def roi_at_source(self, path: str, position: int) -> Optional[RegionOfInterest]:
        """Return the ROI at a zero-based position of a source path's collection.

        The original image with that path is searched first; otherwise an ROI
        whose own ``source_path`` matches is returned. None when nothing matches.

        Raises
        ------
        AmbiguousLookupError
            Several images record ``path``, or several ROIs record this source
            address; every holder is named.
        """

        image = self.image_at_path(path)
        if image is not None:
            for candidate in image.rois:
                if candidate.collection_position == position:
                    return candidate
        return self._space_lookup("roi_source", (path, position))  # type: ignore[no-any-return]

    # -- structure -----------------------------------------------------------

    @staticmethod
    def _targets(entity: MutableEntity, ref: Reference) -> Tuple[Hashable, ...]:
        value = getattr(entity, ref.field, None)
        if ref.many:
            return tuple(value or ())
        return () if value is None else (value,)

    @staticmethod
    def _reference(entity: MutableEntity, field: str) -> Reference:
        for ref in entity._references:
            if ref.field == field:
                return ref
        raise KeyError(field)

    def _resolve_reference(self, kind: str, target: Hashable) -> Tuple[MutableEntity, ...]:
        """Resolve a stored target; a registry group pointer resolves to its members."""

        if kind == "registry_group":
            return tuple(self._registry_groups.get(cast(Tuple[str, str], target), {}).values())
        entity = self._entities[kind].get(target)
        return () if entity is None else (entity,)

    def _referenced(self, entity: MutableEntity, role: str) -> List[MutableEntity]:
        found: List[MutableEntity] = []
        for ref in entity._references:
            if ref.role == role:
                for target in self._targets(entity, ref):
                    found.extend(self._resolve_reference(ref.kind, target))
        return found

    def _referring(self, entity: MutableEntity, role: str, field: Optional[str] = None) -> List[MutableEntity]:
        found = []
        targets = [(entity.kind, entity.key)]
        group = getattr(entity, "group", None) if entity.kind == "registry" else None
        if group is not None:
            targets.append(("registry_group", group))
        for target in targets:
            for (_, name), referrer in self._referrers.get(target, {}).items():
                if (field is None or name == field) and self._reference(referrer, name).role == role:
                    found.append(referrer)
        return found

    def children(self, entity: MutableEntity, kind: Optional[str] = None) -> Tuple[Any, ...]:
        """Entities that ``entity`` directly contains, optionally of one kind."""

        found = _unique([*self._referring(entity, "parent"), *self._referenced(entity, "child")])
        return tuple(item for item in found if kind is None or item.kind == kind)

    def parents(self, entity: MutableEntity, kind: Optional[str] = None) -> Tuple[Any, ...]:
        """Entities that directly contain ``entity``, optionally of one kind."""

        found = _unique([*self._referenced(entity, "parent"), *self._referring(entity, "child")])
        return tuple(item for item in found if kind is None or item.kind == kind)

    def descendants(self, entity: MutableEntity) -> Tuple[MutableEntity, ...]:
        """Entities ``entity`` contains directly or indirectly, once each."""

        return self._walk(entity, self.children)

    def ancestors(self, entity: MutableEntity) -> Tuple[MutableEntity, ...]:
        """Entities that contain ``entity`` directly or indirectly, once each."""

        return self._walk(entity, self.parents)

    @staticmethod
    def _walk(entity: MutableEntity, step: Callable[[MutableEntity], Tuple[Any, ...]]) -> Tuple[MutableEntity, ...]:
        seen = {id(entity)}
        result: List[MutableEntity] = []
        pending = list(reversed(step(entity)))
        while pending:
            current = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            result.append(current)
            pending.extend(reversed(step(current)))
        return tuple(result)

    def linked_exams(self, exam: Exam) -> Tuple[Exam, ...]:
        """Exams linked to ``exam`` from either side, present in this graph.

        A link is symmetric: it counts whether ``exam`` lists the other
        accession or the other exam lists this one.
        """

        return tuple(
            _unique([*self._referenced(exam, "association"), *self._referring(exam, "association", "linked_accessions")])
        )

    @property
    def unresolved_references(self) -> Tuple[UnresolvedReference, ...]:
        """Stored keys whose target entity is not registered, in no set order."""

        result = []
        for kind in KINDS:
            for entity in self._entities[kind].values():
                for ref in entity._references:
                    for target in self._targets(entity, ref):
                        if not self._resolve_reference(ref.kind, target):
                            result.append(
                                UnresolvedReference(kind, str(entity.key), ref.kind, str(target), "missing endpoint")
                            )
        return tuple(result)

    # -- indexing ------------------------------------------------------------

    def _index(self, entity: MutableEntity) -> None:
        from embed_data_graph.clinical.exams import Exam

        self._entities[entity.kind][entity.key] = entity
        group = getattr(entity, "group", None) if entity.kind == "registry" else None
        if group is not None:
            self._registry_groups[group][id(entity)] = entity
        if entity.kind == "registry":
            self._registry_records[getattr(entity, "record_key")][id(entity)] = entity
        object.__setattr__(entity, "_graph", self)
        for ref in entity._references:
            for target in self._targets(entity, ref):
                self._referrers[(ref.kind, target)][(id(entity), ref.field)] = entity
        for index, alias, unique in _aliases(entity, {}):
            # A non-unique alias keeps every holder, so a lookup can decline to
            # choose instead of answering with whichever was indexed last.
            if "@" in index or not unique:
                self._space_holders[index].setdefault(alias, {})[id(entity)] = entity
            else:
                self._aliases[index][alias] = entity
        if isinstance(entity, Exam):
            for claimant in entity.asserted_patient_ids:
                self._claimants[claimant][id(entity)] = entity
        patient_id = entity._scope_patient_id()
        if patient_id is not None:
            self._scoped[patient_id][id(entity)] = entity

    def _unindex(self, entity: MutableEntity) -> None:
        from embed_data_graph.clinical.exams import Exam

        group = getattr(entity, "group", None) if entity.kind == "registry" else None
        if group is not None:
            members = self._registry_groups.get(group)
            if members is not None:
                members.pop(id(entity), None)
                if not members:
                    del self._registry_groups[group]
        if entity.kind == "registry":
            record = getattr(entity, "record_key")
            holders = self._registry_records.get(record)
            if holders is not None:
                holders.pop(id(entity), None)
                if not holders:
                    del self._registry_records[record]
        registry = self._entities[entity.kind]
        if registry.get(entity.key) is entity:
            del registry[entity.key]
        for ref in entity._references:
            for target in self._targets(entity, ref):
                referrers = self._referrers.get((ref.kind, target))
                if referrers is not None:
                    referrers.pop((id(entity), ref.field), None)
                    if not referrers:
                        del self._referrers[(ref.kind, target)]
        for index, alias, unique in _aliases(entity, {}):
            if "@" in index or not unique:
                holders = self._space_holders[index].get(alias)
                if holders is not None:
                    holders.pop(id(entity), None)
                    if not holders:
                        del self._space_holders[index][alias]
            elif self._aliases[index].get(alias) is entity:
                del self._aliases[index][alias]
        if isinstance(entity, Exam):
            for claimant in entity.asserted_patient_ids:
                self._claimants[claimant].pop(id(entity), None)
        patient_id = entity._scope_patient_id()
        if patient_id is not None and patient_id in self._scoped:
            scoped = self._scoped[patient_id]
            scoped.pop(id(entity), None)
            if not scoped:
                del self._scoped[patient_id]

    def _patient_scoped(self, patient_id: Hashable) -> List[MutableEntity]:
        """Entities a patient reaches by identity or claim, from the incremental indexes.

        Registry entries, procedures and pathology that name the patient in
        their own identity, then exams that claim the patient, each in
        registration order. ``_index``/``_unindex`` keep both indexes current.
        """

        scoped = self._scoped.get(patient_id, {}).values()  # type: ignore[call-overload]
        ordered: List[MutableEntity] = [entity for kind in ("registry", "procedure", "pathology")
                                        for entity in scoped if entity.kind == kind]
        ordered.extend(self._claimants.get(patient_id, {}).values())  # type: ignore[call-overload]
        return ordered

    def _scoped_to(self, patient_id: str, kind: str) -> Tuple[Any, ...]:
        """Entities of ``kind`` that name ``patient_id`` in their own identity."""

        return tuple(entity for entity in self._scoped.get(patient_id, {}).values() if entity.kind == kind)

    def _check_available(self, planned: Dict[int, Tuple[MutableEntity, Dict[str, Any]]]) -> None:
        """Reject planned keys or unique aliases that another entity holds."""

        claimed: Dict[Tuple[str, Hashable], MutableEntity] = {}
        for entity, overrides in planned.values():
            address = (entity.kind, entity._key_with(overrides))
            try:
                occupant = self._entities[entity.kind].get(address[1])
            except TypeError as exc:
                raise ValueError(f"Key must be hashable: {address!r}") from exc
            if occupant is not None and occupant is not entity and id(occupant) not in planned:
                raise ValueError(f"Distinct objects cannot share key {address!r}")
            if claimed.setdefault(address, entity) is not entity:
                raise ValueError(f"Distinct objects cannot share key {address!r}")
            for index, alias, unique in _aliases(entity, overrides):
                if not unique:
                    continue
                holder = self._aliases[index].get(alias)
                if holder is not None and holder is not entity and id(holder) not in planned:
                    raise ValueError(f"Source {index} collision: {alias!r}")
                if claimed.setdefault((index, alias), entity) is not entity:
                    raise ValueError(f"Source {index} collision: {alias!r}")

    def _add(self, entities: Iterable[MutableEntity]) -> None:
        additions = list(entities)
        for entity in additions:
            if self._primary_space in entity._space_ids:
                raise ValueError(f"{entity.kind} {entity.key!r} holds secondary identifiers in this "
                                 f"graph's primary space {self._primary_space!r}")
        self._check_available({id(entity): (entity, {}) for entity in additions})
        # Context marks are id()s; a newly added object must not inherit the
        # mark of a departed object whose id it reuses.
        self._context.difference_update(id(entity) for entity in additions)
        for entity in additions:
            self._index(entity)

    def empty_like(self) -> DatasetGraph:
        """Return a new empty graph with this graph's configuration.

        Use it for a derived graph, for example a fallback when ``partition``
        returns ``{}``, or a fresh graph to ``register`` copied entities in.
        Listing the constructor keywords by hand would miss configuration
        added later. The new graph shares no entities, issues or unresolved
        records with this one.

        Copied: ``source_scope``, ``primary_space``, the PHI label
        (``contains_phi`` stays True when this graph read original-space
        columns or keyed by them), the names of the columns loads classified
        per identity space (so ``without_space`` still drops them), and the
        load counter that orders source-value provenance, so later loads into
        the new graph sort after this graph's values.

        Returns
        -------
        DatasetGraph
            An empty graph; this graph is not changed.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph
        >>> graph = DatasetGraph(source_scope="site-a", primary_space="orig")
        >>> empty = graph.empty_like()
        >>> empty.source_scope, empty.primary_space, len(empty.exams)
        ('site-a', 'orig', 0)
        """

        output = DatasetGraph(source_scope=self.source_scope, primary_space=self._primary_space)
        output._read_phi = self._read_phi
        output._phi_keys = self._phi_keys
        output._space_columns = {space: set(names) for space, names in self._space_columns.items()}
        output._loads = self._loads
        return output

    def _require_member(self, entity: MutableEntity) -> None:
        if getattr(entity, "graph", None) is not self:
            raise ValueError("Entity does not belong to this graph")

    # -- membership ----------------------------------------------------------

    def register(self, entity: _EntityT) -> _EntityT:
        """Add an entity, moving it and everything it contains from another graph.

        Parameters
        ----------
        entity : MutableEntity
            Any of the eight entity types; subclasses are preserved.

        Returns
        -------
        MutableEntity
            The same object, now owned by this graph.

        Raises
        ------
        ValueError
            An entity to be added has a key or source SOP UID already held by
            a different object here. Nothing moves in that case.

        Notes
        -----
        Moving follows ``pop``: contained entities, and for a patient the
        registry entries, procedures and pathology its identity names, move
        with it; one that another entity outside the moved set also contains
        is copied instead of moved.
        """

        if entity.graph is self:
            return entity
        if entity.kind not in self._entities:
            raise TypeError(f"Unsupported entity: {type(entity).__name__}")
        source = entity.graph
        if source is None:
            self._add([entity])
            return entity
        members = source._members([entity])
        self._check_available({marker: (member, {}) for marker, member in members.items()})
        self._add(source._extract(entity))
        return entity

    def pop(self, entity: _EntityT) -> _EntityT:
        """Remove an entity and everything it contains into a new graph.

        Contained entities move with it and keep their Python identity; a
        patient also takes the registry entries, procedures and pathology that
        name it, even when no exam reaches them. A contained entity that is
        also contained by something staying here, such as a procedure attached
        to findings of two exams, stays here and is deep-copied into the new
        graph. Keys that point back into this graph stay as unresolved
        references in the new one.

        Returns
        -------
        MutableEntity
            The same object; ``entity.graph`` is the new DatasetGraph.

        Raises
        ------
        ValueError
            ``entity`` belongs to another graph, or a shared entity cannot be
            deep-copied.
        """

        self._require_member(entity)
        extracted = self._extract(entity)
        self.empty_like()._add(extracted)
        return entity

    def _extract(self, entity: MutableEntity) -> List[MutableEntity]:
        """Unindex ``entity`` and its exclusive descendants; copy shared ones."""

        members = list(self._members([entity]).values())
        member_ids = {id(member) for member in members}
        copied: Set[int] = set()
        for member in members[1:]:
            if id(member) not in copied and any(id(parent) not in member_ids for parent in self.parents(member)):
                copied.add(id(member))
                copied.update(id(item) for item in self.descendants(member))
        memo: Dict[int, Any] = {}
        try:
            clones = [deepcopy(member, memo) for member in members if id(member) in copied]
        except Exception as exc:
            raise ValueError("Shared state cannot be independently copied; provide __deepcopy__") from exc
        moving = [member for member in members if id(member) not in copied]
        for member in moving:
            self._unindex(member)
            self._context.discard(id(member))
            object.__setattr__(member, "_graph", None)
        return moving + clones

    def _members(self, roots: Iterable[MutableEntity]) -> Dict[int, MutableEntity]:
        """Roots, their descendants and, for patients, patient-scoped entities.

        Returns a mapping of ``id()`` to entity in first-reached order, roots
        first. Patient scope comes from the incremental indexes, so this costs
        the size of what it returns, not of the graph.
        """

        members: Dict[int, MutableEntity] = {}
        for root in roots:
            for item in (root, *self.descendants(root)):
                members.setdefault(id(item), item)
        patients = [item for item in members.values() if item.kind == "patient"]
        for patient in patients:
            for entity in self._patient_scoped(patient.key):
                for item in (entity, *self.descendants(entity)):
                    members.setdefault(id(item), item)
        return members

    def remove(self, entity: MutableEntity) -> None:
        """Drop one entity from the graph without touching what it contains.

        Entities that stored its key keep it as an unresolved reference.
        """

        self._require_member(entity)
        self._unindex(entity)
        self._context.discard(id(entity))
        object.__setattr__(entity, "_graph", None)

    # -- relationships ---------------------------------------------------------

    @staticmethod
    def _link(parent: MutableEntity, child: MutableEntity) -> Tuple[MutableEntity, Reference]:
        for ref in child._references:
            if ref.role == "parent" and ref.kind == parent.kind:
                return child, ref
        for ref in parent._references:
            if ref.role == "child" and ref.kind == child.kind:
                return parent, ref
        raise TypeError(f"Unsupported containment relationship: {parent.kind} -> {child.kind}")

    def attach(self, parent: MutableEntity, child: _EntityT) -> _EntityT:
        """Make ``parent`` contain ``child``, registering or moving both as needed.

        The child's reference to the parent is set (or added, for a set of
        references). Supported pairs: patient/exam, exam/finding, exam/image,
        exam/procedure, exam/pathology, exam/registry entry, finding/procedure,
        finding/pathology, procedure/pathology and image/ROI.

        Raises
        ------
        TypeError
            The pair is not a supported containment.
        ValueError
            The child already references a different parent in a single-valued
            field, such as a finding with another accession.
        """

        holder, ref = self._link(parent, child)
        target = child.key if holder is parent else parent.key
        if not ref.many:
            current = getattr(holder, ref.field)
            if current is not None and current != target:
                raise ValueError(f"{holder.kind} {ref.field} must match {parent.kind if holder is child else child.kind}")
        self.register(parent)
        self.register(child)
        if parent.kind == "patient" and child.kind == "exam":
            # A patient contains an exam through a source claim (D1): add the
            # claim and reconcile, so a contested exam stays unowned rather than
            # being silently taken over. assign_patient chooses explicitly.
            exam = cast("Exam", child)
            self.set_patient_claims(exam, {*exam.asserted_patient_ids, cast(str, parent.key)})
            return child
        if ref.many:
            self._apply_update(holder, {ref.field: {*getattr(holder, ref.field), target}})
        elif getattr(holder, ref.field) is None:
            self._apply_update(holder, {ref.field: target})
        return child

    def detach(self, parent: MutableEntity, child: _EntityT) -> _EntityT:
        """Remove the containment of ``child`` by ``parent``; both stay registered.

        Detaching a registry entry reached through a group pointer replaces
        that pointer with exact references to the other currently registered
        group members. Future entries of the group no longer join that exam.

        Raises
        ------
        ValueError
            An endpoint belongs elsewhere, or the reference is part of the
            child's key (a finding's accession, an ROI's image); pop the child
            or rekey it instead.
        TypeError
            The pair is not a supported containment.
        """

        self._require_member(parent)
        self._require_member(child)
        holder, ref = self._link(parent, child)
        target = child.key if holder is parent else parent.key
        if parent.kind == "patient" and child.kind == "exam":
            exam = cast("Exam", child)
            patient_id = cast(str, parent.key)
            if patient_id not in exam.asserted_patient_ids and exam.patient_id != patient_id:
                raise ValueError("exam does not belong to this patient")
            claims = set(exam.asserted_patient_ids) - {patient_id}
            owner = next(iter(claims)) if len(claims) == 1 else None
            if exam.owner_explicit and exam.patient_id not in (None, patient_id):
                owner = exam.patient_id
            explicit = exam.owner_explicit and owner is not None
            self.update(exam, asserted_patient_ids=claims, patient_id=owner, _owner_explicit=explicit)
            return child
        if ref.many:
            group = getattr(child, "group", None) if child.kind == "registry" else None
            if group is not None and holder is parent and group in getattr(parent, "registry_group_references", ()):
                # The pointer reaches the whole group: keep the other members exactly.
                members = self._resolve_reference("registry_group", group)
                self._apply_update(parent, {
                    "registry_group_references": set(getattr(parent, "registry_group_references")) - {group},
                    "registry_references": {*getattr(parent, "registry_references"),
                                            *(item.key for item in members if item is not child)} - {target},
                })
                return child
            targets = set(getattr(holder, ref.field))
            self._apply_update(holder, {ref.field: targets - {target}})
        elif ref.field in holder.__key_fields__:
            raise ValueError(f"{holder.kind}.{ref.field} is part of its key; pop or rekey it instead")
        elif getattr(holder, ref.field) == target:
            self._apply_update(holder, {ref.field: None})
        return child

    def set_patient_claims(self, exam: Exam, patient_ids: Iterable[str]) -> None:
        """Replace an exam's source patient claims and reconcile its owner.

        This replaces every claim, whichever table supplied it; ``load_embed``
        refresh replaces only the claims of the tables it loads. Ownership
        chosen with ``assign_patient`` persists.
        """

        self._require_member(exam)
        claims = set(patient_ids)
        changes: Dict[str, Any] = {"asserted_patient_ids": claims, "_owner_explicit": exam.owner_explicit}
        if not exam.owner_explicit:
            changes["patient_id"] = next(iter(claims)) if len(claims) == 1 else None
        self.update(exam, **changes)

    def assign_patient(self, exam: Exam, patient_id: Optional[str]) -> None:
        """Choose an exam's owning patient explicitly, or None for no owner.

        The choice persists across reloads and does not change the source
        claims in ``asserted_patient_ids``. The patient need not exist yet.
        """

        self._require_member(exam)
        self.update(exam, patient_id=patient_id, _owner_explicit=True)

    def set_linked_accessions(self, exam: Exam, accessions: Iterable[str], *, merge: bool = False) -> None:
        """Replace (or with ``merge=True``, extend) the accessions ``exam`` links to.

        Linked exams belong to the same imaging episode, never prior or
        follow-up exams. Links are symmetric when read; targets are never
        deleted and missing targets resolve when registered.
        """

        values = set(accessions) | (set(exam.linked_accessions) if merge else set())
        self.update(exam, linked_accessions=values)

    def set_registry_assignments(
        self, exam: Exam, keys: Iterable[Tuple[str, str]], *, merge: bool = False,
    ) -> None:
        """Replace or extend an exam's registry group pointers.

        Parameters
        ----------
        exam : Exam
            Registered exam whose group pointers are changed in place.
        keys : iterable of (str, str)
            Registry group pointers ``(patient_id, registry_id)``.
        merge : bool, optional
            Default False replaces the set; True unions it with stored pointers.

        Returns
        -------
        None
            The exam is updated in place; the input iterable is consumed once.

        Raises
        ------
        ValueError
            The exam is not registered here or a reference has invalid identifiers.

        Notes
        -----
        Each pointer reaches every entry of that patient whose ``registry_id``
        matches, including entries registered later; assign one entry
        exactly with ``attach``. Entries are never deleted and missing ones
        resolve when registered.
        """

        values = set(keys) | (set(exam.registry_group_references) if merge else set())
        self.update(exam, registry_group_references=values)

    # -- mutation ------------------------------------------------------------

    def update(self, entity: _EntityT, *, allow_new: bool = False, **values: Any) -> _EntityT:
        """Change fields of a registered entity in place, keeping indexes coherent.

        Parameters
        ----------
        entity : MutableEntity
            Entity owned by this graph.
        allow_new : bool, optional
            Default False rejects names the entity does not have (a typo
            raises instead of adding an attribute). True adds consumer
            attributes.
        **values
            Field names, including existing consumer attributes, to new values.

        Returns
        -------
        MutableEntity
            The same object.

        Raises
        ------
        ValueError
            ``entity`` belongs elsewhere, a name is unknown and ``allow_new``
            is False, or a new key or original-image source SOP UID is held by
            another entity. Nothing changes in any of these cases.

        Notes
        -----
        A key change is propagated: every entity that stored the old key now
        stores the new one, and entities whose own key includes it (a finding
        under a rekeyed exam) are rekeyed too, after checking all of them for
        collisions. No quality validation runs.
        """

        self._require_member(entity)
        entity._check_update_names(values, allow_new)
        return self._apply_update(entity, values)

    def _apply_update(self, entity: _EntityT, values: Dict[str, Any]) -> _EntityT:
        """Apply checked or internal field changes; see ``update``."""

        prepared = entity._prepare_update({name: entity._coerce(name, value) for name, value in values.items()})
        if not entity._indexed_fields().intersection(prepared):
            for name, value in prepared.items():
                object.__setattr__(entity, name, value)
            return entity
        plan = self._plan(entity, prepared)
        try:
            self._check_available(plan)
        except ValueError as exc:
            # The collision may be in a cascaded child; name what the caller changed.
            raise ValueError(f"Changing {entity.kind} {entity.key!r} ({', '.join(sorted(prepared))}) "
                             f"would collide: {exc}") from exc
        for member, _ in plan.values():
            self._unindex(member)
        for member, changes in plan.values():
            for name, value in changes.items():
                object.__setattr__(member, name, value)
        for member, _ in plan.values():
            self._index(member)
        return entity

    def rekey(self, entity: _EntityT, **identifiers: Any) -> _EntityT:
        """Change key fields of a registered entity; see ``update``.

        Raises
        ------
        TypeError
            A name is not one of the entity's key fields.
        """

        unknown = set(identifiers).difference(entity.__key_fields__)
        if unknown:
            raise TypeError("rekey() accepts only key fields: " + ", ".join(entity.__key_fields__))
        return self.update(entity, **identifiers)

    def _plan(self, entity: MutableEntity, values: Dict[str, Any]) -> Dict[int, Tuple[MutableEntity, Dict[str, Any]]]:
        """Collect the field changes a key change implies for referring entities."""

        plan: Dict[int, Tuple[MutableEntity, Dict[str, Any]]] = {id(entity): (entity, dict(values))}
        pending = [entity]
        while pending:
            current = pending.pop()
            changes = plan[id(current)][1]
            old, new = current.key, current._key_with(changes)
            if old == new:
                continue
            for (referrer_id, field), referrer in list(self._referrers.get((current.kind, old), {}).items()):
                referrer_changes = plan.setdefault(referrer_id, (referrer, {}))[1]
                ref = self._reference(referrer, field)
                base = referrer_changes.get(field, getattr(referrer, field))
                if ref.many:
                    referrer_changes[field] = {new if item == old else item for item in base}
                else:
                    referrer_changes[field] = new if base == old else base
                    for name, value in referrer._renamed_reference(field).items():
                        referrer_changes.setdefault(name, value)
                if field in referrer.__key_fields__:
                    pending.append(referrer)
        return plan

    def replace_rois(self, image: MammogramImage, rois: Iterable[RegionOfInterest]) -> None:
        """Replace an image's complete ROI collection, including manual ROIs.

        ``rois`` is consumed once; each must carry this image's ``image_id`` and
        a distinct ``roi_key``. The old ROI objects are removed from the graph.

        Raises
        ------
        ValueError
            Keys are duplicated or belong to another image.
        """

        replacement = tuple(rois)
        keys = [roi.key for roi in replacement]
        if len(set(keys)) != len(keys) or any(roi.image_id != image.image_id for roi in replacement):
            raise ValueError("Replacement requires unique image-local ROI keys")
        for old in image.rois:
            self.remove(old)
        for roi in replacement:
            self.register(roi)

    def records(self, name: TableName, *, source_columns: SourceColumns = False,
                spaces: Optional[Iterable[Space]] = None) -> List[Dict[str, Scalar]]:
        """Return detached flat records for one grain or supplementary table.

        Parameters
        ----------
        name : TableName
            One of ``TABLE_NAMES``: patients, exams, findings, procedures,
            pathology, registry, images, rois, one of the link tables (including
            the resolved ``exam_pathology``), values,
            unresolved, unresolved_values, or issues. See ``table_schema`` and
            docs/tabular.md.
        source_columns : bool or iterable of str, optional, keyword-only
            Raw source columns to append to an entity grain table, as
            ``src.<column>`` after the typed columns. Default False adds none.
            True adds every source column the projected entities hold, in
            first-loaded order; a collection of source column names (such as
            ``["PixelSpacing", "KVP"]``) adds exactly those, in that order,
            null where an entity holds none. Cells are the raw values as
            ``entity.source_values.to_dict`` gives them: unparsed, with dates
            as ISO text; a column in conflict is the JSON text
            ``{"conflict": [candidate, ...]}`` and any other non-scalar value
            its JSON text. Their type is ``scalar``. The extra columns depend
            on what was loaded, so they are not part of ``table_schema``.
        spaces : iterable of {"anon", "orig"}, optional, keyword-only
            Identity spaces whose identifier columns ``source_columns`` may
            include, as in ``SourceValues.to_dict``. Default None: the
            primary space plus ``"anon"``. Columns that are not identifiers
            are always included. Only valid with ``source_columns``.

        Returns
        -------
        list of dict
            Fresh scalar rows sorted by schema key, one per entity for grain
            tables. Codes are strings with companion meanings; dates are naive
            UTC datetimes. Missing or unreadable dates are None; an unreadable
            one was reported at load as ``value_parse``. Metadata and consumer
            attributes are excluded. No pandas import, mutation, file IO, or
            row limit.

        Raises
        ------
        ValueError
            Unknown table name; the message lists ``TABLE_NAMES``. Also when
            ``source_columns`` names a table that is not an entity grain, or
            ``spaces`` is passed without ``source_columns`` or names an
            unknown space.
        TypeError
            A custom semantic identity or value cannot be serialized. Supported
            keys are scalars, dates, enums, Code, dataclasses and nested tuples.
            Also when ``source_columns`` or ``spaces`` is a bare string.

        Notes
        -----
        Projection uses linear storage and traversal plus key sorting. Each
        invocation reads current graph state. Use ``tables`` to build all
        DataFrames from one snapshot. Supplementary values use JSON Pointer
        field paths; links retain supplied targets even when absent.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2020-01-02"}]).graph
        >>> graph.records("exams")[0]["exam_date"].year
        2020
        >>> graph.records("exams", source_columns=["studydate_anon"])[0]["src.studydate_anon"]
        '2020-01-02'
        """

        from embed_data_graph.core.tabular import project, source_request, table_schema
        table_schema(name)
        request = source_request((name,), source_columns, spaces, strict=True)
        return project(self, (name,), None, request, spaces)[name]

    def table_schema(self, name: TableName) -> TableSchema:
        """Return the ordered columns, logical types and unique key of a table.

        Parameters
        ----------
        name : TableName
            Same table names as ``records``; schemas also describe empty tables.

        Returns
        -------
        TableSchema
            Immutable description, independent of this graph's contents.

        Raises
        ------
        ValueError
            Unknown table name.
        """

        from embed_data_graph.core.tabular import table_schema
        return table_schema(name)

    def table(self, name: TableName, *, source_columns: SourceColumns = False,
              spaces: Optional[Iterable[Space]] = None) -> DataFrame:
        """Return one detached pandas DataFrame with a fresh RangeIndex.

        Parameters
        ----------
        name : TableName
            Table accepted by ``records``.
        source_columns, spaces : optional, keyword-only
            As in ``records``: append raw ``src.<column>`` columns (object
            dtype) to an entity grain table.

        Returns
        -------
        pandas.DataFrame
            Nullable typed columns in schema order, then any ``src.`` columns.
            Dates use datetime64[ns]. Editing the frame does not edit the
            graph; semantics match records.

        Raises
        ------
        ImportError
            Optional pandas is not installed; install ``embed-data-graph[pandas]``
            or use ``records``. Raised before any projection work.
        ValueError, TypeError
            Same invalid table, key and ``source_columns`` conditions as ``records``.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> graph = load_embed(images=[{"acc_anon": "A", "SOPInstanceUID_anon": "1.2", "anon_dicom_path": "/d/c/P/S/SE/1.2.dcm",
        ...                             "KVP": "29"}]).graph
        >>> graph.table("images", source_columns=["KVP"])["src.KVP"].tolist()
        ['29']
        """

        from embed_data_graph.core.tabular import frames
        return frames(self, (name,), source_columns=source_columns, spaces=spaces, strict=True)[name]

    def tables(self, names: Optional[Iterable[TableName]] = None, *, source_columns: SourceColumns = False,
               spaces: Optional[Iterable[Space]] = None) -> Dict[str, DataFrame]:
        """Return several tables from one snapshot of the graph.

        Parameters
        ----------
        names : iterable of TableName, optional
            Tables to build, in the order the result should have. Default None
            builds every table in ``TABLE_NAMES`` order. Duplicates are
            ignored. Requesting several tables here is faster than calling
            ``table`` once per name, because the graph is traversed once.
        source_columns, spaces : optional, keyword-only
            As in ``records``, applied to each requested entity grain table;
            the other tables are unchanged.

        Returns
        -------
        dict of str to pandas.DataFrame
            Fresh frames; same schemas and contracts as ``table``, and equal
            to what ``table(name)`` returns for the same graph state. Sorted
            by each table's key; no aggregation.

        Raises
        ------
        ImportError
            Optional pandas is not installed; install ``embed-data-graph[pandas]``
            or use ``records``. Raised before any projection work.
        ValueError
            A name is not in ``TABLE_NAMES``; the message lists them. Also
            ``spaces`` without ``source_columns``, or an unknown space.
        TypeError
            A custom semantic key or value cannot be serialized, or ``names``,
            ``source_columns`` or ``spaces`` is a single string rather than a
            collection.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph
        >>> list(DatasetGraph().tables(["exams", "patients"]))
        ['exams', 'patients']
        """

        from embed_data_graph.core.tabular import frames
        return frames(self, names, source_columns=source_columns, spaces=spaces)

    # -- selection and copies --------------------------------------------------

    @overload
    def select(self, *, level: Literal["patient"], predicate: Callable[[Patient], bool]) -> Selection[Patient]: ...
    @overload
    def select(self, *, level: Literal["exam"], predicate: Callable[[Exam], bool]) -> Selection[Exam]: ...
    @overload
    def select(self, *, level: Literal["finding"], predicate: Callable[[Finding], bool]) -> Selection[Finding]: ...
    @overload
    def select(self, *, level: Literal["procedure"], predicate: Callable[[Procedure], bool]) -> Selection[Procedure]: ...
    @overload
    def select(self, *, level: Literal["pathology"], predicate: Callable[[Pathology], bool]) -> Selection[Pathology]: ...
    @overload
    def select(
        self, *, level: Literal["registry"], predicate: Callable[[CancerRegistryEntry], bool]
    ) -> Selection[CancerRegistryEntry]: ...
    @overload
    def select(
        self, *, level: Literal["image"], predicate: Callable[[MammogramImage], bool]
    ) -> Selection[MammogramImage]: ...
    @overload
    def select(
        self, *, level: Literal["roi"], predicate: Callable[[RegionOfInterest], bool]
    ) -> Selection[RegionOfInterest]: ...

    def select(self, *, level: Level, predicate: Callable[[Any], bool]) -> Selection[Any]:
        """Return a non-owning Selection of live entities at one level.

        ``predicate`` is called once per entity in registration order; truthy
        results are included. Later changes do not re-run it.

        Raises
        ------
        ValueError
            Unknown level.
        """

        from embed_data_graph.core.selection import Selection

        if level not in self._entities:
            raise ValueError(f"Unknown selection level {level!r}; valid levels: {', '.join(KINDS)}")
        return Selection(self, level, tuple(obj for obj in self._values(level) if predicate(obj)))

    @overload
    def partition(self, *, level: Literal["patient"], key: Callable[[Patient], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["exam"], key: Callable[[Exam], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["finding"], key: Callable[[Finding], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["procedure"], key: Callable[[Procedure], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["pathology"], key: Callable[[Pathology], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(
        self, *, level: Literal["registry"], key: Callable[[CancerRegistryEntry], Any]
    ) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["image"], key: Callable[[MammogramImage], Any]) -> Dict[Any, DatasetGraph]: ...
    @overload
    def partition(self, *, level: Literal["roi"], key: Callable[[RegionOfInterest], Any]) -> Dict[Any, DatasetGraph]: ...

    def partition(self, *, level: Level, key: Callable[[Any], Any]) -> Dict[Any, DatasetGraph]:
        """Split entities of one level into independent graphs by a group key.

        Parameters
        ----------
        level : str
            Registry kind to group.
        key : callable
            Returns a hashable group key, or a list/set/frozenset of keys to place
            the entity in several groups; an empty list omits it. A tuple is one
            key.

        Returns
        -------
        dict of hashable to DatasetGraph
            One graph per group, in first-seen order. Each holds deep copies of
            the grouped entities, everything they contain, and their ancestors
            as context (``graph.is_context(entity)`` is True for those). A
            grouped patient also brings the registry entries, procedures and
            pathology that name it, even when no exam reaches them. Copies keep
            their stored keys, so a relationship to an entity outside the group
            remains an unresolved reference; a link that only an exam outside
            the group records is added to the copied exam's
            ``linked_accessions`` so it stays visible the same way.

        Raises
        ------
        ValueError
            Unknown level, or consumer state that cannot be deep-copied.
        TypeError
            A group key is not hashable.
        """

        if level not in self._entities:
            raise ValueError(f"Unknown partition level {level!r}; valid levels: {', '.join(KINDS)}")
        groups: Dict[Any, List[MutableEntity]] = {}
        for obj in self._values(level):
            result = key(obj)
            for group in result if isinstance(result, (list, set, frozenset)) else (result,):
                groups.setdefault(group, []).append(obj)
        records = self._record_index()
        return {group: self._copy(selected, records) for group, selected in groups.items()}

    def _replace_unresolved(
        self, address: Hashable, records: Iterable[Any], *, merge: bool, append: bool = True,
        extra: Optional[Callable[[Any], Mapping[str, Any]]] = None,
    ) -> Tuple[Tuple[Any, ...], Tuple[Any, ...]]:
        """Replace the unresolved records stored at ``address``; the one writer of the store.

        Every entry has one shape, ``{"record", "reason", "kind", **extra(record)}``,
        where ``kind`` is the record's own ``kind`` (falling back to the
        address's first part). Refresh replaces the address's records and
        removes the address when none remain. Merge leaves the address alone
        when no records arrive; otherwise it appends to the stored records
        (``append=True``) or replaces them (``append=False``, for snapshots
        whose rows have no identity to merge by).

        Returns
        -------
        (previous, current) : tuple of tuples of records
            The records stored before and after, for mirroring onto entities.
        """

        incoming = list(records)
        previous = tuple(entry["record"] for entry in self.unresolved_records.get(address, ()))
        if merge and not incoming:
            return previous, previous
        if merge and append:
            entries = [*self.unresolved_records.get(address, ())]
        else:
            entries = []
        for record in incoming:
            kind = getattr(record, "kind", None) or (address[0] if isinstance(address, tuple) else None)
            entry: Dict[str, Any] = {"record": record, "reason": getattr(record, "reason", None), "kind": kind}
            if extra is not None:
                entry.update(extra(record))
            entries.append(entry)
        if entries:
            self.unresolved_records[address] = entries
        else:
            self.unresolved_records.pop(address, None)
        return previous, tuple(entry["record"] for entry in entries)

    def _unresolved_for(
        self, entities: Iterable[MutableEntity], records: Optional[Dict[Any, List[Tuple[int, Any]]]] = None,
    ) -> Dict[Any, Any]:
        """Unresolved records addressed to any of ``entities``, in source order (not copied)."""

        index = self._record_index() if records is None else records
        matched = {entry for item in entities for entry in index.get((item.kind, item.key), ())}
        return {address: self.unresolved_records[address] for _, address in sorted(matched, key=lambda entry: entry[0])}

    def _issues_for(self, entities: Iterable[MutableEntity], unresolved: Mapping[Any, Any]) -> Tuple[Issue, ...]:
        """Load issues about any of ``entities`` or about one of the ``unresolved`` addresses."""

        subjects = {(item.kind, item.key) for item in entities}
        return tuple(issue for issue in self.load_issues
                     if issue.subject in subjects or issue.context.get("unresolved_address") in unresolved)

    def _record_index(self) -> Dict[Any, List[Tuple[int, Any]]]:
        """Unresolved-record addresses by each entity address they name."""

        index: Dict[Any, List[Tuple[int, Any]]] = defaultdict(list)
        for position, (address, entries) in enumerate(self.unresolved_records.items()):
            targets = {part for part in address if isinstance(part, tuple)} if isinstance(address, tuple) else set()
            for entry in entries:
                record = entry.get("record")
                accession = getattr(record, "accession_number", None)
                if accession is not None:
                    targets.add(("exam", accession))
            for target in targets:
                index[target].append((position, address))
        return index

    def _copy(
        self,
        selected: List[MutableEntity],
        records: Optional[Dict[Any, List[Tuple[int, Any]]]] = None,
    ) -> DatasetGraph:
        members = self._members(selected)
        context: Dict[int, MutableEntity] = {}
        for obj in selected:
            for item in self.ancestors(obj):
                if id(item) not in members:
                    context.setdefault(id(item), item)
        memo: Dict[int, Any] = {}
        try:
            copies = {marker: deepcopy(item, memo) for marker, item in {**members, **context}.items()}
        except Exception as exc:
            raise ValueError("Consumer state cannot be independently copied; provide a __deepcopy__ hook") from exc
        for marker, item in {**members, **context}.items():
            if item.kind == "exam":
                # Links read symmetrically; keep one recorded only outside the copy.
                inbound = {
                    referrer.key
                    for referrer in self._referring(item, "association", "linked_accessions")
                    if id(referrer) not in members and id(referrer) not in context
                }
                if inbound:
                    copy = copies[marker]
                    copy.update(linked_accessions={*getattr(copy, "linked_accessions"), *inbound})
        output = self.empty_like()
        output._add(copies.values())
        output._context = {id(copies[marker]) for marker in context}
        included = [*members.values(), *context.values()]
        unresolved = self._unresolved_for(included, records)
        for address, entries in unresolved.items():
            output.unresolved_records[deepcopy(address)] = deepcopy(entries)
        output.load_issues = self._issues_for(included, unresolved)
        return output

    def is_context(self, entity: MutableEntity) -> bool:
        """True when ``entity`` was copied into this partition only as an ancestor.

        The mark records how the entity entered the partition: the partition
        holds it but not necessarily everything it contains in the source
        graph. Later loads into the partition do not change it. It ends when
        the entity is removed or moved out, and an entity added later is never
        context.
        """

        return id(entity) in self._context

    def partition_by_validation(
        self,
        *,
        level: Level,
        validator: Optional[Callable[[Any], ValidationResult]] = None,
    ) -> Tuple[DatasetGraph, DatasetGraph]:
        """Partition into ``(valid, invalid)`` graphs using ``validate`` by default.

        Parameters
        ----------
        level : {"patient", "exam", "finding", "procedure", "pathology", "registry", "image", "roi"}
            Kind of entity each graph is split by; its ancestors come along as
            context, as in ``partition``.
        validator : callable or None, optional
            Function returning a ``ValidationResult`` for one entity. Default
            None uses ``validate``.

        Returns
        -------
        tuple of DatasetGraph
            ``(valid, invalid)``. Either may be empty. Both keep this graph's
            ``source_scope``, so later loads into them label sources the same
            way. Copy rules match ``partition``.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> graph = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "2999-01-01"}]).graph
        >>> valid, invalid = graph.partition_by_validation(level="exam")
        >>> len(valid.exams), len(invalid.exams), valid.source_scope == graph.source_scope
        (0, 1, True)
        """

        from embed_data_graph.core.validation import validate

        check = validator or validate
        parts = self.partition(level=level, key=lambda obj: check(obj).valid)
        valid = parts.get(True) or self.empty_like()
        invalid = parts.get(False) or self.empty_like()
        return valid, invalid

    def to_dict(self, *, source: bool = False, spaces: Optional[Iterable[Space]] = None) -> Dict[str, Any]:
        """Return ``{kind: [entity.to_dict(), ...]}`` in registration order.

        Relationships appear as stored keys. This is an export, not a round trip.

        Parameters
        ----------
        source : bool, optional, keyword-only
            Forwarded to every ``entity.to_dict``: also export each entity's
            raw ``"source_values"``. Default False.
        spaces : iterable of {"anon", "orig"}, optional, keyword-only
            Forwarded with ``source``: identity spaces of the raw identifier
            columns. Default None: the primary space plus ``"anon"``.

        Raises
        ------
        ValueError, TypeError
            As ``entity.to_dict``: ``spaces`` without ``source=True``, a bare
            string, or an unknown space.
        """

        if spaces is not None and not source:
            raise ValueError("spaces= selects the identity spaces of the source values; pass source=True too")
        return {kind: [entity.to_dict(source=source, spaces=spaces) for entity in self._entities[kind].values()]
                for kind in KINDS}


def _about_space(issue: Issue, space: str) -> bool:
    """True when an issue reports on identifiers of ``space`` (dropped with it)."""

    context = issue.context
    field = context.get("field")
    return (context.get("space") == space or context.get("partner_space") == space
            or (isinstance(field, str) and field.startswith(f"ids.{space}.")))


def _without_columns(value: Any, names: FrozenSet[str]) -> Any:
    """``value`` with every mapping key in ``names`` removed, at any depth."""

    if isinstance(value, Mapping):
        return {key: _without_columns(item, names) for key, item in value.items() if key not in names}
    if isinstance(value, (list, tuple)):
        return type(value)(_without_columns(item, names) for item in value)
    return value


def _drop_columns_in_place(holder: Any, names: FrozenSet[str]) -> None:
    """Remove ``names`` from a row snapshot dict, and from its ``payload``/``record``."""

    if isinstance(holder, dict):
        for name in names & holder.keys():
            del holder[name]
        for key in ("payload", "record"):
            if key in holder:
                _drop_columns_in_place(holder[key], names)
    elif isinstance(getattr(holder, "payload", None), dict):
        _drop_columns_in_place(holder.payload, names)


def _unique(items: Iterable[Any]) -> List[Any]:
    seen: Set[int] = set()
    result = []
    for item in items:
        if id(item) not in seen:
            seen.add(id(item))
            result.append(item)
    return result


def _aliases(entity: MutableEntity, overrides: Dict[str, Any]) -> Tuple[Tuple[str, Hashable, bool], ...]:
    return tuple(entity._source_aliases(overrides))


def _ensure_graph(entity: MutableEntity) -> DatasetGraph:
    """Return the entity's graph, first registering it in a new one if needed."""

    graph = entity.graph
    if graph is None:
        graph = DatasetGraph()
        graph.register(entity)
    return graph
