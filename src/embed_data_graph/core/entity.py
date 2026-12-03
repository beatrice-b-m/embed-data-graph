"""Base class for the eight graph entities and value serialization helpers.

An entity stores its own fields plus the *keys* of related entities, for
example ``Finding.accession_number`` or ``Procedure.finding_references``.
Relationships are never stored as object pointers: a :class:`DatasetGraph`
resolves keys into live objects through its indexes. Related entities may
therefore arrive in any order, and a key whose target is missing is simply an
unresolved reference until that target is registered.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from types import MappingProxyType
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Dict,
    FrozenSet,
    Hashable,
    Iterable,
    Mapping,
    Optional,
    Tuple,
    TypeVar,
)

from embed_data_graph.core.identity import SPACES, Space, SpaceIds
from embed_data_graph.core.source import is_null_scalar

if TYPE_CHECKING:
    from embed_data_graph.core.source_store import Segment, SourceValues
    from embed_data_graph.core.graph import DatasetGraph


_EntitySelf = TypeVar("_EntitySelf", bound="MutableEntity")


@dataclass(frozen=True)
class Reference:
    """Declares a field that holds the key of another entity.

    Attributes
    ----------
    field : str
        Attribute holding one key, or a set of keys when ``many`` is True.
    kind : str
        Registry kind of the referenced entity.
    role : {"parent", "child", "association"}
        ``parent``: the referenced entity contains this one (a finding's exam).
        ``child``: this entity contains the referenced one (an exam's registry
        entries). ``association``: neither contains the other (linked exams).
    many : bool
        Whether the field is a set of keys.
    """

    field: str
    kind: str
    role: str = "parent"
    many: bool = False


class MutableEntity:
    """Base class for Patient, Exam, Finding, Procedure, Pathology,
    CancerRegistryEntry, MammogramImage and RegionOfInterest.

    An entity belongs to at most one graph (``entity.graph``). Assigning or
    updating a key, reference or source-alias field of a registered entity goes
    through the graph, which keeps its indexes and every dependent key coherent;
    other attributes, including consumer-defined ones, are plain attributes.
    An entity without a graph has no relationships.

    Subclasses set ``kind``, ``__key_fields__`` and ``_references``.
    """

    kind: ClassVar[str] = ""
    """Registry kind, such as ``"exam"``."""
    __key_fields__: ClassVar[Tuple[str, ...]] = ()
    _references: ClassVar[Tuple[Reference, ...]] = ()
    _alias_fields: ClassVar[FrozenSet[str]] = frozenset()
    _space_ids: Mapping[Space, SpaceIds] = MappingProxyType({})
    # Identifiers in non-primary spaces, written by the loader through the graph.

    def __init__(self) -> None:
        object.__setattr__(self, "_graph", None)

    _source_segments: Tuple["Segment", ...] = ()
    # Raw source values, one Segment per (table, release); written by the loader.

    @property
    def source_values(self) -> "SourceValues":
        """Every source column loaded onto this entity, raw and with provenance.

        A read-only mapping from source column name to ``SourceValue``. Empty
        for an entity that was built directly rather than loaded. Typed
        attributes (``exam.exam_date`` and so on) are parsed from these values
        at load; editing a typed attribute does not change them. Carried by
        pickle, ``copy.deepcopy``, ``partition`` and ``pop``.

        Examples
        --------
        >>> from embed_data_graph import Exam
        >>> len(Exam("A1").source_values)
        0
        """

        from embed_data_graph.core.source_store import SourceValues
        graph = self.graph
        return SourceValues(self._source_segments, primary_space=None if graph is None else graph.primary_space)

    @property
    def ids(self) -> Mapping[Space, SpaceIds]:
        """Read-only ``{space: SpaceIds}``: this entity's identifiers per identity space.

        The graph's primary space comes first and is derived from the
        entity's own fields (``patient_id``, ``accession_number``, an image's
        SOP UID and paths). Another space appears only when a load paired
        this entity's identifiers across spaces (``load_embed(spaces=...)``);
        findings take their exam's, and procedures, pathology and registry
        entries their patient's. An entity without a graph has no primary
        space, so it lists only identifiers stored in other spaces.

        Returns
        -------
        mapping of str to SpaceIds
            A new read-only mapping, primary space first.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> graph = load_embed(patients=[{"empi_anon": "P1"}]).graph
        >>> dict(graph.patient("P1").ids)
        {'anon': SpaceIds(space='anon', patient_id='P1', accession=None, sop_instance_uid=None, paths=frozenset(), study_instance_uid=None, series_instance_uid=None)}
        """

        graph = self.graph
        found: Dict[Space, SpaceIds] = {}
        if graph is not None:
            found[graph.primary_space] = self._primary_ids(graph.primary_space)
            for space, inherited in self._inherited_ids().items():
                found.setdefault(space, inherited)
        for space, stored in self._space_ids.items():
            found.setdefault(space, stored)
        primary = () if graph is None else (graph.primary_space,)
        order = (*primary, *(space for space in SPACES if space not in primary))
        return MappingProxyType({space: found[space] for space in order if space in found})

    def _primary_ids(self, space: Space) -> SpaceIds:
        """This entity's identifiers in the graph's primary space; kinds override."""

        return SpaceIds(space)

    def _inherited_ids(self) -> Mapping[Space, SpaceIds]:
        """Secondary identifiers derived from a parent (finding from exam); default none."""

        return {}

    # -- graph integration -------------------------------------------------

    def _source_aliases(self, overrides: Mapping[str, Any]) -> Iterable[Tuple[str, Any, bool]]:
        """Source-location aliases the graph indexes, as ``(index, alias, unique)``.

        ``overrides`` holds pending field values to evaluate instead of current
        ones. The default yields the secondary-space identifiers; images and
        ROIs add their source locations.
        """

        if not self._space_ids and "_space_ids" not in overrides:
            return ()
        return self._space_aliases(overrides)

    def _space_aliases(self, overrides: Mapping[str, Any]) -> Iterable[Tuple[str, Any, bool]]:
        """Yield the per-space indexes of stored secondary identifiers.

        Each space has its own index names (``patient@orig``, ``sop@orig``), so
        a value that happens to be equal in both spaces never collides. They
        are never unique: several entities may hold one secondary value.
        """

        stored: Mapping[Space, SpaceIds] = overrides.get("_space_ids", self._space_ids)
        for space, ids in stored.items():
            if self.kind == "patient" and ids.patient_id:
                yield f"patient@{space}", ids.patient_id, False
            elif self.kind == "exam" and ids.accession:
                yield f"exam@{space}", ids.accession, False
            elif self.kind == "image":
                if ids.sop_instance_uid:
                    yield f"sop@{space}", ids.sop_instance_uid, False
                for path in ids.paths:
                    yield f"path@{space}", path, False

    @classmethod
    def _indexed_fields(cls) -> FrozenSet[str]:
        """Fields whose change requires the graph to update its indexes."""

        return (frozenset(cls.__key_fields__) | {ref.field for ref in cls._references} | cls._alias_fields
                | {"_space_ids"})

    def __setattr__(self, name: str, value: Any) -> None:
        graph = self.__dict__.get("_graph")
        if graph is not None and name in self._indexed_fields():
            graph.update(self, **{name: value})
        else:
            self._assign(name, value)

    def _assign(self, name: str, value: Any) -> None:
        """Store a value after the subclass coercion hook; used by the graph."""

        object.__setattr__(self, name, self._coerce(name, value))

    def _coerce(self, name: str, value: Any) -> Any:
        """Normalize a value before storage; subclasses override per field."""

        return value

    def _prepare_update(self, values: Dict[str, Any]) -> Dict[str, Any]:
        """Add derived field changes to a requested update; default none."""

        return values

    def _renamed_reference(self, field: str) -> Dict[str, Any]:
        """Extra changes when a referenced entity is rekeyed; default none."""

        return {}

    def _scope_patient_id(self) -> Optional[str]:
        """Patient this entity belongs to by its own identity, when not contained.

        Registry entries, procedures and pathology name their patient in their
        key, so a patient partition or move carries them even when no exam
        reaches them. Contained kinds return None.
        """

        return None

    @property
    def graph(self) -> Optional["DatasetGraph"]:
        """The owning DatasetGraph, or None for an entity without relationships."""

        return self.__dict__.get("_graph")

    @property
    def key(self) -> Hashable:
        """Registry key: the single key field's value, or a tuple of them."""

        return self._key_with({})

    def _key_with(self, overrides: Mapping[str, Any]) -> Hashable:
        values = tuple(overrides.get(name, getattr(self, name)) for name in self.__key_fields__)
        return values[0] if len(values) == 1 else values

    def __repr__(self) -> str:
        # Keys only: never field values, source payloads or secondary identifiers.
        shown = ", ".join(f"{name}={getattr(self, name)!r}" for name in self.__key_fields__
                          if getattr(self, name) is not None)
        return f"{type(self).__name__}({shown})"

    def update(self: _EntitySelf, *, allow_new: bool = False, **values: Any) -> _EntitySelf:
        """Set fields in place and return this same object.

        Parameters
        ----------
        allow_new : bool, optional
            Default False rejects names this entity does not have, so a typo
            such as ``descripton=`` raises instead of silently adding an
            attribute. True adds consumer attributes.
        **values
            Field names to new values: declared fields, attributes the entity
            already has (including consumer attributes), or new names with
            ``allow_new=True``. A registered entity delegates to its graph,
            which rejects a key collision before changing anything and
            rewrites the keys stored by related entities. No quality
            validation runs.

        Returns
        -------
        MutableEntity
            ``self``, with its concrete type.

        Raises
        ------
        ValueError
            A name is unknown and ``allow_new`` is False, or (when registered)
            a key collision. Nothing changes in either case.
        """

        graph = self.graph
        if graph is not None:
            graph.update(self, allow_new=allow_new, **values)
        else:
            self._check_update_names(values, allow_new)
            for name, value in self._prepare_update(dict(values)).items():
                self._assign(name, value)
        return self

    def _check_update_names(self, names: Iterable[str], allow_new: bool) -> None:
        """Reject names the caller passed that this entity does not have.

        Runs on the caller's names before ``_prepare_update``, which subclasses
        override (and which may add private bookkeeping fields). Known names
        are declared fields and class attributes, attributes already set on
        the instance, and private names (leading underscore) used internally.
        """

        if allow_new:
            return
        cls = type(self)
        unknown = sorted(
            name for name in names
            if not name.startswith("_") and name not in self.__dict__ and not hasattr(cls, name)
            and not any(name in getattr(klass, "__annotations__", {}) for klass in cls.__mro__)
        )
        if unknown:
            raise ValueError(
                f"{cls.__name__} has no field {', '.join(map(repr, unknown))}; "
                "pass allow_new=True to add a consumer attribute"
            )

    def rekey(self: _EntitySelf, **identifiers: Any) -> _EntitySelf:
        """Change key fields; like ``update`` but accepts only ``__key_fields__``.

        Raises
        ------
        TypeError
            A name is not a key field.
        ValueError
            The new key is taken by another entity in the graph.
        """

        unknown = set(identifiers).difference(self.__key_fields__)
        if unknown:
            raise TypeError("rekey() accepts only key fields: " + ", ".join(self.__key_fields__))
        return self.update(**identifiers)

    def descendants(self) -> Tuple["MutableEntity", ...]:
        """Entities this one contains, directly or indirectly, once each.

        An entity without a graph has none.
        """

        graph = self.graph
        return graph.descendants(self) if graph is not None else ()

    def __deepcopy__(self, memo: Dict[int, Any]) -> "MutableEntity":
        """Copy every attribute except graph membership; the copy has no graph."""

        existing = memo.get(id(self))
        if existing is not None:
            return existing
        result = self.__class__.__new__(self.__class__)
        memo[id(self)] = result
        object.__setattr__(result, "_graph", None)
        for name, value in self.__dict__.items():
            if name != "_graph":
                object.__setattr__(result, name, copy.deepcopy(value, memo))
        return result

    # -- serialization -----------------------------------------------------

    def _to_dict_data(self) -> Dict[str, Any]:
        """Return the fields ``to_dict`` exports; subclasses override."""

        return {name: getattr(self, name) for name in self.__key_fields__}

    def to_dict(self, *, source: bool = False, spaces: Optional[Iterable[Space]] = None) -> Dict[str, Any]:
        """Return this entity's fields as JSON-compatible values.

        Related entities appear as their keys, not nested objects. Consumer
        attributes are not exported. This is an export, not a round trip.

        Parameters
        ----------
        source : bool, optional, keyword-only
            Also export the raw source values under the key
            ``"source_values"``, as ``self.source_values.to_dict(spaces=spaces)``
            gives them: ``{column: raw value}`` in column order, a column in
            conflict as ``{"conflict": [candidate, ...]}``. Default False
            exports the typed fields only, unchanged.
        spaces : iterable of {"anon", "orig"}, optional, keyword-only
            Identity spaces whose identifier columns the source values
            include. Default None: the graph's primary space plus ``"anon"``.
            Only valid with ``source=True``.

        Returns
        -------
        dict
            A new ``json.dumps``-ready dict.

        Raises
        ------
        ValueError
            ``spaces`` without ``source=True``, or an unknown space.
        TypeError
            ``spaces`` is a bare string.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> exam = load_embed(exams=[{"acc_anon": "A", "studydate_anon": "20200102"}]).graph.exam("A")
        >>> exam.to_dict()["exam_date"], exam.to_dict(source=True)["source_values"]
        ('2020-01-02', {'acc_anon': 'A', 'studydate_anon': '20200102'})
        """

        if spaces is not None and not source:
            raise ValueError("spaces= selects the identity spaces of the source values; pass source=True too")
        data = {name: plain_value(value) for name, value in self._to_dict_data().items()}
        if source:
            data["source_values"] = self.source_values.to_dict(spaces=spaces)
        return data


def readonly_mapping(values: Optional[Mapping[Any, Any]] = None) -> Mapping[Any, Any]:
    """Return a shallow read-only copy of a mapping."""

    return MappingProxyType(dict(values or {}))


def plain_value(value: Any) -> Any:
    """Convert enums, dataclasses, collections and ``to_dict`` values to JSON types.

    Sets are sorted by ``repr`` so output is deterministic. Dates and
    datetimes (including pandas ``Timestamp``) become ISO text; missing
    scalars (NaN, pandas ``NaT``/``NA``) become None; NumPy scalars become
    Python scalars. The result can be passed to ``json.dumps`` directly.
    """

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if is_null_scalar(value):
        return None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return value
    if isinstance(value, Mapping):
        return {plain_value(key): plain_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        items = list(value)
        if isinstance(value, (set, frozenset)):
            items.sort(key=repr)
        return [plain_value(item) for item in items]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict) and not isinstance(value, (str, bytes, type)):
        return plain_value(to_dict())
    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (bytes, type)):
        try:
            return plain_value(item())  # NumPy scalar
        except (TypeError, ValueError):
            pass
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: plain_value(getattr(value, item.name)) for item in fields(value)}
    return value
