"""Raw source values kept on entities, with where each value came from.

Every source column a load reads for an entity is stored on it, unparsed, in
one *segment* per ``(table, release)`` contribution. A segment holds a
provenance record, an interned *layout* (the tuple of column slots it covers)
and a values tuple aligned with that layout. Entities whose segments cover the
same columns share one layout object, so the per-entity cost is the values
tuple only.

``MutableEntity.source_values`` reads the segments through ``SourceValues``, a
read-only mapping from column name to ``SourceValue``. The loader is the only
writer; typed attributes such as ``exam.exam_date`` are parsed views of these
values and remain the normal way to read an entity.

Segments are plain attributes made of tuples and frozen values, so pickling,
``copy.deepcopy``, ``partition`` and ``pop`` carry them with the entity, and a
shared layout stays shared within one copy or pickle.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, Dict, Hashable, Iterable, Iterator, List, Mapping, Optional, Tuple

if TYPE_CHECKING:
    from embed_data_graph.core.identity import Space

__all__ = [
    "ABSENT",
    "Conflict",
    "LayoutPool",
    "Provenance",
    "Segment",
    "SourceConflictError",
    "SourceValue",
    "SourceValues",
    "put_segment",
    "raw_values_agree",
]


class _Absent:
    """Marker for a slot a segment's rows did not supply."""

    _instance: Optional["_Absent"] = None

    def __new__(cls) -> "_Absent":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "ABSENT"

    def __reduce__(self) -> str:
        return "ABSENT"

    def __copy__(self) -> "_Absent":
        return self

    def __deepcopy__(self, memo: Dict[int, Any]) -> "_Absent":
        return self


ABSENT = _Absent()
"""A slot in a segment's layout that this segment's rows did not supply.

Distinct from None, which records a supplied null cell. Never visible through
``SourceValues``: an absent slot is simply not a column of that segment.
"""


class SourceConflictError(ValueError):
    """``SourceValues.raw`` was asked for a column whose sources disagree."""


@dataclass(frozen=True)
class Provenance:
    """Where one segment of an entity's source values came from.

    Attributes
    ----------
    table : str
        ``load_embed`` table name, such as ``"images"`` or ``"magview"``.
    release : str or None
        Caller-declared release label, such as ``"v1c"``; None when not
        declared. A label only: no release is ranked above another.
    source_scope : str
        The load's ``source_scope`` label.
    load : int
        Ordinal of the ``load_embed`` call within the graph; orders refreshes.

    Examples
    --------
    >>> Provenance("images", "v1c", "server", 1).table
    'images'
    """

    table: str
    release: Optional[str]
    source_scope: str
    load: int


@dataclass(frozen=True)
class Conflict:
    """Rows or segments supplied different populated values for one column.

    Attributes
    ----------
    candidates : tuple
        Every distinct raw value in first-seen order. Kept so no source value
        is lost; typed views read a conflicted column as unknown.

    Examples
    --------
    >>> Conflict(("L", "R")).candidates
    ('L', 'R')
    """

    candidates: Tuple[Any, ...]


@dataclass(frozen=True)
class SourceValue:
    """One column's raw value on one entity, with where it came from.

    Attributes
    ----------
    column : str
        Source column name, exactly as the table spells it.
    value : object
        The raw value: the cell as read, unparsed. None when the source cell
        was null in every segment that supplied it. When the column is in
        conflict this is the first populated candidate; check ``conflict``.
    space : str or None
        Identity space of the column (``"anon"`` or ``"orig"``), or None for
        a column that is not an identifier.
    provenance : tuple of Provenance
        One entry per segment that supplied the column, in load order.
    conflict : Conflict or None, optional
        Set when a segment holds a conflict for the column or when segments
        supplied different populated values. Default None.
    """

    column: str
    value: Any
    space: Optional[str]
    provenance: Tuple[Provenance, ...]
    conflict: Optional[Conflict] = None


Slot = Tuple[str, Optional[str]]
"""A column as stored: ``(column, space)``."""
Layout = Tuple[Slot, ...]
"""An interned tuple of slots shared by every segment that covers the same columns."""


