"""The level router: every source column is stored, raw, on the entity of its level.

After the adapters have resolved identity and registered entities, the router
walks each table's rows once more. For every column it asks the table's
``TableSpec`` for the column's level, finds the entity the row names at that
level, and stores the cell exactly as read (before the identity-space rewrite,
after unrequested original-space columns were dropped) in one ``Segment`` per
``(table, release)`` on that entity.

Rules
-----
* Several rows of one table that reach one entity combine column by column:
  equal values merge (spellings of one value too: ``raw_values_agree``), a supplied null yields to a populated value, and
  different populated values are kept as a ``Conflict`` with every candidate.
* ``refresh`` replaces the entity's segment for ``(table, release)``;
  ``merge`` combines the new rows with that segment's values.
* A row whose entity at a level is missing (no finding number, unresolved
  pathology, a ROI row) stores those columns on the nearest entity it does
  name: the table's default level, its fallback level (MagView: the exam),
  then image, finding, exam and patient. Nothing is dropped while the row
  names any entity.
* ``patient@exam`` columns go on the exam the row names, else the patient.
* History and body-measurement rows have no entity of their own and several
  rows per patient; their history- and measurement-level columns are not
  routed (their patient-level key columns are).

``route_values`` also returns, for every entity it wrote to, the values this
load's rows supplied per table (without the values a merge kept from the
segment it replaced). Typed views parse those (``_views``).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from embed_data_graph.core.source import Issue
from embed_data_graph.core.parsers import identifier, is_null_scalar
from embed_data_graph.core.source_store import (
    ABSENT,
    Conflict,
    LayoutPool,
    Provenance,
    Segment,
    put_segment,
    raw_values_agree,
)
from embed_data_graph.sources.embed._image_identity import resolve_image
from embed_data_graph.sources.embed.issue_codes import issue
from embed_data_graph.sources.embed.specs import ColumnLevel, TableSpec

Touched = Dict[int, Tuple[Any, Dict[str, Dict[str, Any]]]]
"""Entity id to ``(entity, {table: {column: raw value this load supplied}})``."""

# Levels whose rows have no entity of their own; their columns stay unrouted.
_UNROUTED_LEVELS = frozenset({"history", "measurement"})
# Tables whose spec maps every documented column; an unlisted column there is
# worth reporting. Other specs list only key, date and age columns, so their
# unlisted columns are expected at the default level.
_FULLY_MAPPED = frozenset({"magview"})
_ROLE_LEVELS: Dict[str, ColumnLevel] = {"patient_id": "patient", "accession": "exam", "finding_number": "finding"}
_PARENT_ORDER: Tuple[ColumnLevel, ...] = ("image", "finding", "exam", "patient")


_PLAIN = frozenset({str, int, bool, type(None)})


def _raw(value: Any) -> Any:
    """A null scalar (NaN, NA, NaT) is stored as None; anything else as read."""

    kind = type(value)
    if kind in _PLAIN:
        return value
    if kind is float:
        return None if value != value else value
    return None if is_null_scalar(value) else value


def _combine(store: Dict[str, Any], column: str, value: Any) -> None:
    existing = store.get(column, ABSENT)
    if existing is ABSENT or existing is None:
        store[column] = value
        return
    if value is None:
        return
    if isinstance(existing, Conflict):
        if not any(raw_values_agree(column, value, seen) for seen in existing.candidates):
            store[column] = Conflict((*existing.candidates, value))
        return
    if existing is not value and not raw_values_agree(column, existing, value):
        store[column] = Conflict((existing, value))


class _Router:
    """Routes one load's rows; one instance per ``load_embed`` call."""

    def __init__(self, graph: Any, columns: Mapping[str, Any], release: Optional[str],
                 source_scope: str, load: int, merge: bool) -> None:
        self.graph = graph
        self.columns = columns
        self.release = release
        self.source_scope = source_scope
        self.load = load
        self.merge = merge
        self.pool = LayoutPool()
        self.touched: Touched = {}
        self._split: Optional[Dict[Tuple[str, str], List[Any]]] = None

    # -- entity lookup -------------------------------------------------------

    def _split_findings(self) -> Dict[Tuple[str, str], List[Any]]:
        if self._split is None:
            self._split = {}
            for finding in self.graph.findings:
                if finding.source_finding_number is not None:
                    self._split.setdefault((finding.accession_number, finding.source_finding_number),
                                           []).append(finding)
        return self._split

    def _finding(self, accession: Optional[str], number: Optional[str], side: Any) -> Any:
        if accession is None or number is None:
            return None
        found = self.graph.get("finding", (accession, number))
        if found is not None:
            return found
        candidates = self._split_findings().get((accession, number), [])
        side_text = identifier(side)
        matching = [f for f in candidates if side_text is not None and f.laterality.value == side_text.upper()]
        return matching[0] if len(matching) == 1 else None

    def _lookups(self, table: str, spec: TableSpec) -> Dict[str, Callable[[Mapping[str, Any]], Any]]:
        bound = self.columns
        g = self.graph
        own = bound[table]
        identity_map = bound["magview"] if table == "magview" else own

        def column(name: str, mapping: Mapping[str, Optional[str]] = identity_map) -> Callable[[Mapping[str, Any]], Optional[str]]:
            physical = mapping.get(name) if name in mapping else None
            return (lambda row: identifier(row.get(physical))) if physical else (lambda row: None)

        patient_id, accession = column("patient_id"), column("accession")
        lookups: Dict[str, Callable[[Mapping[str, Any]], Any]] = {
            "patient": lambda row: (pid := patient_id(row)) is not None and g.patient(pid) or None,
            "exam": lambda row: (acc := accession(row)) is not None and g.exam(acc) or None,
        }
        lookups["patient@exam"] = lambda row: lookups["exam"](row) or lookups["patient"](row)
        if "finding" in spec.keys:
            number = column("finding_number")
            side_column = bound["findings"].get("laterality")
            lookups["finding"] = lambda row: self._finding(accession(row), number(row),
                                                           row.get(side_column) if side_column else None)
        if "procedure" in spec.keys or "pathology" in spec.keys:
            from embed_data_graph.sources.embed._procedures_pathology import normalize_procedure

            procedure_columns = bound["procedures"] if table == "magview" else own
            pathology_columns = bound["pathology"] if table == "magview" else own
            record_id = column("record_id", pathology_columns)
            pathology_patient = column("patient_id", pathology_columns)
            cache: Dict[int, Any] = {}

            def procedure(row: Mapping[str, Any]) -> Any:
                key = id(row)
                if key not in cache:
                    found, _ = normalize_procedure(row, procedure_columns)
                    cache.clear()
                    cache[key] = found
                return cache[key]

            def procedure_entity(row: Mapping[str, Any]) -> Any:
                found = procedure(row)
                return None if found is None else g.get("procedure", found.identity)

            def pathology_entity(row: Mapping[str, Any]) -> Any:
                rid, pid = record_id(row), pathology_patient(row)
                if rid is not None:
                    return g.get("pathology", (pid, rid)) if pid is not None else None
                found = procedure(row) if pathology_columns is procedure_columns else \
                    normalize_procedure(row, pathology_columns)[0]
                if found is None:
                    return None
                return g.get("pathology", ("procedure", found.identity))

            lookups["procedure"] = procedure_entity
            lookups["pathology"] = pathology_entity
        if "registry" in spec.keys:
            record = column("record_id")
            group = column("registry_id")

            def registry_entity(row: Mapping[str, Any]) -> Any:
                if (pid := patient_id(row)) is None or (rid := record(row)) is None:
                    return None
                found = g.registry_record_entries(pid, rid)
                if len(found) <= 1:
                    return found[0] if found else None
                # One tumor number in several groups (#60): the row's group decides.
                return g.get("registry", (pid, rid) if (gid := group(row)) is None else (pid, rid, gid))

            lookups["registry"] = registry_entity
        if "image" in spec.keys:
            image_columns = own if own.get("source_path") else bound["images"]
            path = column("source_path", image_columns)
            image_id = column("image_id", image_columns)
            sop_uid = column("source_sop_instance_uid", image_columns)

            def image(row: Mapping[str, Any]) -> Any:
                # The image adapter's own resolution (_image_identity), so a row's
                # routed values land on the image its other facts went to.
                return resolve_image(g, image_id=image_id(row), sop=sop_uid(row), path=path(row)).image

            lookups["image"] = image
        return lookups

    # -- routing -------------------------------------------------------------

    def route_table(self, table: str, rows: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
                    spaces: Mapping[str, Optional[str]], partners: Mapping[str, str],
                    issues: List[Issue], placed: Optional[Sequence[Any]] = None) -> None:
        """Store every routed column of ``rows`` (pairs of key row, raw row).

        ``placed``, aligned with ``rows``, is the image each row was placed on
        by the image adapter; it replaces the image lookup for those rows.
        """

        if not rows:
            return
        resolved = self.columns[table]
        spec: TableSpec = resolved.spec
        lookups = self._lookups(table, spec)
        reachable = spec.keys
        order: List[ColumnLevel] = []
        for candidate in (spec.default_level, spec.fallback_level, *_PARENT_ORDER):
            if candidate is not None and candidate in reachable and candidate in lookups and candidate not in order:
                order.append(candidate)

        bound_levels = self._bound_levels(table, spec)
        column_levels: Dict[str, Optional[ColumnLevel]] = {}
        column_spaces: Dict[str, Optional[str]] = {}
        unlisted: List[str] = []
        table_columns: List[str] = []

        def level_of(column: str) -> Optional[ColumnLevel]:
            found = column_levels.get(column, ABSENT)
            if found is not ABSENT:
                return found  # type: ignore[return-value]
            named = partners.get(column, column)
            rule = spec.rule_for(named)
            level: Optional[ColumnLevel] = rule.level if rule is not None else bound_levels.get(named)
            if level is None:
                level = spec.default_level
                if column == named:
                    unlisted.append(column)
            if level in _UNROUTED_LEVELS:
                level = None
            column_levels[column] = level
            space = spaces.get(column)
            column_spaces[column] = space if space is not None or rule is None else rule.space
            table_columns.append(column)
            return level

        stores: Dict[int, Tuple[Any, Dict[str, Any], Dict[str, Any]]] = {}
        plans: Dict[Tuple[str, ...], Tuple[Tuple[ColumnLevel, Tuple[str, ...]], ...]] = {}
        for position, (key_row, raw_row) in enumerate(rows):
            direct: Dict[ColumnLevel, Any] = {} if placed is None else {"image": placed[position]}
            entities: Dict[ColumnLevel, Any] = {}

            def lookup(level: ColumnLevel) -> Any:
                if level not in direct:
                    find = lookups.get(level)
                    direct[level] = find(key_row) if find is not None else None
                return direct[level]

            def entity_at(level: ColumnLevel) -> Any:
                if level not in entities:
                    found = lookup(level)
                    for fallback in order:
                        if found is not None:
                            break
                        found = lookup(fallback)
                    entities[level] = found
                return entities[level]

            shape = tuple(raw_row)
            plan = plans.get(shape)
            if plan is None:
                grouped: Dict[ColumnLevel, List[str]] = {}
                for column in shape:
                    level = level_of(column)
                    if level is not None:
                        grouped.setdefault(level, []).append(column)
                plan = tuple((level, tuple(names)) for level, names in grouped.items())
                plans[shape] = plan
            for level, names in plan:
                entity = entity_at(level)
                if entity is None:
                    continue
                entry = stores.get(id(entity))
                if entry is None:
                    seed = self._seed(entity, table)
                    if not seed:
                        # The common case: the entity's first row in this load.
                        values = {name: _raw(raw_row[name]) for name in names}
                        stores[id(entity)] = (entity, values, values)
                        continue
                    entry = (entity, seed, {})
                    stores[id(entity)] = entry
                _, store, fresh = entry
                for name in names:
                    value = _raw(raw_row[name])
                    _combine(store, name, value)
                    if fresh is not store:
                        _combine(fresh, name, value)

        provenance = Provenance(table, self.release, self.source_scope, self.load)
        layouts: Dict[Tuple[str, ...], Tuple[Tuple[str, Optional[str]], ...]] = {}
        for entity, values, fresh in stores.values():
            self.touched.setdefault(id(entity), (entity, {}))[1][table] = fresh
            names = tuple(values)
            layout = layouts.get(names)
            if layout is None:
                layout = self.pool.layout([(name, column_spaces.get(name)) for name in names])
                layouts[names] = layout
            segment = Segment(provenance, layout, tuple(values.values()))
            object.__setattr__(entity, "_source_segments", put_segment(entity._source_segments, segment))

        if unlisted and table in _FULLY_MAPPED:
            issues.append(issue(
                "default_level_columns", f"{len(unlisted)} {table} columns have no level rule and are stored at "
                f"the default level {spec.default_level!r}", subject=None,  # A table, not an entity.
                context={"table": table, "level": spec.default_level, "columns": tuple(unlisted)}))

    def _bound_levels(self, table: str, spec: TableSpec) -> Dict[str, ColumnLevel]:
        """Levels of columns the spec does not list but ``columns=`` binds.

        A renamed identity column takes its role's level; a MagView column
        bound to a narrow table's field takes that table's level.
        """

        grains: Tuple[Tuple[str, Optional[ColumnLevel]], ...] = ((table, None),)
        if table == "magview":
            grains += (("patients", "patient"), ("exams", "exam"), ("findings", "finding"),
                       ("procedures", "procedure"), ("pathology", "pathology"))
        found: Dict[str, ColumnLevel] = {}
        for name, grain_level in grains:
            for semantic, physical in self.columns[name].items():
                if physical is None or physical in found or spec.rule_for(physical) is not None:
                    continue
                level = _ROLE_LEVELS.get(semantic, grain_level)
                if level == "exam" and "exam" not in spec.keys:
                    level = "patient@exam"
                if level is not None and level in spec.keys:
                    found[physical] = level
        return found

    def _seed(self, entity: Any, table: str) -> Dict[str, Any]:
        if not self.merge:
            return {}
        for segment in entity._source_segments:
            if segment.scope == (table, self.release):
                return {column: value for (column, _), value in segment.items()}
        return {}


