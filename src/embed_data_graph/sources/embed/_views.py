"""Materialize typed views from the raw values one load stored (CORE2-7).

``route_values`` returns, per entity, the raw values this load's rows
supplied per table. For each exam and image among them, every view in
``views.VIEWS`` reads its field's bound column from the tables that feed the
kind, parses each candidate, compares candidates through ``parser.compare``,
and applies the result under the load's mode, exactly like the field rules in
``_reconcile``. A column bound in the anonymized space is read from its
original partner when the graph's primary space is original (``read_columns``),
as the identity rewrite does for the adapters.
"""

from __future__ import annotations

from typing import Any, Dict, Hashable, List, Mapping, Optional, Set, Tuple

from embed_data_graph.clinical.exams import Exam
from embed_data_graph.core.parsers import ParseError, identifier, is_missing
from embed_data_graph.core.primitives import ImageModality
from embed_data_graph.core.source import Issue
from embed_data_graph.core.source_store import Conflict
from embed_data_graph.imaging.images import MammogramImage
from embed_data_graph.sources.embed._reconcile import is_unknown, reconcile_merge
from embed_data_graph.sources.embed._router import Touched
from embed_data_graph.sources.embed.issue_codes import issue
from embed_data_graph.sources.embed.views import VIEWS, View

# Kind -> (binding grain, tables whose rows type it). Other tables may route
# columns to these entities (an image row's exam columns), but only these
# tables' rows typed them before views, and only they do now.
_FEEDS: Mapping[str, Tuple[str, Tuple[str, ...]]] = {
    "exam": ("exams", ("exams", "magview")),
    "image": ("images", ("images",)),
}
_UID_ATTRIBUTES = ("study_instance_uid", "series_instance_uid")


def materialize_views(graph: Any, touched: Touched, columns: Mapping[str, Mapping[str, Optional[str]]],
                      read_columns: Mapping[str, Mapping[str, Optional[str]]], *, merge: bool,
                      issues: List[Issue]) -> None:
    """Set the declared typed attributes of every exam and image this load wrote to.

    Parameters
    ----------
    graph : DatasetGraph
        Receives the updates through ``graph.update``, so indexes stay coherent.
    touched : dict
        ``route_values``' result: entity id to ``(entity, {table: {column: raw}})``.
    columns : mapping
        This load's bindings, by grain.
    read_columns : mapping
        Per table, bound columns whose primary-space value is read from another
        column, or from none.
    merge : bool
        Merge fills gaps and turns contradictions into unknown; refresh applies
        every supplied field.
    issues : list of Issue
        Receives ``value_parse`` and ``conflicting_value``.
    """

    exams: List[Tuple[Any, Dict[str, Dict[str, Any]]]] = []
    images: List[Tuple[Any, Dict[str, Dict[str, Any]]]] = []
    for entity, tables in touched.values():
        if isinstance(entity, Exam):
            exams.append((entity, tables))
        elif isinstance(entity, MammogramImage):
            images.append((entity, tables))
    for entity, tables in sorted(exams, key=lambda item: repr(item[0].key)):
        _apply(graph, "exam", entity, tables, columns, read_columns, merge, issues)
    for entity, tables in images:
        _apply(graph, "image", entity, tables, columns, read_columns, merge, issues)


def _derive_frame_count(image: Any, values: Dict[str, Any], conflicts: Set[str], issues: List[Issue]) -> None:
    """Fill a DBT image's ``frame_count`` from ``ImagesInAcquisition`` when ``NumberOfFrames`` gives none.

    ``NumberOfFrames`` wins whenever it is populated. Otherwise a DBT image's
    ``ImagesInAcquisition`` is its frame count (maintainer-confirmed for V1c),
    except in two layouts where it is not the file's frame count; those stay
    unknown and are reported as ``unknown_frame_count`` (INFO):

    - ``ImagesInAcquisition`` 1 on a DBT image (GE DBT), whose file holds many
      frames;
    - Siemens DBT, stored one file per slice, where the value counts the stack.
    """

    if values.get("frame_count") is not None or "frame_count" in conflicts:
        return
    if "images_in_acquisition" not in values and "modality" not in values:
        return  # This load supplied nothing the frame count depends on.
    if "images_in_acquisition" in conflicts:
        return
    count = values.get("images_in_acquisition", image.images_in_acquisition)
    modality = values.get("modality", image.modality)
    if count is None or modality is not ImageModality.DBT:
        return
    manufacturer = values.get("manufacturer", image.manufacturer) or ""
    reason = ("images_in_acquisition_one" if count == 1
              else "per_slice_files" if "SIEMENS" in manufacturer.upper() else None)
    if reason is None:
        values["frame_count"] = count
        return
    issues.append(issue("unknown_frame_count", "ImagesInAcquisition is not this DBT file's frame count; "
                        "frame_count stays unknown", subject=("image", image.key),
                        context=_context("image", image.key, "frame_count", images_in_acquisition=count,
                                         manufacturer=manufacturer or None, reason=reason)))