class Segment:
    """One ``(table, release)`` contribution to one entity's source values.

    Parameters
    ----------
    provenance : Provenance
        Where the values came from.
    layout : tuple of (str, str or None)
        Column slots, ideally interned through a ``LayoutPool``.
    values : tuple
        Raw values aligned with ``layout``: a cell value, None for a supplied
        null, a ``Conflict``, or ``ABSENT`` for a slot these rows lacked.

    Raises
    ------
    ValueError
        ``values`` and ``layout`` differ in length.
    """

    __slots__ = ("provenance", "layout", "values")

    def __init__(self, provenance: Provenance, layout: Layout, values: Tuple[Any, ...]) -> None:
        if len(layout) != len(values):
            raise ValueError("a segment needs one value per layout slot")
        self.provenance = provenance
        self.layout = layout
        self.values = values

    @property
    def scope(self) -> Tuple[str, Optional[str]]:
        """``(table, release)``: segments with the same scope replace each other."""

        return self.provenance.table, self.provenance.release

    def items(self) -> Iterator[Tuple[Slot, Any]]:
        """Yield ``(slot, value)`` for every supplied slot, skipping ABSENT."""

        for slot, value in zip(self.layout, self.values):
            if value is not ABSENT:
                yield slot, value

    def without_space(self, space: str, pool: Optional["LayoutPool"] = None) -> "Segment":
        """Return this segment without the slots of identity space ``space``.

        Returns ``self`` when no slot is in ``space``. The new layout is
        interned through ``pool`` when given.
        """

        if all(slot[1] != space for slot in self.layout):
            return self
        kept = [(slot, value) for slot, value in zip(self.layout, self.values) if slot[1] != space]
        layout = tuple(slot for slot, _ in kept)
        return Segment(self.provenance, pool.layout(layout) if pool is not None else layout,
                       tuple(value for _, value in kept))

    def __getstate__(self) -> Tuple[Provenance, Layout, Tuple[Any, ...]]:
        return self.provenance, self.layout, self.values

    def __setstate__(self, state: Tuple[Provenance, Layout, Tuple[Any, ...]]) -> None:
        self.provenance, self.layout, self.values = state

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Segment) and self.__getstate__() == other.__getstate__()

    def __hash__(self) -> int:
        return hash(self.__getstate__())

    def __repr__(self) -> str:
        return f"Segment({self.provenance!r}, {len(self.layout)} columns)"


class LayoutPool:
    """Interns layouts and column-name strings for one graph or load.

    Equal layouts built by different rows become one object, so a million
    images loaded from one table hold a single layout between them.

    Examples
    --------
    >>> pool = LayoutPool()
    >>> pool.layout([("a", None), ("b", "anon")]) is pool.layout((("a", None), ("b", "anon")))
    True
    """

    __slots__ = ("_layouts", "_strings")

    def __init__(self) -> None:
        self._layouts: Dict[Layout, Layout] = {}
        self._strings: Dict[str, str] = {}

    def layout(self, slots: Any) -> Layout:
        """Return the interned layout equal to ``slots``."""

        key: Layout = tuple((self._string(column), space) for column, space in slots)
        return self._layouts.setdefault(key, key)

    def _string(self, text: str) -> str:
        return self._strings.setdefault(text, text)

    def __len__(self) -> int:
        return len(self._layouts)


# Column -> slot positions per layout, so one column is found without scanning
# the layout. Keyed by id() because tuples do not cache their hash and a wide
# layout would be rehashed on every lookup; the entry holds the layout, so the
# id cannot be reused while it is cached. Interned layouts are few; the bound
# only stops ad-hoc layouts (``where``, ``without_space``) from accumulating.
_POSITIONS: Dict[int, Tuple[Layout, Dict[str, Tuple[int, ...]]]] = {}
_POSITIONS_LIMIT = 4096


