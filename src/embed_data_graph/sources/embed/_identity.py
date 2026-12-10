"""Identity-space resolution for one ``load_embed`` call.

Runs before the grain adapters, on the materialized rows:

1. Classify each table's columns (``spaces.classify_columns``) and report
   ambiguous pairs and table versions.
2. Leave original-space columns out unless ``orig`` is requested; a ``phi``
   table without ``orig`` raises.
3. Decide, for every bound column, which physical column holds the value in
   the graph's primary space and which holds the paired secondary value.
4. Learn identifier pairs from rows where both sides are populated (the
   anonymizer writes a placeholder where the original is null, so a
   one-sided value never teaches a pair).
5. Rewrite rows so each bound column holds its primary-space value. A value
   present only in the secondary space resolves through learned pairs (this
   call's, then the graph's); otherwise the field is left out and the row
   gets ``missing_primary_identity``.

After the adapters ran, ``apply_space_pairs`` stores the learned pairs on the
entities as their secondary-space ``SpaceIds``. An image's secondary
identifiers come from the rows the image adapter placed on it, whatever its
``identity_basis``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Optional

from embed_data_graph.core.identity import Space, SpaceIds, check_space, other_space
from embed_data_graph.core.source import Issue
from embed_data_graph.sources.embed.issue_codes import issue
from embed_data_graph.sources.embed.spaces import SITE_MRN_COLUMNS, TableSpaces, TableVersion, classify_columns
from embed_data_graph.sources.embed._values import cell, identifier

# Bound fields whose values are identifiers that pairs can translate. An
# image is paired by its SOP Instance UID column, never by its file path.
_IDENTITY_KINDS = {"patient_id": "patient", "accession": "exam", "source_sop_instance_uid": "image"}
_ROLE = {"patient": "patient_id", "exam": "accession", "image": "sop_instance_uid"}
_INDEX = {"patient": "patient", "exam": "exam", "image": "sop"}
# Image fields stored on the secondary SpaceIds, each read from its own
# column's partner in the other space.
_IMAGE_FACTS = {"source_path": "paths", "study_instance_uid": "study_instance_uid",
                "series_instance_uid": "series_instance_uid"}
_IMAGE_TABLES = frozenset({"images", "rois"})
_MAGVIEW_GRAINS = ("patients", "exams", "findings", "procedures", "pathology", "magview")


@dataclass(frozen=True)
class _Slot:
    """One bound column of one table and where its primary value is read."""

    column: str
    kind: Optional[str]
    read: Optional[str]
    secondary: Optional[str]
    # For an image fact (_IMAGE_FACTS): its role and the column holding the
    # secondary-space value, when the table has one.
    fact: Optional[str] = None
    other: Optional[str] = None


@dataclass
class SpacePlan:
    """Pairs learned in one call, applied to entities after the adapters."""

    secondary: Space
    learn: bool
    pairs: dict[str, dict[str, set[str]]] = field(default_factory=lambda: {kind: {} for kind in _ROLE})
    # (table, ordinal) of an image or ROI row -> role -> the secondary value
    # that row names. Grouped after loading by the image each row was placed
    # on, so an image of any identity basis gets its own rows' facts.
    image_rows: dict[tuple[str, int], dict[str, str]] = field(default_factory=dict)
    # For the level router: each row as read (after the unrequested-space
    # drop, before the rewrite) by ordinal, and each table's column spaces
    # with its original-to-anonymized partner names.
    raw_rows: dict[str, dict[int, Any]] = field(default_factory=dict)
    table_spaces: dict[str, tuple[Mapping[str, Optional[str]], dict[str, str]]] = field(default_factory=dict)
    # For typed views: a bound non-identity column whose value this graph's
    # primary space reads from another column (its partner), or from none.
    read_columns: dict[str, dict[str, Optional[str]]] = field(default_factory=dict)

    def reverse(self, kind: str) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for primary, secondaries in self.pairs[kind].items():
            for secondary in secondaries:
                result.setdefault(secondary, set()).add(primary)
        return result


def requested_spaces(spaces: Optional[Iterable[Space]], primary: Space) -> frozenset[Space]:
    """Validate ``spaces=``; None reads the primary space plus ``anon``."""

    if spaces is None:
        return frozenset({primary, "anon"})
    if isinstance(spaces, str):
        raise TypeError("spaces must be an iterable of space names, such as ('anon', 'orig')")
    chosen = frozenset(check_space(space) for space in spaces)
    if primary not in chosen:
        raise ValueError(f"spaces must include the graph's primary space {primary!r}; "
                         "load original-space keys with into=DatasetGraph(primary_space='orig')")
    return chosen


def resolve_spaces(
    materialized: Mapping[str, list[Any]],
    graph: Any,
    column_maps: Mapping[str, Mapping[str, Optional[str]]],
    explicit: Mapping[str, Mapping[str, Optional[str]]],
    requested: frozenset[Space],
    table_versions: Optional[Mapping[str, TableVersion]],
    phi_pairs: Optional[Mapping[str, Mapping[str, Optional[str]]]],
    issues: list[Issue],
) -> tuple[dict[str, list[Any]], SpacePlan]:
    """Classify, filter and rewrite every table's rows; see the module docstring."""

    versions = _per_table("table_versions", table_versions, materialized)
    overrides = _per_table("phi_pairs", phi_pairs, materialized)
    primary: Space = graph.primary_space
    plan = SpacePlan(other_space(primary), other_space(primary) in requested)
    read_phi = False
    classified: dict[str, tuple[TableSpaces, list[str]]] = {}
    for table, rows in materialized.items():
        if not rows and table not in versions and table not in overrides:
            continue
        columns = _columns(rows)
        spaces = classify_columns(table, columns, version=versions.get(table),  # type: ignore[arg-type]
                                  phi_pairs=overrides.get(table))
        if spaces.version == "phi" and "orig" not in requested and (spaces.declared == "phi" or classify_columns(
                table, [name for name in columns if name not in _explicit_columns(table, column_maps, explicit)],  # type: ignore[arg-type]
                phi_pairs=overrides.get(table)).version == "phi"):
            # Columns bound explicitly through columns= supply the primary
            # space as the caller says, so they are not evidence of a phi table.
            raise ValueError(f"{table} is a phi table (original identifiers only); request the original "
                             "space with spaces=('anon', 'orig') to load it")
        classified[table] = (spaces, columns)

    result: dict[str, list[Any]] = {}
    table_slots: dict[str, list[_Slot]] = {}
    for table, rows in materialized.items():
        if table not in classified:
            result[table] = rows
            continue
        spaces, columns = classified[table]
        _report_table(spaces, issues)
        bound = _bound_facts(table, column_maps, explicit)
        keep = {column for column, _, is_explicit, _ in bound if is_explicit}
        dropped = set() if "orig" in requested else {
            column for column in columns
            if column not in keep and (spaces.spaces.get(column) == "orig" or column in spaces.unsettled)}
        present = set(columns) - dropped
        if any(spaces.spaces.get(column) == "orig" or column in spaces.unsettled for column in present):
            read_phi = True
            if any(column in keep for column in present
                   if spaces.spaces.get(column) == "orig" or column in spaces.unsettled):
                graph._phi_keys = True
        for column in present:
            # Names only, for DatasetGraph.without_space; an unsettled column may be original.
            space = "orig" if column in spaces.unsettled else spaces.spaces.get(column)
            if space is not None:
                graph._space_columns.setdefault(space, set()).add(column)
        slots = _slots(spaces, bound, present, primary, plan)
        if dropped:
            rows = [replace(row, mapping={k: v for k, v in row.mapping.items() if k not in dropped}) for row in rows]
        _learn(rows, slots, plan)
        plan.raw_rows[table] = {row.ordinal: row.mapping for row in rows}
        partners = {original: anonymized for anonymized, original in spaces.pairs.items()}
        partners.update(spaces.reverse)
        plan.table_spaces[table] = (spaces.spaces, partners)
        result[table] = rows
        table_slots[table] = slots
        plan.read_columns[table] = {slot.column: slot.read for slot in slots
                                    if slot.kind is None and slot.read != slot.column}
    if read_phi:
        graph._read_phi = True

    resolved = {kind: _call_reverse(plan, kind) for kind in _ROLE}
    for table, slots in table_slots.items():
        if all(slot.read == slot.column and slot.secondary is None for slot in slots):
            continue
        result[table] = [_rewrite(row, slots, resolved, graph, plan.secondary, issues) for row in result[table]]
    return result, plan


