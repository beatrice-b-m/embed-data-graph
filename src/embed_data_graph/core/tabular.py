"""Deterministic scalar projections; pandas is imported only by DataFrame calls."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields, is_dataclass
from functools import lru_cache
from datetime import date, datetime
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Literal, Mapping, Optional, Tuple, Union, get_args

from embed_data_graph.core.codes import Code
from embed_data_graph.core.source import Issue, is_null_scalar
from embed_data_graph.core.dates import parse_clinical_date
from embed_data_graph.core.identity import Space, projection_spaces

if TYPE_CHECKING:
    from pandas import DataFrame  # type: ignore[import-untyped]
    from embed_data_graph.core.graph import DatasetGraph

Scalar = Union[str, int, float, bool, datetime, None]

TableName = Literal[
    "patients", "exams", "findings", "procedures", "pathology", "registry", "images", "rois",
    "exam_registry", "exam_links", "exam_patients", "procedure_findings", "procedure_exams",
    "pathology_procedures", "pathology_findings", "pathology_exams", "exam_pathology",
    "values", "unresolved", "unresolved_values", "issues",
]
"""Name of one projection table accepted by ``records``, ``table`` and ``table_schema``."""

TABLE_NAMES: Tuple[TableName, ...] = get_args(TableName)
"""Every projection table name, in the order ``tables`` returns them: the eight
entity grains, the supplied link tables, the resolved ``exam_pathology`` link
table, then ``values``, ``unresolved``, ``unresolved_values`` and ``issues``."""
"""A projected cell: scalar data only, with naive UTC datetime values."""

SourceColumns = Union[bool, Iterable[str]]
"""``source_columns=`` of ``records``, ``table`` and ``tables``: False (the
default) adds no raw columns; True adds one ``src.<column>`` column per source
column any projected entity holds, in first-loaded order; an iterable of
source column names adds exactly those, in that order."""

SOURCE_PREFIX = "src."
"""Prefix of the raw source columns ``source_columns=`` appends to grain tables."""


@dataclass(frozen=True)
class TableSchema:
    """Stable schema for one projection table.

    Attributes
    ----------
    name : str
        Table name accepted by records/table.
    columns : mapping of str to str
        Ordered columns and logical types: string, integer, number, boolean,
        datetime, or scalar. All non-key columns are nullable. A fresh read-only
        mapping is returned on each call. DataFrames use nullable pandas dtypes;
        scalar columns use object dtype.
    key : tuple of str
        Unique row key. Entity keys encode semantic identity, never row order.
        Supplementary record keys identify snapshot occurrences only.
    """

    name: str
    columns: Mapping[str, str]
    key: Tuple[str, ...]


_GRAINS = {"patients": "patient", "exams": "exam", "findings": "finding",
           "procedures": "procedure", "pathology": "pathology", "registry": "registry",
           "images": "image", "rois": "roi"}
_LINKS = {
    "exam_registry": ("exam", "registry_references", "registry"),
    "exam_links": ("exam", "linked_accessions", "exam"),
    "exam_patients": ("exam", "asserted_patient_ids", "patient"),
    "procedure_findings": ("procedure", "finding_references", "finding"),
    "procedure_exams": ("procedure", "exam_references", "exam"),
    "pathology_procedures": ("pathology", "procedure_references", "procedure"),
    "pathology_findings": ("pathology", "finding_references", "finding"),
    "pathology_exams": ("pathology", "exam_references", "exam"),
}


# -- generated grain schemas ---------------------------------------------------
#
# Each grain table is an ordered tuple of column declarations. A view column
# names a typed view (``sources.embed.views.VIEWS``), and its type and shape
# come from the view's parser, so the table and the typed attribute cannot
# drift apart. Structural columns (keys, ownership, incompleteness), columns
# derived from views, and columns of attributes their adapters still type
# (findings, patients, procedures, pathology, registry, ROIs) are declared
# here with their types. A view no table entry names is appended to its
# table, so a new view needs no projection code. tests/golden_schemas.json
# pins the result.

_Origin = Literal["structural", "view", "derived", "adapter"]
_Shape = Literal["plain", "code", "pair"]


@dataclass(frozen=True)
class _Column:
    """One declared grain-table column (or column group, for code and pair shapes)."""

    name: str
    origin: _Origin
    type: str = "string"
    shape: _Shape = "plain"


def _s(name: str, type: str = "string") -> _Column:
    return _Column(name, "structural", type)


def _a(name: str, type: str = "string", shape: _Shape = "plain") -> _Column:
    return _Column(name, "adapter", type, shape)


def _d(name: str, type: str = "string") -> _Column:
    return _Column(name, "derived", type)


def _v(attribute: str) -> _Column:
    return _Column(attribute, "view")  # type and shape are read from the view


def _codes(*names: str) -> Tuple[_Column, ...]:
    return tuple(_a(name, shape="code") for name in names)


_FINDING_DESCRIPTORS = ("mass", "asymmetry", "architectural_distortion", "calcification", "mass_shape",
                        "mass_margin", "mass_density", "calcification_morphology", "calcification_distribution",
                        "calcification_number", "other_finding", "implant_finding")
_PATHOLOGY_DESCRIPTORS = tuple(f"descriptor_{i}" for i in range(1, 11))
_REGISTRY_CODES = ("estrogen_receptor", "progesterone_receptor", "her2")
_ROI_BOX = ("y_min", "x_min", "y_stop", "x_stop", "source_y_min", "source_x_min", "source_y_max", "source_x_max")

_DECLARED: Mapping[str, Tuple[_Column, ...]] = MappingProxyType({
    "patients": (_s("patient_id"), _a("sex"), _a("race"), _a("ethnicity"), _a("birth_year", "integer"),
                 _a("cohort_number")),
    "exams": (_s("accession_number"), _s("patient_id"), _v("exam_date"), _v("description"), _v("patient_age"),
              _v("location_id"), _v("accession_type"), _v("total_left_findings"), _v("total_right_findings"),
              _s("contested", "boolean"), _s("owner_explicit", "boolean"), _d("imaged_laterality"),
              _v("density"), _v("exam_type"), _v("visit_type"), _v("modality")),
    "findings": (_s("accession_number"), _s("finding_number"), _s("patient_id"), _a("laterality"),
                 _a("finding_type"), _a("record_type"), _a("quadrant_ml"), _a("quadrant_si"), _a("depth"),
                 _a("clock_hour", "integer"), _a("location_category"), _a("distance_from_nipple_cm", "number"),
                 *_codes("assessment", "recommendation", *_FINDING_DESCRIPTORS), _s("source_finding_number")),
    "procedures": (_s("patient_id"), _s("performed_date", "datetime"), _s("laterality"),
                   *_codes("procedure_type")),
    "pathology": (_s("patient_id"), _s("record_id"), _s("performed_date", "datetime"), _s("laterality"),
                  _a("diagnosis"), _a("result_category"), _a("malignant", "boolean"), _a("severity", "scalar"),
                  _a("raw_severity", "scalar"), _a("report_documented_date", "datetime"),
                  *_codes("procedure_type", *_PATHOLOGY_DESCRIPTORS, "biopsy_location")),
    "registry": (_s("patient_id"), _s("record_id"), _a("registry_id"), _a("diagnosis_date", "datetime"),
                 _a("laterality"), _a("source_laterality"), _a("histology"), _a("behavior"), _a("icdo3"),
                 _a("primary_site"), _a("t_stage"), _a("n_stage"), _a("m_stage"), _a("stage_group"),
                 _a("vital_status"), *_codes(*_REGISTRY_CODES)),
    "images": (_s("image_id"), _s("accession_number"), _s("patient_id"), _s("source_sop_instance_uid"),
               _s("derived_from"), _v("laterality"), _v("view_position"), _d("modality"), _v("source_modality"),
               _v("derived_image_type"), _v("height"), _v("width"), _v("frame_count"), _v("study_instance_uid"),
               _v("series_instance_uid"), _v("coordinate_frame_id"), _v("manufacturer"),
               _v("series_description"), _v("view_modifier"), _v("spot_magnification"),
               _v("source_view_position"), _d("alignment_chest_wall"), _d("alignment_superior"),
               _v("images_in_acquisition"), _v("pixel_spacing"), _v("imager_pixel_spacing"),
               _v("breast_implant_present"), _v("bits_stored"), _v("series_number"), _v("instance_number"),
               _v("body_part_thickness"), _v("compression_force"), _v("slice_thickness"),
               _v("spacing_between_slices"), _v("dicom_image_type"),
               # Read from view attributes only (images.py properties).
               _d("dbt_form"), _d("view_modification"), _d("recovered_laterality"),
               _d("recovered_view_position")),
    "rois": (_s("image_id"), _s("roi_key"), _s("accession_number"), _s("patient_id"), _a("source_path"),
             _a("collection_position", "integer"), _a("annotation_source"), _a("confidence", "number"),
             _a("coordinate_frame_id"), _a("source_coordinate_convention"), _a("frame_provenance"),
             _a("frame_derivation_method"), *(_a(name, "number") for name in _ROI_BOX)),
})


def _view_column(view: Any) -> _Column:
    """The column a typed view projects, typed and shaped by its parser."""

    parser = view.parser
    if parser.name.startswith("code:"):  # vocabulary_parser: a Code with its meaning
        return _Column(view.attribute, "view", "string", "code")
    if parser.name == "pixel_spacing":  # a (row, column) pair of numbers
        return _Column(view.attribute, "view", "number", "pair")
    if parser.logical_type == "scalar":
        raise TypeError(f"view {view.attribute!r} ({parser.name}) has no projection shape; declare one")
    return _Column(view.attribute, "view", parser.logical_type)


@lru_cache(maxsize=None)
def _grain_columns(table: str) -> Tuple[_Column, ...]:
    """The generated column declarations of one grain table, in projection order."""

    # Lazy: sources.embed imports the graph, which imports this module.
    from embed_data_graph.sources.embed.views import VIEWS

    kind = _GRAINS[table]
    views = {view.attribute: _view_column(view) for view in VIEWS.get(kind, ())}
    columns = tuple(views[c.name] if c.origin == "view" else c for c in _DECLARED[table])
    placed = {c.name for c in columns}
    return columns + tuple(column for name, column in views.items() if name not in placed)


def _expand(column: _Column) -> Iterable[Tuple[str, str]]:
    """The projected ``(name, type)`` cells of one declared column."""

    if column.shape == "code":
        yield column.name, "string"
        yield column.name + "_meaning", "string"
    elif column.shape == "pair":
        yield column.name + "_row", column.type
        yield column.name + "_column", column.type
    else:
        yield column.name, column.type


def _grain_types(table: str) -> Dict[str, str]:
    return {name: kind for column in _grain_columns(table) for name, kind in _expand(column)}


def _column_reference() -> str:
    """Render the per-table column reference (docs/columns.md) from the generated schemas.

    Grain columns state where they come from: a typed view (with its parser
    and default source column), a structural column, a column derived from
    views, or an attribute its adapter types. ``tools/generate_column_reference.py``
    writes the result and a test keeps the file equal to it.
    """

    from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS
    from embed_data_graph.sources.embed.views import VIEWS

    def describe(table: str, column: _Column) -> str:
        if column.origin == "view":
            view = next(v for v in VIEWS[_GRAINS[table]] if v.attribute == column.name)
            bound = DEFAULT_COLUMNS[table].get(view.field)
            return (f"view: `{view.parser.name}` parser on field `{view.field}`"
                    + (f" (default column `{bound}`)" if bound else ""))
        return {"structural": "structural: identity, ownership or completeness",
                "derived": "derived from view attributes on each projection",
                "adapter": "typed by its adapter"}[column.origin]

    lines = [
        "# Table column reference",
        "",
        "<!-- Generated by `python -m tools.generate_column_reference`; do not edit by hand. -->",
        "",
        "Every projection table, in `TABLE_NAMES` order, with its key and its",
        "columns in output order. Grain-table columns come from the same",
        "declarations that type the entities (see [tabular projection](tabular.md)),",
        "so this list cannot drift from `table_schema`. Coded columns are",
        "followed by their `_meaning`; a spacing pair projects as `_row` and",
        "`_column`. Raw source columns (`source_columns=`) are not listed: they",
        "depend on what was loaded.",
    ]
    for name in TABLE_NAMES:
        schema = table_schema(name)
        lines += ["", f"## {name}", "", "Key: " + ", ".join(f"`{k}`" for k in schema.key), ""]
        if name in _GRAINS:
            lines += ["| Column | Type | From |", "|---|---|---|",
                      "| `entity_key` | string | structural: canonical semantic key |",
                      "| `incomplete` | boolean | structural: missing resolved parent or identity part |"]
            for column in _grain_columns(name):
                origin = describe(name, column)
                for cell, kind in _expand(column):
                    lines.append(f"| `{cell}` | {kind} | {origin} |")
        else:
            lines += ["| Column | Type |", "|---|---|"]
            lines += [f"| `{cell}` | {kind} |" for cell, kind in schema.columns.items()]
    return "\n".join(lines) + "\n"


def table_schema(name: str) -> TableSchema:
    """Return a fresh ordered schema; raise ValueError for an unknown table name."""

    key: Tuple[str, ...]
    if name in _GRAINS:
        columns = {"entity_key": "string", "incomplete": "boolean"}
        columns.update(_grain_types(name))
        key = ("entity_key",)
    elif name in _LINKS or name == "exam_pathology":
        columns = {"source_key": "string", "target_key": "string"}
        key = ("source_key", "target_key")
    elif name == "values":
        columns = {"kind": "string", "entity_key": "string", "field": "string", "value": "scalar"}
        key = ("kind", "entity_key", "field")
    elif name == "unresolved":
        columns = {"record_key": "string", "address": "string", "kind": "string", "reason": "string",
                   "patient_id": "string", "accession_number": "string", "incomplete": "boolean",
                   "assessment": "string", "assessment_meaning": "string", "recommendation": "string",
                   "recommendation_meaning": "string", "performed_date": "datetime", "procedure_type": "string",
                   "procedure_type_meaning": "string", "laterality": "string", "severity": "scalar",
                   "report_documented_date": "datetime"}
        columns.update(finding_number="string", reported_laterality="string")
        # The registry columns follow, typed as in ``registry``; record_id
        # keeps its later appended position in this table.
        columns.update({field: kind for field, kind in _grain_types("registry").items() if field != "record_id"})
        # Later additions are appended so earlier column positions stay stable.
        columns.update(raw_severity="scalar")
        for field in _FINDING_DESCRIPTORS:
            columns.update({field: "string", field + "_meaning": "string"})
        columns.update(record_id="string")
        for field in _PATHOLOGY_DESCRIPTORS:
            columns.update({field: "string", field + "_meaning": "string"})
        key = ("record_key",)
    elif name == "unresolved_values":
        columns = {"record_key": "string", "field": "string", "value": "scalar"}
        key = ("record_key", "field")
    elif name == "issues":
        columns = {"issue_key": "string", "kind": "string", "entity_key": "string", "field": "string",
                   "code": "string", "message": "string", "severity": "string", "context": "string"}
        key = ("issue_key",)
    else:
        raise ValueError(f"Unknown projection table {name!r}; valid names: {', '.join(TABLE_NAMES)}")
    return TableSchema(name, MappingProxyType(columns), key)


def _canonical(value: Any) -> Any:
    if is_null_scalar(value):
        return ["NoneType", None]
    # Type tags prevent semantic key collisions (e.g. text '1' versus integer 1).
    if isinstance(value, Code):
        return ["code", sorted(set(value.tokens)) if value.tokens else value.code]
    if isinstance(value, Enum):
        return [type(value).__name__, _canonical(value.value)]
    if isinstance(value, (datetime, date)):
        return [type(value).__name__, value.isoformat()]
    if is_dataclass(value) and not isinstance(value, type):
        return [type(value).__name__, [[f.name, _canonical(getattr(value, f.name))] for f in fields(value)]]
    if isinstance(value, Mapping):
        return ["map", sorted([[_encode(k), _canonical(v)] for k, v in value.items()])]
    if isinstance(value, (tuple, list, set, frozenset)):
        items = [_canonical(v) for v in value]
        if isinstance(value, (set, frozenset)):
            items.sort(key=lambda v: json.dumps(v, sort_keys=True))
        return [type(value).__name__, items]
    if value is None or isinstance(value, (str, bool, int, float)):
        return [type(value).__name__, value]
    raise TypeError("Projection requires serializable semantic keys/values, got " + type(value).__name__)


def _encode(value: Any) -> str:
    return json.dumps(_canonical(value), ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _scalar(value: Any) -> Scalar:
    if is_null_scalar(value):
        return None
    if isinstance(value, Enum):
        return _scalar(value.value)
    if isinstance(value, Code):
        return ",".join(sorted(set(value.tokens))) if value.tokens else value.code
    if value is None or isinstance(value, (str, bool, int, float, datetime)):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    return _encode(value)


def _leaves(value: Any, path: str = "") -> Iterable[Tuple[str, Scalar]]:
    if isinstance(value, Code):
        yield path, _scalar(value)
        yield path + "_meaning", value.meaning
    elif isinstance(value, Enum):
        yield path, _scalar(value)
    elif is_dataclass(value) and not isinstance(value, type):
        for f in fields(value):
            if f.name not in {"source", "metadata", "payload"}:
                yield from _leaves(getattr(value, f.name), path + "/" + f.name)
    elif isinstance(value, Mapping):
        for k in sorted(value, key=str):
            if k not in {"metadata", "source"}:
                escaped = str(k).replace("~", "~0").replace("/", "~1")
                yield from _leaves(value[k], path + "/" + escaped)
    elif isinstance(value, (list, tuple, set, frozenset)):
        values = sorted(value, key=_encode) if isinstance(value, (set, frozenset)) else value
        for index, item in enumerate(values):
            yield from _leaves(item, path + "/" + str(index))
    else:
        yield path, _scalar(value)


def _date(value: Any) -> Optional[datetime]:
    """Parse with the shared D2 grammar to naive UTC, within pandas nanosecond bounds."""

    result = parse_clinical_date(value)
    if result is None:
        return None
    # Keep identical records/DataFrame semantics within nanosecond pandas bounds.
    return result if datetime(1678, 1, 1) <= result < datetime(2262, 1, 1) else None


def _code_fields(row: Dict[str, Any], name: str, value: Any) -> None:
    row[name] = _scalar(value)
    row[name + "_meaning"] = value.meaning if isinstance(value, Code) else None


def _entity_row(entity: Any, table: str, exam_at: Callable[[str], Any], key: str) -> Dict[str, Any]:
    columns = _grain_columns(table)
    row = {c.name: getattr(entity, c.name, None) for c in columns if c.shape == "plain"}
    row.update(entity_key=key, incomplete=False)
    if table in {"procedures", "pathology"}:
        identity = entity.identity
        if table == "pathology" and isinstance(identity, tuple) and len(identity) in (2, 3) and identity[0] == "procedure":
            identity = identity[1]
        if hasattr(identity, "patient_id"):
            for name in ("patient_id", "performed_date", "procedure_type", "laterality"):
                row[name] = getattr(identity, name, None)
        else:
            row["patient_id"] = entity._scope_patient_id()
            if isinstance(identity, tuple) and len(identity) == 2:
                row["record_id"] = identity[1]
    if table in {"findings", "rois"}:
        exam = entity.exam if table == "findings" else (entity.image.exam if entity.image is not None else None)
        row["patient_id"] = exam.patient_id if exam is not None else None
        if table == "rois":
            row["accession_number"] = entity.image.accession_number if entity.image is not None else None
        row["incomplete"] = exam is None or exam.patient_id is None
    if table == "exams":
        row["incomplete"] = entity.patient_id is None
    if table == "pathology":
        row["incomplete"] = row.get("performed_date") is None or row.get("laterality") is None
    if table == "images":
        row["incomplete"] = entity.accession_number is None or exam_at(entity.accession_number) is None
        alignment = entity.alignment
        if alignment is not None:
            row.update(alignment_chest_wall=alignment.chest_wall.value, alignment_superior=alignment.superior.value)
    if table == "registry":
        row["diagnosis_date"] = entity.payload.get("diagnosis_date")
    if table == "findings":
        row["source_finding_number"] = entity.source_finding_number
        position = entity.anatomical_position
        if position is not None:
            row.update(quadrant_ml=position.quadrant.ml, quadrant_si=position.quadrant.si,
                       depth=position.quadrant.depth, clock_hour=position.clock_position.hour if position.clock_position else None,
                       location_category=position.location_category, distance_from_nipple_cm=position.distance_from_nipple_cm)
    for column in columns:
        if column.shape == "pair":
            pair = getattr(entity, column.name, None)
            if pair is not None:
                row.update({column.name + "_row": pair[0], column.name + "_column": pair[1]})
        if column.shape != "code":
            continue
        name = column.name
        value = row.get(name, getattr(entity, name, None))
        if table == "pathology" and name.startswith("descriptor_"):
            value = _descriptor_slot(entity.descriptors, name)
        if table == "findings":
            value = (getattr(entity.interpretation, name, None) if name in {"assessment", "recommendation"}
                     else entity.descriptors.get(name))
        _code_fields(row, name, value)
    if table == "rois":
        for prefix, box in (("", entity.coordinates), ("source_", entity.source_coordinates)):
            if box is not None:
                values = box.as_tuple() if hasattr(box, "as_tuple") else box
                names = ("y_min", "x_min", "y_max", "x_max") if prefix else ("y_min", "x_min", "y_stop", "x_stop")
                row.update(zip((prefix + n for n in names), values))
    return row


def _descriptor_slot(descriptors: Any, name: str) -> Any:
    """Return the pathology descriptor supplied in source slot ``descriptor_<i>``."""

    slot = int(name.split("_")[1])
    return next((d.descriptor for d in descriptors if d.source_ordinal == slot), None)


def _issue_row(issue: Issue, kind: Optional[str] = None, key: Optional[str] = None) -> Dict[str, Scalar]:
    context = issue.context
    if key is None and issue.subject is not None:
        # The loader states which entity an issue concerns (Issue.subject).
        kind, key = issue.subject[0], _encode(issue.subject[1])
    row: Dict[str, Scalar] = dict(kind=kind, entity_key=key, field=_scalar(context.get("field")),
                                 code=issue.code, message=issue.message, severity=issue.severity.value,
                                 context=_encode(dict(context)))
    row["issue_key"] = _encode(row)
    return row


def source_request(
    names: Iterable[str], source_columns: SourceColumns, spaces: Optional[Iterable[Space]], *, strict: bool,
) -> Union[bool, Tuple[str, ...]]:
    """Validate ``source_columns=``/``spaces=`` for ``names``; return True, False or the column names.

    ``strict`` (``records`` and ``table``) rejects raw columns on a table that
    is not an entity grain; ``tables`` adds them to its grain tables only.
    """

    if isinstance(source_columns, str):
        raise TypeError("source_columns= takes True or a collection of source column names, "
                        f"such as ({source_columns!r},), not a string")
    request: Union[bool, Tuple[str, ...]]
    if isinstance(source_columns, bool):
        request = source_columns
    else:
        request = tuple(source_columns)
        if not all(isinstance(column, str) for column in request):
            raise TypeError("source_columns= names must be strings")
    if request is False:
        if spaces is not None:
            raise ValueError("spaces= selects the identity spaces of source_columns=; pass source_columns too")
        return False
    projection_spaces(spaces, None)  # Validate spaces before any projection work.
    if strict:
        for name in names:
            if name not in _GRAINS:
                raise ValueError(f"source_columns= applies to entity grain tables ({', '.join(_GRAINS)}), not {name!r}")
    return request


def _raw_cell(value: Any) -> Scalar:
    """One ``src.<column>`` cell: a JSON-safe raw value, or its JSON text when not a scalar."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, ensure_ascii=False)