def _supplied(kind: str, tables: Mapping[str, Mapping[str, Any]], columns: Mapping[str, Mapping[str, Optional[str]]],
              read_columns: Mapping[str, Mapping[str, Optional[str]]], fields: List[str]) -> Dict[str, List[Any]]:
    """Field to every raw candidate this load supplied for it (None for a supplied null)."""

    grain, feeds = _FEEDS[kind]
    binding = columns[grain]
    found: Dict[str, List[Any]] = {}
    for table in feeds:
        values = tables.get(table)
        if not values:
            continue
        reads = read_columns.get(table, {})
        for field in fields:
            physical = binding.get(field)
            if physical is None:
                continue
            column = reads.get(physical, physical)
            if column is None or column not in values:
                continue
            raw = values[column]
            found.setdefault(field, []).extend(raw.candidates if isinstance(raw, Conflict) else (raw,))
    return found


def _context(kind: str, key: Any, field: str, **extra: Any) -> Dict[str, Any]:
    return {"grain": kind, "identity": key, "field": field, **extra}


def _parse(view: View, raws: List[Any], kind: str, key: Any, column: Optional[str],
           issues: List[Issue]) -> Tuple[Any, bool]:
    """Return ``(typed value, conflicted)`` for one view's candidates."""

    parser = view.parser
    values: List[Any] = []
    keys: Set[Hashable] = set()
    failed = False
    for raw in raws:
        if is_missing(raw):
            continue
        try:
            value = parser.parse(raw)
        except ParseError:
            if not failed:
                failed = True
                issues.append(issue("value_parse", "A populated value could not be parsed and became unknown",
                                    subject=(kind, key), context=_context(kind, key, view.field, value=raw,
                                                                         column=column, parser=parser.name)))
            continue
        if value is None:
            continue  # A code the source writes for "not reported".
        compared = parser.compare(raw)
        if compared not in keys:
            keys.add(compared)
            values.append(value)
    if len(values) > 1:
        issues.append(issue("conflicting_value", "Conflicting populated values became unknown", subject=(kind, key),
                            context=_context(kind, key, view.field, values=values)))
        return parser.unknown, True
    return (values[0] if values else parser.unknown), False


def _apply(graph: Any, kind: str, entity: Any, tables: Mapping[str, Mapping[str, Any]],
           columns: Mapping[str, Mapping[str, Optional[str]]],
           read_columns: Mapping[str, Mapping[str, Optional[str]]], merge: bool, issues: List[Issue]) -> None:
    views = VIEWS[kind]
    fields = list(dict.fromkeys(view.field for view in views))
    if kind == "image":
        fields.append("source_path")
    supplied = _supplied(kind, tables, columns, read_columns, fields)
    if not supplied:
        return
    key = entity.key
    grain = _FEEDS[kind][0]
    values: Dict[str, Any] = {}
    conflicts: Set[str] = set()
    for view in views:
        raws = supplied.get(view.field)
        if raws is None:
            continue
        value, conflicted = _parse(view, raws, kind, key, columns[grain].get(view.field), issues)
        values[view.attribute] = value
        if conflicted:
            conflicts.add(view.attribute)
    if kind == "image":
        _derive_image(entity, values, conflicts, supplied, issues)
    updates = {name: value for name, value in values.items()
               if not merge or name in conflicts or not is_unknown(value)}
    if merge:
        reconcile_merge({name: getattr(entity, name, None) for name in updates}, updates, grain=kind, key=key,
                        issues=issues)
    if updates:
        graph.update(entity, **updates)


def _derive_image(image: Any, values: Dict[str, Any], conflicts: Set[str], supplied: Mapping[str, List[Any]],
                  issues: List[Issue]) -> None:
    """Image attributes that combine fields: modality, the DBT frame count and path UIDs."""

    if "derived_image_type" in values or "source_modality" in values:
        inferred = ImageModality.coerce(values.get("derived_image_type"))
        values["modality"] = (inferred if inferred is not ImageModality.UNKNOWN
                              else ImageModality.coerce(values.get("source_modality")))
    _derive_frame_count(image, values, conflicts, issues)
    from embed_data_graph.sources.embed.imaging import _parse_embed_path

    parsed = [found for raw in supplied.get("source_path", ())
              if (found := _parse_embed_path(identifier(raw))) is not None]
    for attribute in _UID_ATTRIBUTES:
        if values.get(attribute) is None and attribute not in conflicts:
            derived = {found[attribute] for found in parsed}
            if len(derived) == 1:
                values[attribute] = derived.pop()