def _positions(layout: Layout) -> Dict[str, Tuple[int, ...]]:
    """Return ``{column: positions}`` for ``layout``, cached per layout object."""

    entry = _POSITIONS.get(id(layout))
    if entry is not None and entry[0] is layout:
        return entry[1]
    found: Dict[str, List[int]] = {}
    for position, (column, _) in enumerate(layout):
        found.setdefault(column, []).append(position)
    index = {column: tuple(positions) for column, positions in found.items()}
    if len(_POSITIONS) >= _POSITIONS_LIMIT:
        _POSITIONS.clear()
    _POSITIONS[id(layout)] = (layout, index)
    return index


def put_segment(segments: Tuple[Segment, ...], segment: Segment) -> Tuple[Segment, ...]:
    """Return ``segments`` with ``segment`` replacing the one of the same scope.

    A segment for a new ``(table, release)`` is appended, so iteration stays
    in first-load order. How a reload combines with the values it replaces
    (refresh or merge) is the loader's decision; this only places the result.
    """

    for position, existing in enumerate(segments):
        if existing.scope == segment.scope:
            return (*segments[:position], segment, *segments[position + 1:])
    return (*segments, segment)


def _same(left: Any, right: Any) -> bool:
    try:
        return bool(left == right)
    except (TypeError, ValueError):
        return left is right


# Numeric text without leading zeros, which can be meaningful in codes ("030").
_NUMBER_TEXT = re.compile(r"[+-]?(?:(?:0|[1-9]\d*)(?:\.\d*)?|\.\d+)")


def _number_key(value: float) -> str:
    return str(int(value)) if value.is_integer() else repr(value)


def _format_key(value: Any) -> Hashable:
    """A raw value with its representation removed: numbers, numeric text and containers."""

    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (str, bytes, list, tuple)):
        try:
            value = item()
        except (TypeError, ValueError):
            pass
    if isinstance(value, bool):
        return value
    if isinstance(value, Real):
        number = float(value)
        return _number_key(number) if isfinite(number) else repr(value)
    if isinstance(value, (list, tuple)):
        return tuple(_format_key(part) for part in value)
    if isinstance(value, str):
        text = value.strip()
        if _NUMBER_TEXT.fullmatch(text):
            return _number_key(float(text))
        if text[:1] in "[(" and text[-1:] in "])":
            try:
                parsed = ast.literal_eval(text)
            except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                return text
            if isinstance(parsed, (list, tuple)):
                return _format_key(parsed)
        return text
    try:
        hash(value)
    except TypeError:
        return repr(value)
    return value  # type: ignore[no-any-return]


def _whole_seconds(value: Any) -> Hashable:
    """A DICOM time (``HHMMSS.FFFFFF``) to whole seconds; padding and fraction ignored."""

    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return _format_key(value)


_COLUMN_KEYS: Mapping[str, Callable[[Any], Hashable]] = {
    # v1c truncates ContentTime to whole seconds; v1b keeps the fraction (S1-018).
    "ContentTime": _whole_seconds,
}


def raw_values_agree(column: str, left: Any, right: Any) -> bool:
    """Whether two raw values of one column say the same thing in different spellings.

    Releases and readers spell one value differently: ``2153``, ``2153.0`` and
    ``"2153.0"``; a CSV list ``"[[1, 2, 3, 4]]"`` and the tuple
    ``((1, 2, 3, 4),)``; v1b's ``ContentTime`` with a fraction of a second and
    v1c's without. Such values agree, so loading releases together does not
    report a conflict on every image. Text is otherwise compared exactly
    (stripped; case and leading zeros count).

    Parameters
    ----------
    column : str
        Source column name; a few DICOM columns compare by their own rule
        (``ContentTime`` by whole seconds).
    left, right : object
        Raw cell values.

    Examples
    --------
    >>> raw_values_agree("ProcedureCode", "2153", 2153.0)
    True
    >>> raw_values_agree("ROI_coords", "[[1, 2, 3, 4]]", ((1, 2, 3, 4),))
    True
    >>> raw_values_agree("ContentTime", "093015.25", 93015)
    True
    >>> raw_values_agree("side", "L", "R"), raw_values_agree("code", "030", "30")
    (False, False)
    """

    if _same(left, right):
        return True
    key = _COLUMN_KEYS.get(column, _format_key)
    return bool(key(left) == key(right))