def _columns(rows: list[Any]) -> list[str]:
    """Every column name of a table, in first-seen order.

    Rows of one DataFrame share a key layout, so each new layout is scanned
    once instead of every cell.
    """

    found: dict[str, None] = {}
    previous: Any = None
    for row in rows:
        keys = row.mapping.keys()
        if previous is not None and keys == previous:
            continue
        previous = keys
        found.update(dict.fromkeys(keys))
    return list(found)


def apply_space_pairs(graph: Any, plan: SpacePlan, mode: str, issues: list[Issue],
                      placed_images: Optional[Mapping[str, Mapping[int, Any]]] = None) -> None:
    """Store the call's learned pairs on entities as secondary-space ``SpaceIds``.

    An entity whose rows pair it with several secondary values keeps none
    and gets ``ambiguous_phi_pair``; a merge that contradicts the stored
    value gives ``conflicting_value``. One secondary value shared by several
    entities is kept on each: it is a fact about the data, and lookups by it
    decline to choose.
    """

    if not plan.learn:
        return
    space = plan.secondary
    for kind in ("patient", "exam"):
        role = _ROLE[kind]
        for primary_value, secondaries in sorted(plan.pairs[kind].items()):
            entity = graph.patient(primary_value) if kind == "patient" else graph.exam(primary_value)
            if entity is None:
                continue
            candidates = sorted(secondaries)
            new: Optional[str] = candidates[0]
            if len(candidates) > 1:
                _ambiguous(issues, kind, entity.key, space, role, candidates)
                new = None
            current = entity._space_ids.get(space)
            stored = getattr(current, role) if current is not None else None
            if new is not None and mode == "merge" and stored is not None and stored != new:
                _conflict(issues, kind, entity.key, space, role, [stored, new], "merge")
                new = None
            if new is not None:
                graph._set_space_ids(entity, SpaceIds(space, patient_id=new) if kind == "patient"
                                     else SpaceIds(space, accession=new))
            elif current is not None:
                graph._set_space_ids(entity, space)
    _apply_image_pairs(graph, plan, mode, issues, placed_images or {})