def route_values(graph: Any, columns: Mapping[str, Any], tables: Mapping[str, Sequence[Any]],
                 raw_rows: Mapping[str, Mapping[int, Mapping[str, Any]]],
                 spaces: Mapping[str, Tuple[Mapping[str, Optional[str]], Mapping[str, str]]],
                 *, release: Optional[str], source_scope: str, load: int, merge: bool,
                 issues: List[Issue], placed_images: Optional[Mapping[str, Mapping[int, Any]]] = None) -> Touched:
    """Store every routed column of every loaded table on its level's entity.

    Parameters
    ----------
    graph : DatasetGraph
        The graph the adapters loaded into; entities gain segments in place.
    columns : mapping of str to ResolvedTable
        This load's bindings and specs.
    tables : mapping of str to list of _InputRow
        Rows that reached the adapters, with identity-resolved mappings.
    raw_rows : mapping of str to {ordinal: mapping}
        Each row as read (after the unrequested-space drop, before rewrite).
    spaces : mapping of str to (column spaces, original-to-anonymized partners)
        Per-table identity-space classification.
    release, source_scope, load, merge
        Provenance and mode of this load.
    issues : list of Issue
        Receives ``default_level_columns``.
    placed_images : mapping of str to {ordinal: image}, optional
        The image the image adapter placed each row of a table on. Those rows
        route their image-level values to that image instead of looking it up
        again; a row the adapter did not place routes nothing to an image.

    Returns
    -------
    dict
        Entity id to ``(entity, {table: {column: raw value}})`` for every
        entity written to: the values this load's rows supplied, combined per
        column like the stored segment but without values a merge kept.
    """

    router = _Router(graph, columns, release, source_scope, load, merge)
    for table, rows in tables.items():
        if not rows:
            continue
        raw = raw_rows.get(table, {})
        column_spaces, partners = spaces.get(table, ({}, {}))
        pairs = [(row.mapping, raw.get(row.ordinal, row.mapping)) for row in rows]
        placements = (placed_images or {}).get(table)
        placed = None if placements is None else [placements.get(row.ordinal) for row in rows]
        router.route_table(table, pairs, column_spaces, partners, issues, placed=placed)
    return router.touched