class SourceValues(Mapping[str, SourceValue]):
    """Read-only view of every source column an entity holds.

    Keys are source column names, in first-load order and then each table's
    column order. A column no loaded segment supplied is absent (``in`` is
    False and indexing raises KeyError); a supplied null is present with
    ``value=None``. A column supplied by two segments appears once: equal
    values merge, a supplied null yields to a populated value, and different
    populated values are reported through ``SourceValue.conflict`` while each
    segment keeps its own value (``by_segment``).

    Parameters
    ----------
    segments : tuple of Segment
        The entity's segments, in load order.
    same : callable, optional
        Equality test between two raw values from different segments. Default
        None: ``raw_values_agree`` for the column, so spellings of one value
        (``2153`` and ``"2153.0"``) merge.
    primary_space : {"anon", "orig"} or None, optional
        Primary space of the owning graph, which sets the default spaces of
        ``to_dict``. Default None (a detached entity), read as ``"anon"``.

    Examples
    --------
    >>> pool = LayoutPool()
    >>> first = Segment(Provenance("magview", None, "demo", 1), pool.layout([("side", None)]), ("L",))
    >>> second = Segment(Provenance("findings", None, "demo", 2), pool.layout([("side", None)]), ("R",))
    >>> values = SourceValues((first, second))
    >>> values["side"].conflict
    Conflict(candidates=('L', 'R'))
    >>> values.where(table="magview").raw("side")
    'L'
    """

    __slots__ = ("_segments", "_same", "_merged", "_primary_space")

    def __init__(self, segments: Tuple[Segment, ...] = (),
                 same: Optional[Callable[[Any, Any], bool]] = None, *,
                 primary_space: Optional["Space"] = None) -> None:
        self._segments = tuple(segments)
        self._same = same
        self._merged: Optional[Dict[str, SourceValue]] = None
        self._primary_space = primary_space

    def _values(self) -> Dict[str, SourceValue]:
        if self._merged is None:
            gathered: Dict[str, List[Tuple[Provenance, Optional[str], Any]]] = {}
            for segment in self._segments:
                for (column, space), value in segment.items():
                    gathered.setdefault(column, []).append((segment.provenance, space, value))
            self._merged = {column: self._merge(column, entries) for column, entries in gathered.items()}
        return self._merged

    def _lookup(self, column: str) -> Optional[SourceValue]:
        """Merge one column without merging the others.

        Single-column reads (``raw``, ``[column]``, ``in``) are how typed
        properties such as ``alignment`` read the store; merging every column
        of a wide row to answer one of them made their cost grow with the
        table's width (#53). Entries are gathered in the same order as
        ``_values``, so the result is identical.
        """

        if self._merged is not None:
            return self._merged.get(column)
        entries: List[Tuple[Provenance, Optional[str], Any]] = []
        for segment in self._segments:
            for position in _positions(segment.layout).get(column, ()):
                value = segment.values[position]
                if value is not ABSENT:
                    entries.append((segment.provenance, segment.layout[position][1], value))
        return self._merge(column, entries) if entries else None

    def _merge(self, column: str, entries: List[Tuple[Provenance, Optional[str], Any]]) -> SourceValue:
        same = self._same
        candidates: List[Any] = []
        for _, _, value in entries:
            for item in (value.candidates if isinstance(value, Conflict) else (value,)):
                if item is not None and not any(
                        same(item, seen) if same is not None else raw_values_agree(column, item, seen)
                        for seen in candidates):
                    candidates.append(item)
        conflicted = len(candidates) > 1 or any(isinstance(value, Conflict) for _, _, value in entries)
        return SourceValue(
            column=column,
            value=candidates[0] if candidates else None,
            space=entries[0][1],
            provenance=tuple(provenance for provenance, _, _ in entries),
            conflict=Conflict(tuple(candidates)) if conflicted else None,
        )

    def __getitem__(self, column: str) -> SourceValue:
        found = self._lookup(column)
        if found is None:
            raise KeyError(column)
        return found

    def __contains__(self, column: object) -> bool:
        return isinstance(column, str) and self._lookup(column) is not None

    def __iter__(self) -> Iterator[str]:
        return iter(self._values())

    def __len__(self) -> int:
        return len(self._values())

    def __repr__(self) -> str:
        tables = ", ".join(f"{segment.provenance.table}" + (f"@{segment.provenance.release}"
                                                              if segment.provenance.release else "")
                           for segment in self._segments)
        return f"SourceValues({len(self)} columns from {tables or 'no tables'})"

    def raw(self, column: str, default: Any = None) -> Any:
        """Return the column's single raw value, or ``default`` when absent.

        Raises
        ------
        SourceConflictError
            The column is in conflict; inspect ``self[column].conflict``.
        """

        found = self._lookup(column)
        if found is None:
            return default
        if found.conflict is not None:
            raise SourceConflictError(f"{column!r} has conflicting source values: {found.conflict.candidates!r}")
        return found.value

    def by_segment(self) -> Tuple[Tuple[Provenance, Mapping[str, Any]], ...]:
        """Return each segment's raw values exactly as stored, conflicts included.

        One ``(Provenance, read-only {column: value})`` pair per segment, in
        load order; absent slots are omitted.
        """

        return tuple((segment.provenance, MappingProxyType({column: value for (column, _), value in segment.items()}))
                     for segment in self._segments)

    def where(self, *, table: Optional[str] = None, release: Optional[str] = None,
              space: Optional[str] = None) -> "SourceValues":
        """Return the values from matching segments and column spaces.

        Parameters
        ----------
        table, release : str, optional
            Keep only segments with this table or release. None keeps all.
        space : str, optional
            Keep only columns in this identity space. None keeps all columns.
        """

        kept: List[Segment] = []
        for segment in self._segments:
            if table is not None and segment.provenance.table != table:
                continue
            if release is not None and segment.provenance.release != release:
                continue
            if space is not None:
                slots = [(slot, value) for slot, value in zip(segment.layout, segment.values) if slot[1] == space]
                segment = Segment(segment.provenance, tuple(slot for slot, _ in slots), tuple(v for _, v in slots))
            kept.append(segment)
        return SourceValues(tuple(kept), self._same, primary_space=self._primary_space)

    def to_dict(self, *, spaces: Optional[Iterable["Space"]] = None) -> Dict[str, Any]:
        """Project the raw values as ``{column: JSON-safe value}``, filtered by space.

        Parameters
        ----------
        spaces : iterable of {"anon", "orig"}, optional
            Identity spaces whose identifier columns to include. Default None
            includes the graph's primary space plus ``"anon"``, matching what
            a default ``load_embed`` reads, so an original-space column
            appears only when asked for (``spaces=("anon", "orig")``) or when
            the graph is keyed in ``"orig"``. Columns that are not identifiers
            (space None) are always included.

        Returns
        -------
        dict
            A new dict in column order. A conflicted column becomes
            ``{"conflict": [candidate, ...]}``; nulls become None; values are
            ``json.dumps``-ready.

        Raises
        ------
        TypeError, ValueError
            ``spaces`` is a bare string, or names an unknown space.

        Notes
        -----
        A projection filter, not an access control: the mapping itself
        (``values[column]``) still returns every stored column. Use
        ``DatasetGraph.without_space`` to remove a space from the graph.

        Examples
        --------
        >>> from embed_data_graph import load_embed
        >>> rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1"}]
        >>> exam = load_embed(magview=rows, spaces=("anon", "orig")).graph.exam("A1")
        >>> exam.source_values.to_dict()
        {'acc_anon': 'A1'}
        >>> exam.source_values.to_dict(spaces=("anon", "orig"))
        {'acc_anon': 'A1', 'accession': 'X1'}
        """

        from embed_data_graph.core.entity import plain_value
        from embed_data_graph.core.identity import projection_spaces

        kept = projection_spaces(spaces, self._primary_space)
        return {column: ({"conflict": plain_value(found.conflict.candidates)} if found.conflict is not None
                         else plain_value(found.value))
                for column, found in self._values().items() if found.space is None or found.space in kept}