def _add_source_columns(
    pairs: List[Tuple[Dict[str, Scalar], Dict[str, Any]]], request: Union[bool, Tuple[str, ...]],
) -> None:
    """Append ``src.<column>`` cells, the same columns in the same order on every row."""

    names = (tuple(dict.fromkeys(column for _, raw in pairs for column in raw)) if request is True
             else request if isinstance(request, tuple) else ())
    for row, raw in pairs:
        row.update({SOURCE_PREFIX + column: _raw_cell(raw.get(column)) for column in names})


def project(
    graph: DatasetGraph,
    requested: Optional[Tuple[str, ...]] = None,
    members: Optional[Iterable[Any]] = None,
    source_columns: Union[bool, Tuple[str, ...]] = False,
    spaces: Optional[Iterable[Space]] = None,
) -> Dict[str, List[Dict[str, Scalar]]]:
    """Build a fresh snapshot with no mutation or pandas import.

    ``members`` restricts every table to those entities of ``graph``: rows of
    other entities, links resolved to them, unresolved records not addressed
    to a member and issues about non-members are left out. None projects the
    whole graph. ``source_columns`` (validated by ``source_request``) appends
    ``src.<column>`` cells to the requested grain tables, filtered by
    ``spaces`` as ``SourceValues.to_dict`` filters them.
    """

    from embed_data_graph.clinical.incomplete import UnkeyedFinding
    from embed_data_graph.clinical.incomplete import UnkeyedRegistryEntry, UnresolvedClinicalRecord

    if members is None:
        def included(entity: Any) -> bool:
            return True
        unresolved_records: Mapping[Any, Any] = graph.unresolved_records
        load_issues: Tuple[Issue, ...] = graph.load_issues
    else:
        chosen = list(members)
        member_ids = {id(entity) for entity in chosen}

        def included(entity: Any) -> bool:
            return id(entity) in member_ids
        unresolved_records = graph._unresolved_for(chosen)
        load_issues = graph._issues_for(chosen, unresolved_records)

    def exam_at(accession: str) -> Any:
        exam = graph.exam(accession)
        return exam if exam is not None and included(exam) else None

    names: Tuple[str, ...] = TABLE_NAMES
    output: Dict[str, List[Dict[str, Scalar]]] = {name: [] for name in names}
    wanted = set(names if requested is None else requested)
    schemas = {name: table_schema(name) for name in names}
    diagnostics = [_issue_row(issue) for issue in load_issues
                   if "unresolved_record" not in issue.context] if "issues" in wanted else []
    unresolved_issues: Dict[str, Dict[str, List[Issue]]] = {}
    for issue in load_issues if "issues" in wanted else ():
        if "unresolved_record" in issue.context:
            address_key = _encode(issue.context["unresolved_address"])
            record_marker = _encode(issue.context["unresolved_record"])
            unresolved_issues.setdefault(address_key, {}).setdefault(record_marker, []).append(issue)
    def normalize(row: Dict[str, Any], table: str, applicable_dates: Optional[Tuple[str, ...]] = None) -> Dict[str, Scalar]:
        # Projection only converts cells; unreadable dates were reported at
        # load (value_parse) and project as null.
        normalized: Dict[str, Scalar] = {}
        for name, dtype in schemas[table].columns.items():
            value = row.get(name)
            if dtype == "datetime":
                applicable = applicable_dates is None or name in applicable_dates
                normalized[name] = _date(value) if applicable else None
            else:
                cell = _scalar(value)
                normalized[name] = str(cell) if dtype == "string" and cell is not None else cell
        return normalized

    # Canonical key text of each projected entity, encoded once per call and
    # shared by its grain row, values and link rows. Keyed by object identity:
    # the entities stay alive for the call, and equal keys of different types
    # (1 and 1.0) must not share an encoding.
    encoded_keys: Dict[int, str] = {}

    def key_of(entity: Any) -> str:
        key = encoded_keys.get(id(entity))
        if key is None:
            key = encoded_keys[id(entity)] = _encode(entity.key)
        return key

    for table, kind in _GRAINS.items():
        if table not in wanted and "values" not in wanted:
            continue
        raw_pairs: List[Tuple[Dict[str, Scalar], Dict[str, Any]]] = []
        for entity in graph._values(kind):
            if not included(entity):
                continue
            key = key_of(entity)
            if table in wanted:
                grain_row = normalize(_entity_row(entity, table, exam_at, key), table)
                output[table].append(grain_row)
                if source_columns:
                    raw_pairs.append((grain_row, entity.source_values.to_dict(spaces=spaces)))
            if "values" not in wanted:
                continue
            data = entity._to_dict_data()
            omitted = {"metadata", "source", "sources", "unkeyed_findings", "invalid_accession_records", "unresolved_clinical_records", "unkeyed_registry_entries",
                       "registry_group_references"}
            omitted.update(field for source, field, _ in _LINKS.values() if source == kind)
            for field, value in _leaves({k: v for k, v in data.items() if k not in omitted}):
                output["values"].append(dict(kind=kind, entity_key=key, field=field, value=value))
        if source_columns and table in wanted:
            _add_source_columns(raw_pairs, source_columns)
    for table, (kind, field, _) in _LINKS.items():
        if table not in wanted:
            continue
        for entity in graph._values(kind):
            if not included(entity):
                continue
            targets = set(getattr(entity, field))
            if table == "pathology_findings" and entity.finding_key is not None:
                # A procedure x finding bundle (D-b) names its finding in its
                # key, as the MagView row supplied it: link it like an
                # explicit reference so the table matches finding.pathology.
                targets.add(entity.finding_key)
            if table == "exam_registry":
                # A group pointer lists its member entries, else stays as the pointer.
                for group in entity.registry_group_references:
                    members = [item.key for item in graph._resolve_reference("registry_group", group) if included(item)]
                    targets.update(members or (group,))
            source = key_of(entity)
            for target in targets:
                output[table].append(dict(source_key=source, target_key=_encode(target)))

    if "exam_pathology" in wanted:
        # Resolved, not supplied: exactly exam.pathology (pathology attached
        # to the exam, to its procedures or to its findings), once per pair.
        for exam in graph._values("exam"):
            if not included(exam):
                continue
            source = key_of(exam)
            for item in exam.pathology:
                if included(item):
                    output["exam_pathology"].append(dict(source_key=source, target_key=key_of(item)))

    unresolved: List[Tuple[Any, Any, str, str]] = []
    include_unresolved = bool(wanted & {"unresolved", "unresolved_values", "issues"})
    for address, entries in (unresolved_records.items() if include_unresolved else ()):
        for entry in entries:
            record = entry.get("record")
            kind = getattr(record, "kind", entry.get("kind", "unknown"))
            unresolved.append((address, record, kind, entry.get("reason", "unresolved")))
    for patient in (graph.patients if include_unresolved else ()):
        if not included(patient):
            continue
        for record in patient.unkeyed_registry_entries:
            unresolved.append((("registry", ("patient", patient.patient_id)), record, "registry", "missing_registry_identity"))
    occurrences: Dict[str, int] = {}
    for address, record, kind, reason in unresolved:
        # Diagnostic occurrence IDs have no cross-load clinical identity promise.
        leaves = dict(_leaves(record))
        if hasattr(record, "payload") and kind == "registry":
            leaves.update(dict(_leaves(record.payload, "/payload")))
        base = _encode((address, leaves, kind, reason))
        occurrence = occurrences.get(base, 0)
        occurrences[base] = occurrence + 1
        # A fixed-length digest of the canonical record encoding (D4): opaque and
        # deterministic like before, but no longer the whole record repeated on
        # every unresolved_values row. unresolved.record_key,
        # unresolved_values.record_key and issues.entity_key all use this value.
        key = f"{hashlib.sha256(base.encode('utf-8')).hexdigest()[:32]}:{occurrence}"
        if "unresolved_values" in wanted:
            for field, value in leaves.items():
                output["unresolved_values"].append(dict(record_key=key, field=field, value=value))
        if not (wanted & {"unresolved", "issues"}):
            continue
        address_key = _encode(address)
        markers = unresolved_issues.get(address_key)
        if markers and hasattr(record, "to_dict"):
            for issue in markers.get(_encode(record.to_dict()), ()):
                diagnostics.append(_issue_row(issue, kind, key))
        if "unresolved" not in wanted:
            continue
        row = {name: getattr(record, name, None) for name in schemas["unresolved"].columns}
        row.update(record_key=key, address=address_key, kind=kind, reason=reason, incomplete=True)
        for part in address if isinstance(address, tuple) else ():
            if not isinstance(part, tuple) or len(part) != 2:
                continue
            if part[0] == "finding":
                accession, number = part[1]
                if row["finding_number"] is None:
                    row["finding_number"] = number
            elif part[0] == "exam":
                accession = part[1]
            else:
                continue
            if row["accession_number"] is None:
                row["accession_number"] = accession
            if row["patient_id"] is None:
                exam = exam_at(accession)
                row["patient_id"] = exam.patient_id if exam is not None else None
        applicable_dates: Tuple[str, ...] = ()
        if isinstance(record, UnresolvedClinicalRecord):
            applicable_dates = ("performed_date", "report_documented_date") if record.kind == "pathology" else ("performed_date",)
        elif isinstance(record, UnkeyedRegistryEntry):
            applicable_dates = ("diagnosis_date",)
            row["patient_id"] = address[1][1]
            # Match keyed registry projection: parse the original date rather
            # than the date property's truncated text; use typed code facts.
            row["diagnosis_date"] = record.payload.get("diagnosis_date")
            row["registry_id"] = record.payload.get("registry_id")
            for field in _REGISTRY_CODES:
                _code_fields(row, field, getattr(record, field))
        if isinstance(record, UnkeyedFinding):
            # Same typed descriptor columns and code normalization as findings.
            for field in _FINDING_DESCRIPTORS:
                _code_fields(row, field, record.descriptors.get(field))
        if isinstance(record, UnresolvedClinicalRecord) and record.kind == "pathology":
            # Same descriptor slots and code normalization as pathology.
            for field in _PATHOLOGY_DESCRIPTORS:
                _code_fields(row, field, _descriptor_slot(record.descriptors, field))
        interpretation = getattr(record, "interpretation", None)
        for name in ("assessment", "recommendation"):
            _code_fields(row, name, getattr(interpretation, name, None))
        _code_fields(row, "procedure_type", getattr(record, "procedure_type", None))
        output["unresolved"].append(normalize(row, "unresolved", applicable_dates))
    output["issues"] = list({row["issue_key"]: row for row in diagnostics}.values())
    output = {name: rows for name, rows in output.items() if name in wanted}
    for name, rows in output.items():
        keys = schemas[name].key
        rows.sort(key=lambda row: tuple(str(row[k]) for k in keys))
    return output