def _apply_image_pairs(graph: Any, plan: SpacePlan, mode: str, issues: list[Issue],
                       placed_images: Mapping[str, Mapping[int, Any]]) -> None:
    """Store each image's secondary identifiers, all read from the secondary columns.

    An image's rows are the ones the image adapter placed on it
    (``placed_images``), so a path- or row-keyed image is paired like a SOP
    image. Its secondary SOP, path, study and series UIDs, patient and
    accession come only from the partner columns of its own rows; nothing is
    parsed from a path. A role whose rows name several values is left
    unknown and reported, the others are kept.
    """

    space = plan.secondary
    images: dict[int, tuple[Any, set[str], dict[str, set[str]], set[str], set[str]]] = {}
    for (table, ordinal), values in sorted(plan.image_rows.items()):
        image = placed_images.get(table, {}).get(ordinal)
        if image is None or image.graph is not graph:
            continue
        _, uids, facts, patients, accessions = images.setdefault(id(image), (image, set(), {}, set(), set()))
        for role, value in values.items():
            if role == "sop_instance_uid":
                uids.add(value)
            elif role == "patient_id":
                patients.add(value)
            elif role == "accession":
                accessions.add(value)
            else:
                facts.setdefault(role, set()).add(value)
    for image, uids, facts, patients, accessions in images.values():
        current = image._space_ids.get(space)
        paths = set(facts.get("paths", ()))
        if mode == "merge" and current is not None:
            paths |= set(current.paths)
            if current.sop_instance_uid is not None:
                uids = uids | {current.sop_instance_uid}
        uid = _single(issues, image, space, "sop_instance_uid", uids)
        study = _single(issues, image, space, "study_instance_uid", facts.get("study_instance_uid", set()))
        series = _single(issues, image, space, "series_instance_uid", facts.get("series_instance_uid", set()))
        patient = _single(issues, image, space, "patient_id", patients)
        # The image's own rows name its accession in this space, whatever the
        # exam-level pairing concludes (one original accession can pair with
        # several anonymized ones). Rows or a merge that disagree leave it unknown.
        accession = sorted(accessions)[0] if len(accessions) == 1 else None
        if len(accessions) > 1:
            _conflict(issues, "image", image.key, space, "accession", sorted(accessions), "rows")
        elif (accession is not None and mode == "merge" and current is not None
              and current.accession is not None and current.accession != accession):
            _conflict(issues, "image", image.key, space, "accession", [current.accession, accession], "merge")
            accession = None
        elif accession is None and mode == "merge" and current is not None:
            accession = current.accession
        if all(value is None for value in (uid, study, series, patient, accession)) and not paths:
            if current is not None and mode != "merge":
                graph._set_space_ids(image, space)
            continue
        graph._set_space_ids(image, SpaceIds(
            space, patient_id=patient, accession=accession, sop_instance_uid=uid, paths=frozenset(paths),
            study_instance_uid=study, series_instance_uid=series))