def require_pandas() -> Any:
    """Import optional pandas, or raise an ImportError that says how to get it."""

    try:
        import pandas as pd  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "DataFrame output needs pandas: install embed-data-graph[pandas] (pandas>=2.0), "
            "or use records(name), which returns the same rows without pandas"
        ) from exc
    return pd


def frames(graph: DatasetGraph, names: Optional[Iterable[str]] = None,
           members: Optional[Iterable[Any]] = None, *, source_columns: SourceColumns = False,
           spaces: Optional[Iterable[Space]] = None, strict: bool = False) -> Dict[str, DataFrame]:
    """DataFrames for ``names`` (default all) from one snapshot; see DatasetGraph.tables."""

    require_pandas()
    if isinstance(names, str):
        raise TypeError("names must be an iterable of table names, not one string; use table(name)")
    requested = tuple(dict.fromkeys(TABLE_NAMES if names is None else names))
    for name in requested:
        table_schema(name)
    request = source_request(requested, source_columns, spaces, strict=strict)
    rows = project(graph, requested, members, request, spaces)
    return {name: dataframe(rows[name], table_schema(name), _source_names(rows[name], request, name))
            for name in requested}


def _source_names(rows: List[Dict[str, Scalar]], request: Union[bool, Tuple[str, ...]], name: str) -> List[str]:
    if not request or name not in _GRAINS:
        return []
    if isinstance(request, tuple):
        return [SOURCE_PREFIX + column for column in dict.fromkeys(request)]
    return [column for column in rows[0] if column.startswith(SOURCE_PREFIX)] if rows else []


def dataframe(rows: List[Dict[str, Scalar]], schema: TableSchema, extra: Iterable[str] = ()) -> DataFrame:
    """Convert a projection table, importing optional pandas here only.

    ``extra`` names the ``src.<column>`` columns appended after the schema's,
    with object dtype.
    """

    pd = require_pandas()

    extra = list(extra)
    frame = pd.DataFrame.from_records(rows, columns=list(schema.columns) + extra)
    for name in extra:
        frame[name] = frame[name].astype(object)
    for name, dtype in schema.columns.items():
        if dtype == "datetime":
            frame[name] = pd.to_datetime(frame[name]).astype("datetime64[ns]")
        elif dtype in {"string", "integer", "number", "boolean"}:
            frame[name] = frame[name].astype({"string": "string", "integer": "Int64", "number": "Float64", "boolean": "boolean"}[dtype])
        else:
            frame[name] = frame[name].astype(object)
    return frame


__all__ = ["SOURCE_PREFIX", "Scalar", "SourceColumns", "TABLE_NAMES", "TableName", "TableSchema"]