def _single(issues: list[Issue], image: Any, space: Space, role: str, values: set[str]) -> Optional[str]:
    """The one value an image's rows name for ``role``; several are reported and none is kept."""

    if len(values) > 1:
        _ambiguous(issues, "image", image.key, space, role, sorted(values))
        return None
    return next(iter(values), None)


def _ambiguous(issues: list[Issue], kind: str, key: Any, space: Space, role: str, candidates: list[Any]) -> None:
    """One entity paired with several identifiers in ``space``: report and keep none."""

    issues.append(issue("ambiguous_phi_pair", f"{kind} pairs with several {space} identifiers; none is "
                        "chosen", subject=(kind, key),
                        context={"grain": kind, "identity": key, "space": other_space(space),
                                 "partner_space": space, "field": f"ids.{space}.{role}",
                                 "candidates": tuple(candidates)}))


def _conflict(issues: list[Issue], kind: str, key: Any, space: Space, role: str, values: list[Any],
              reason: str) -> None:
    issues.append(issue("conflicting_value", f"Paired {space} identifiers disagree; the {space} identifier "
                        "is left unknown", subject=(kind, key),
                        context={"grain": kind, "identity": key, "field": f"ids.{space}.{role}",
                                 "values": values, "reason": reason}))


def _per_table(name: str, value: Optional[Mapping[str, Any]], tables: Mapping[str, Any]) -> Mapping[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping of table names")
    unknown = set(value).difference(tables)
    if unknown:
        raise ValueError(f"Unknown {name} table(s): {', '.join(sorted(map(str, unknown)))}; "
                         f"valid tables: {', '.join(tables)}")
    return value


def _report_table(spaces: TableSpaces, issues: list[Issue]) -> None:
    for column, candidates in spaces.ambiguous.items():
        issues.append(issue("ambiguous_phi_pair", f"{spaces.table} column {column!r} has several original "
                            "partners; none is paired. Name one with phi_pairs=",
                            context={"table": spaces.table, "column": column, "candidates": candidates}))
    if spaces.mismatch:
        issues.append(issue("table_version_mismatch", f"{spaces.table} was declared {spaces.declared!r} but its "
                            f"columns show {spaces.detected!r}; the declared version is used",
                            context={"table": spaces.table, "declared": spaces.declared,
                                     "detected": spaces.detected}))
    if spaces.unsettled:
        issues.append(issue("undetermined_table_version", f"{spaces.table} has no anonymized or original "
                            "evidence, so the space of its DICOM-named columns is unknown; declare it with "
                            "table_versions=", context={"table": spaces.table, "columns": spaces.unsettled}))


def _bound(table: str, column_maps: Mapping[str, Mapping[str, Optional[str]]],
           explicit: Mapping[str, Mapping[str, Optional[str]]]) -> list[tuple[str, Optional[str], bool]]:
    """``(column, identity kind, explicit)`` for every column a table's rows are read with."""

    return [(column, kind, is_explicit) for column, kind, is_explicit, _ in _bound_facts(table, column_maps, explicit)]


def _bound_facts(table: str, column_maps: Mapping[str, Mapping[str, Optional[str]]],
                 explicit: Mapping[str, Mapping[str, Optional[str]]]
                 ) -> list[tuple[str, Optional[str], bool, Optional[str]]]:
    """``_bound`` plus each column's image-fact role (``_IMAGE_FACTS``), or None."""

    found: dict[str, tuple[Optional[str], bool]] = {}
    facts: dict[str, str] = {}
    for grain in _MAGVIEW_GRAINS if table == "magview" else (table,):
        for name, column in column_maps[grain].items():
            if column is None:
                continue
            kind = _IDENTITY_KINDS.get(name)
            is_explicit = explicit.get(grain, {}).get(name) == column
            if is_explicit and kind is not None and column.lower() in SITE_MRN_COLUMNS:
                raise ValueError(f"columns[{grain!r}][{name!r}] binds the site MRN {column!r}; MRNs are "
                                 "original-space patient attributes, never identity keys")
            previous_kind, previous_explicit = found.get(column, (None, False))
            found[column] = (previous_kind or kind, previous_explicit or is_explicit)
            if grain == "images" and name in _IMAGE_FACTS:
                facts.setdefault(column, _IMAGE_FACTS[name])
    return [(column, kind, is_explicit, facts.get(column)) for column, (kind, is_explicit) in found.items()]


def _explicit_columns(table: str, column_maps: Mapping[str, Mapping[str, Optional[str]]],
                      explicit: Mapping[str, Mapping[str, Optional[str]]]) -> set[str]:
    return {column for column, _, is_explicit in _bound(table, column_maps, explicit) if is_explicit}


def _slots(spaces: TableSpaces, bound: list[tuple[str, Optional[str], bool, Optional[str]]], present: set[str],
           primary: Space, plan: SpacePlan) -> list[_Slot]:
    slots = []
    for column, kind, is_explicit, fact in bound:
        space = spaces.space_of(column)
        partner = spaces.partner(column)
        if space is None or space == primary:
            other = partner if plan.learn and partner in present else None
            slots.append(_Slot(column, kind, column, other if kind is not None else None, fact, other))
        elif is_explicit:
            # An explicit binding names the column that supplies the primary
            # space; it is trusted as is and pairs nothing.
            slots.append(_Slot(column, kind, column, None, fact))
        else:
            # A default anonymized binding read into an original-space graph:
            # the value comes from its original partner, when the table has one.
            read = partner if partner in present else None
            other = column if column in present else None
            slots.append(_Slot(column, kind, read, other if kind is not None else None, fact,
                               other if plan.learn else None))
    return slots


def _learn(rows: list[Any], slots: list[_Slot], plan: SpacePlan) -> None:
    if not plan.learn:
        return
    learning = [slot for slot in slots if slot.kind is not None and slot.read is not None
                and slot.secondary is not None]
    patient_slot = next((slot for slot in learning if slot.kind == "patient"), None)
    exam_slot = next((slot for slot in learning if slot.kind == "exam"), None)
    image_slot = next((slot for slot in slots if slot.kind == "image" and slot.secondary is not None), None)
    facts = [slot for slot in slots if slot.fact is not None and slot.other is not None]
    # Each image or ROI row's secondary identifiers, whether or not it has a
    # primary SOP: the adapter decides which image the row belongs to.
    row_roles: list[tuple[Optional[str], str]] = []
    if image_slot is not None or facts:
        row_roles += [(slot.secondary, "sop_instance_uid") for slot in (image_slot,) if slot is not None]
        row_roles += [(slot.other, slot.fact) for slot in facts if slot.fact is not None]
        row_roles += [(slot.secondary, role) for slot, role in ((patient_slot, "patient_id"),
                                                                (exam_slot, "accession")) if slot is not None]
    for row in rows:
        if row.table in _IMAGE_TABLES and row_roles:
            values = {role: value for column, role in row_roles
                      if (value := identifier(cell(row.mapping, column))) is not None}
            if values:
                plan.image_rows[(row.table, row.ordinal)] = values
        for slot in learning:
            primary_value = identifier(cell(row.mapping, slot.read))
            secondary_value = identifier(cell(row.mapping, slot.secondary))
            if primary_value is None or secondary_value is None:
                continue
            plan.pairs[slot.kind].setdefault(primary_value, set()).add(secondary_value)  # type: ignore[index]


def _call_reverse(plan: SpacePlan, kind: str) -> dict[str, set[str]]:
    """Secondary value to the primary values this call paired it with.

    A primary value whose rows disagree on its secondary value pairs nothing.
    """

    forward = plan.pairs[kind]
    return {secondary: {primary for primary in primaries if len(forward[primary]) == 1}
            for secondary, primaries in plan.reverse(kind).items()}


def _graph_partners(graph: Any, kind: str, value: str, space: Space) -> set[str]:
    holders = graph._space_holders_of(f"{_INDEX[kind]}@{space}", value)
    if kind == "patient":
        return {holder.patient_id for holder in holders}
    if kind == "exam":
        return {holder.accession_number for holder in holders}
    return {holder.source_sop_instance_uid for holder in holders if holder.source_sop_instance_uid is not None}


def _rewrite(row: Any, slots: list[_Slot], resolved: Mapping[str, Mapping[str, set[str]]], graph: Any,
             space: Space, issues: list[Issue]) -> Any:
    changes: dict[str, Any] = {}
    removed: set[str] = set()
    unresolved: list[str] = []
    for slot in slots:
        if slot.read == slot.column and slot.secondary is None:
            continue
        primary_value = cell(row.mapping, slot.read) if slot.read is not None else None
        if identifier(primary_value) is not None or slot.kind is None:
            if slot.read != slot.column:
                if slot.read is not None and slot.read in row.mapping:
                    changes[slot.column] = row.mapping[slot.read]
                else:
                    removed.add(slot.column)
            continue
        secondary_value = identifier(cell(row.mapping, slot.secondary)) if slot.secondary is not None else None
        if secondary_value is None:
            if slot.read != slot.column:
                removed.add(slot.column)
            continue
        partners = sorted(resolved[slot.kind].get(secondary_value, set())
                          | _graph_partners(graph, slot.kind, secondary_value, space))
        if len(partners) == 1:
            changes[slot.column] = partners[0]
            continue
        removed.add(slot.column)
        if partners:
            issues.append(issue("ambiguous_phi_pair", f"{row.table} {space} identifier pairs with several "
                                f"{other_space(space)} identifiers; none is chosen", source=row.source,
                                context={"table": row.table, "ordinal": row.ordinal, "column": slot.secondary,
                                         "grain": slot.kind, "space": space, "partner_space": other_space(space),
                                         "candidates": tuple(partners)}))
        else:
            unresolved.append(slot.secondary)  # type: ignore[arg-type]
    if unresolved:
        issues.append(issue("missing_primary_identity", f"{row.table} row has identifiers only in the {space} "
                            "space and no learned pair translates them; those identifiers are left out",
                            source=row.source, context={"table": row.table, "ordinal": row.ordinal,
                                                        "columns": tuple(unresolved), "space": space}))
    if not changes and not removed.intersection(row.mapping):
        return row
    mapping = {name: value for name, value in row.mapping.items() if name not in removed}
    mapping.update(changes)
    return replace(row, mapping=mapping)


__all__ = ["SpacePlan", "apply_space_pairs", "requested_spaces", "resolve_spaces"]
