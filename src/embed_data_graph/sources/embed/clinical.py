"""Procedures, pathology, registry entries and exam associations from EMBED rows.

Narrow ``procedures``/``pathology`` tables and wide MagView rows are grouped
together. A procedure is identified by patient, procedure date, type and biopsy
side. Pathology is identified by an explicit record ID, else by the procedure
and the finding it was reported for (the procedure alone when the row names no
finding). Rows that cannot establish an identity are kept as unresolved
payload snapshots; no row position, payload hash or date becomes an identity.
Registry rows are keyed by patient and tumor record ID; rows with a patient
but no tumor record ID are the patient's unkeyed registry snapshot.
One call is one snapshot of every grain it addresses.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Hashable, Iterable, List, Mapping, Optional, Set, Tuple, Union, cast

from embed_data_graph.clinical.exams import Exam
from embed_data_graph.clinical.incomplete import UnkeyedRegistryEntry, UnresolvedClinicalRecord
from embed_data_graph.clinical.pathology import CancerRegistryEntry, Pathology, PathologyObservation
from embed_data_graph.clinical.patients import Patient
from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity
from embed_data_graph.core.codes import Code
from embed_data_graph.core.graph import DatasetGraph, Level
from embed_data_graph.core.parsers import CLINICAL_DAY, ParseError
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.source import Issue
from embed_data_graph.sources.embed.issue_codes import issue, registered
from embed_data_graph.sources.embed._reconcile import combine, for_mode, reconcile_merge
from embed_data_graph.sources.embed._values import Claims, cell, identifier, record_claims, source_code, text
from embed_data_graph.sources.embed._procedures_pathology import (
    canonical_procedure_date,
    normalize_pathology,
    normalize_procedure,
    physical_columns,
)
from embed_data_graph.sources.embed.vocabulary import PROCEDURE_TYPE

ColumnMap = Mapping[str, Optional[str]]
Attachment = Optional[Tuple[str, Any]]

_PROCEDURE_IDENTITY_FIELDS = frozenset(
    {"patient_id", "performed_date", "procedure_date", "procedure_type", "laterality", "accession", "finding_number"}
)
_PATHOLOGY_FIELDS = ("diagnosis", "result_category", "malignant", "severity", "report_documented_date",
                     "biopsy_location")
# A biopsy location alone does not make a row a pathology result: which
# pathology entities exist is decided by the result fields, as before C8.
_LOCATION_ONLY = frozenset({"biopsy_location"})
_REFERENCE_FIELDS = {"finding": "finding_references", "exam": "exam_references", "procedure": "procedure_references"}


@dataclass
class _Snapshot:
    """State shared by the steps of one invocation."""

    graph: DatasetGraph
    merge: bool
    issues: List[Issue]
    claims: Claims
    split_findings: Dict[Tuple[str, str], List[Dict[str, Any]]] = field(default_factory=dict)
    # Insertion-ordered (a dict used as an ordered set): iteration order decides the
    # order of unresolved snapshots, which must not depend on string hash seeds.
    addressed: Dict[Any, None] = field(default_factory=dict)
    unresolved: Dict[Any, List[Dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))

    def keep_unresolved(
        self, kind: str, attachment: Attachment, row: Mapping[str, Any], reason: str, columns: ColumnMap,
        missing: Tuple[str, ...] = (),
    ) -> None:
        original_attachment = attachment
        candidates = self.split_findings.get(attachment[1], []) if attachment and attachment[0] == "finding" else []
        if candidates and attachment is not None:
            attachment = ("exam", attachment[1][0])
            # Clear the old finding-addressed snapshot on refresh as well.
            self.addressed[("clinical", kind, original_attachment)] = None
        address = (("clinical", kind, attachment, original_attachment) if candidates
                   else ("clinical", kind, attachment))
        self.addressed[address] = None
        payload = deepcopy(dict(row))
        record = _unresolved_record(kind, reason, payload, columns)
        self.unresolved[address].append(
            {"payload": payload, "attachment": attachment, "reason": reason, "record": record}
        )
        if candidates and original_attachment is not None:
            self.issues.append(issue("ambiguous_finding_reference", "Clinical record retains its exam; finding needs review", context={"record_kind": kind, "unresolved_address": address,
                         "unresolved_record": record.to_dict(), "finding_key": original_attachment[1],
                         "candidates": candidates}))
        self.issues.extend(record_date_issues(record, address, columns,
                                              _unresolved_subject(attachment, record.patient_id)))
        bound = physical_columns(columns, missing)
        named = ", ".join(f"{name} ({column or 'unbound'})" for name, column in bound.items())
        self.issues.append(
            issue(registered(reason), "Clinical record needs explicit identity" + (f"; missing {named}" if named else ""), subject=_unresolved_subject(attachment, record.patient_id), context={"attachment": attachment, "patient_id": record.patient_id,
                         "missing_fields": missing, "columns": bound})
        )


@dataclass(frozen=True)
class _ProcedureRow:
    procedure: Procedure
    attachment: Attachment
    row: Mapping[str, Any]
    payload_columns: ColumnMap


@dataclass(frozen=True)
class _PathologyRow:
    descriptors: Tuple[PathologyObservation, ...]
    attachment: Attachment
    row: Mapping[str, Any]
    columns: ColumnMap


def _load_clinical(
    *,
    procedures: List[Mapping[str, Any]],
    pathology: List[Mapping[str, Any]],
    magview: List[Mapping[str, Any]],
    registry: List[Mapping[str, Any]],
    graph: DatasetGraph,
    columns: Mapping[str, ColumnMap],
    mode: str,
    issues: List[Issue],
    claims: Claims,
) -> None:
    """Apply procedure, pathology, registry and association rows to ``graph``.

    Source patient claims are recorded in ``claims`` by accession and source
    table for the caller to apply once for the whole invocation.
    """

    if mode not in {"refresh", "merge"}:
        raise ValueError("mode must be 'refresh' or 'merge'")
    state = _Snapshot(graph, mode == "merge", issues, claims)
    state.split_findings = _split_finding_candidates(graph)
    procedure_rows: Dict[Hashable, List[_ProcedureRow]] = defaultdict(list)
    pathology_rows: Dict[Hashable, List[_PathologyRow]] = defaultdict(list)
    for rows, wide in ((procedures, False), (magview, True)):
        for row in rows:
            _collect_procedure(state, row, columns["procedures"], wide, procedure_rows)
    for table, rows in (("pathology", pathology), ("magview", magview)):
        for row in rows:
            _collect_pathology(state, row, table, columns["pathology"], procedure_rows, pathology_rows)
    for key, group in procedure_rows.items():
        _apply_procedure(state, key, group)
    _report_unknown_sides(state, procedure_rows)
    for key, pathology_group in pathology_rows.items():
        _apply_pathology(state, key, pathology_group)
    _retain_ambiguous_exam_links(state)
    for address in tuple(state.addressed):
        attachment = address[2]
        if attachment and attachment[0] == "finding" and attachment[1] in state.split_findings:
            state.addressed[("clinical", address[1], ("exam", attachment[1][0]), attachment)] = None
    _store_unresolved(state)
    _apply_registry(state, registry, columns["registry"])
    _apply_associations(state, magview, {**columns["exams"], **columns["magview"]})


# -- grouping ------------------------------------------------------------------


def _collect_procedure(
    state: _Snapshot,
    row: Mapping[str, Any],
    columns: ColumnMap,
    wide: bool,
    grouped: Dict[Hashable, List[_ProcedureRow]],
) -> None:
    if wide and cell(row, columns.get("performed_date")) is None and cell(row, columns.get("procedure_type")) is None:
        return  # A MagView row without procedure facts describes only a finding.
    attachment = _attachment(row, columns)
    _claim(state, row, "magview" if wide else "procedures", columns)
    record_attachment = _record_attachment(attachment, row, columns)
    state.addressed[("clinical", "procedure", record_attachment)] = None
    procedure, found = normalize_procedure(row, columns)
    _report_parse_issues(state, found)
    if procedure is None:
        state.keep_unresolved("procedure", record_attachment, row, "incomplete_procedure_identity", columns,
                              _missing_fields(found))
        return
    payload = {name: column for name, column in columns.items() if name not in _PROCEDURE_IDENTITY_FIELDS}
    grouped[procedure.identity].append(_ProcedureRow(procedure, attachment, row, payload))


def _unresolved_subject(attachment: Attachment, patient_id: Optional[str]) -> Optional[Tuple[str, Hashable]]:
    """An unresolved record's issue concerns its attachment, else the patient it names."""

    if attachment is not None:
        return (attachment[0], attachment[1])
    return ("patient", patient_id) if patient_id is not None else None


def _missing_fields(found: Iterable[Issue]) -> Tuple[str, ...]:
    """Semantic procedure-identity fields that normalize_procedure reported missing."""

    for item in found:
        if item.code == "incomplete_procedure_identity":
            return tuple(item.context.get("missing_fields", ()))
    return ()


def _report_parse_issues(state: _Snapshot, found: Iterable[Issue]) -> None:
    """Keep each ``value_parse`` issue once, though procedure and pathology rows repeat it."""

    for item in found:
        if item.code == "value_parse" and item not in state.issues:
            state.issues.append(item)


def date_parse_issue(
    raw: Any, *, grain: str, identity: Any, field: str, subject: Optional[Tuple[str, Hashable]],
    **context: Any,
) -> Optional[Issue]:
    """Return ``value_parse`` when ``raw`` is populated but not a clinical date, else None.

    Dates the adapters keep (pathology report date, registry diagnosis date,
    an unresolved record's dates) are checked here, at load, like every view;
    projection no longer reports dates.
    """

    try:
        CLINICAL_DAY.parse(raw)
    except ParseError:
        return issue("value_parse", "A populated value could not be parsed and became unknown", subject=subject,
                     context={"grain": grain, "identity": identity, "field": field, "parser": CLINICAL_DAY.name,
                              "value": raw, **context})
    return None


_RECORD_DATES = {"procedure": ("performed_date",), "pathology": ("performed_date", "report_documented_date")}


def record_date_issues(
    record: UnresolvedClinicalRecord, address: Any, columns: ColumnMap,
    subject: Optional[Tuple[str, Hashable]],
) -> List[Issue]:
    """``value_parse`` for each unreadable date of one unresolved clinical record.

    The context names the record's address and marker, so projection reports
    the issue on the record's ``unresolved`` row.
    """

    found = []
    marker = record.to_dict()
    for name in _RECORD_DATES.get(record.kind, ()):
        column = columns.get(name, columns.get("procedure_date")) if name == "performed_date" else columns.get(name)
        found.append(date_parse_issue(cell(record.payload, column), grain=record.kind, identity=None, field=name,
                                      subject=subject, column=column, unresolved_address=address,
                                      unresolved_record=marker))
    return [item for item in found if item is not None]


def _collect_pathology(
    state: _Snapshot,
    row: Mapping[str, Any],
    table: str,
    columns: ColumnMap,
    procedure_rows: Dict[Hashable, List[_ProcedureRow]],
    grouped: Dict[Hashable, List[_PathologyRow]],
) -> None:
    fields, descriptors = normalize_pathology(row, columns)
    record_id = _id_at(row, columns.get("record_id"))
    if not fields.keys() - _LOCATION_ONLY and not descriptors and record_id is None:
        return
    _claim(state, row, table, columns)
    attachment = _attachment(row, columns)
    # The row addresses its own exam or finding even when it resolves, so a
    # corrected row replaces what an earlier incomplete one left there.
    state.addressed[("clinical", "pathology", _record_attachment(attachment, row, columns))] = None
    procedure, found = normalize_procedure(row, columns)
    _report_parse_issues(state, found)
    if procedure is not None:
        # Pathology rows also establish the procedure they were reported for.
        procedure_rows[procedure.identity].append(_ProcedureRow(procedure, attachment, row, {}))
        attachment = ("procedure", procedure.identity)
    record_attachment = _record_attachment(attachment, row, columns)
    state.addressed[("clinical", "pathology", record_attachment)] = None
    patient_id = _id_at(row, columns.get("patient_id"))
    if record_id is not None and patient_id is not None:
        key: Hashable = (patient_id, record_id)
    elif record_id is None and procedure is not None:
        # One result per procedure (#59): MagView pathology (path1-10,
        # path_severity) is reported per procedure and repeated on each finding
        # row the procedure covers, so every row of the procedure describes the
        # same result. Findings and exams reach it through the procedure, which
        # the rows link to their findings. The report date is an attribute only.
        key = ("procedure", procedure.identity)
    else:
        # Neither a (patient_id, record_id) key nor a complete procedure.
        missing = (*(("record_id",) if record_id is None else ("patient_id",)), *_missing_fields(found))
        state.keep_unresolved("pathology", record_attachment, row, "incomplete_pathology_identity", columns,
                              tuple(dict.fromkeys(missing)))
        return
    grouped[key].append(_PathologyRow(descriptors, attachment, row, columns))


# -- applying ------------------------------------------------------------------


def _apply_procedure(state: _Snapshot, key: Hashable, group: List[_ProcedureRow]) -> None:
    graph = state.graph
    entity = graph.get("procedure", key)
    if entity is None:
        entity = graph.register(group[0].procedure)
    values, conflicts = _combine([(item.row, item.payload_columns) for item in group], state.issues, key, "procedure")
    updates = _for_mode(values, conflicts, state.merge)
    if state.merge:
        reconcile_merge(_current(entity, updates), updates, grain="procedure", key=key, issues=state.issues)
    graph.update(entity, **updates)
    for item in group:
        _link(graph, "procedure", key, item.attachment)


def _report_unknown_sides(state: _Snapshot, procedure_rows: Mapping[Hashable, List[_ProcedureRow]]) -> None:
    """Report each procedure this load wrote without a readable side.

    It stays a procedure (with its pathology) of unknown side rather than an
    unresolved record: a breast may have this result. When the graph also
    holds a procedure of the same patient, day and type with a known side,
    the two may be one procedure recorded twice; both are kept and named.
    """

    graph = state.graph
    unknown: Dict[ProcedureIdentity, None] = {}
    for key in procedure_rows:
        if not isinstance(key, ProcedureIdentity):
            continue
        if key.laterality is Laterality.UNKNOWN:
            state.issues.append(issue("unknown_procedure_laterality", "Procedure has no readable side; it is kept "
                                      "with laterality UNKNOWN and may concern either breast",
                                      subject=("procedure", key), context={"grain": "procedure", "identity": key}))
            unknown[key] = None
        else:
            # A known side arriving after an unknown-side record of the same procedure.
            sibling = _with_side(key, Laterality.UNKNOWN)
            if graph.get("procedure", sibling) is not None:
                unknown[sibling] = None
    for key in unknown:
        known = [identity for identity in (_with_side(key, side) for side in
                                           (Laterality.LEFT, Laterality.RIGHT, Laterality.BILATERAL))
                 if graph.get("procedure", identity) is not None]
        if known:
            state.issues.append(issue("possible_duplicate_procedure", "A procedure of unknown side shares its "
                                      "patient, day and type with a procedure of known side; both are kept",
                                      subject=("procedure", key),
                                      context={"grain": "procedure", "identity": key, "candidates": tuple(known)}))


def _with_side(identity: ProcedureIdentity, side: Laterality) -> ProcedureIdentity:
    return ProcedureIdentity(identity.patient_id, identity.performed_date, identity.procedure_type, side)


def _apply_pathology(state: _Snapshot, key: Hashable, group: List[_PathologyRow]) -> None:
    graph = state.graph
    slots = _descriptor_slots(group)
    # The rows of one procedure repeat its result. A slot or severity they
    # disagree on is a data defect: the typed value becomes unknown with
    # conflicting_value, and every row's raw value stays in the entity's
    # source values as the column's conflict candidates.
    for slot, candidates in slots.items():
        if len(candidates) > 1:
            state.issues.append(
                issue("conflicting_value", "Conflicting descriptor slot becomes unknown", subject=("pathology", key), context={"grain": "pathology", "identity": key, "field": f"descriptor_{slot}", "slot": slot,
                             "values": candidates})
            )
    scalar_columns = [
        (item.row, {name: column for name, column in item.columns.items() if name in _PATHOLOGY_FIELDS})
        for item in group
    ]
    values, conflicts = _combine(scalar_columns, state.issues, key, "pathology")
    unreadable = date_parse_issue(values.get("report_documented_date"), grain="pathology", identity=key,
                                  field="report_documented_date", subject=("pathology", key),
                                  column=group[0].columns.get("report_documented_date"))
    if unreadable is not None:
        state.issues.append(unreadable)
    normalized, _ = normalize_pathology(values, {name: name for name in values})
    updates = {name: normalized.get(name) for name in values}
    if "severity" in values:
        updates["raw_severity"] = values["severity"]
        if "severity" in conflicts:
            conflicts.add("raw_severity")
    updates = _for_mode(updates, conflicts, state.merge)
    agreed = tuple(
        next(descriptor for item in group for descriptor in item.descriptors if descriptor.source_ordinal == slot)
        for slot in sorted(slots)
        if len(slots[slot]) == 1
    )
    entity = graph.get("pathology", key)
    if entity is None:
        graph.register(Pathology(identity=key, descriptors=agreed, **updates))
    else:
        if state.merge:
            reconcile_merge(_current(entity, updates), updates, grain="pathology", key=key, issues=state.issues)
        supplied = {
            int(name.split("_")[1])
            for item in group
            for name, column in item.columns.items()
            if name.startswith("descriptor_") and column is not None and column in item.row
        }
        if supplied:
            kept = {d.source_ordinal: d for d in entity.descriptors if state.merge or d.source_ordinal not in supplied}
            for slot, candidates in slots.items():
                if len(candidates) > 1:
                    kept.pop(slot, None)
            kept.update({descriptor.source_ordinal: descriptor for descriptor in agreed})
            updates["descriptors"] = tuple(kept[slot] for slot in sorted(kept))
        graph.update(entity, **updates)
    for item in group:
        _link(graph, "pathology", key, item.attachment)


def _split_finding_candidates(graph: DatasetGraph) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
    result: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for finding in graph.findings:
        if finding.source_finding_number is not None:
            result[(finding.accession_number, finding.source_finding_number)].append(
                {"key": finding.key, "laterality": finding.laterality.value}
            )
    for candidates in result.values():
        candidates.sort(key=lambda candidate: repr(candidate["key"]))
    return result


def _retain_ambiguous_exam_links(state: _Snapshot) -> None:
    """Retain known exam context and address diagnostics to each clinical entity."""

    entities: List[Union[Procedure, Pathology]] = [*state.graph.procedures, *state.graph.pathology]
    for entity in entities:
        references = set(entity.finding_references)
        if isinstance(entity, Pathology):
            for procedure in state.graph.parents(entity, "procedure"):
                references.update(procedure.finding_references)
        for finding_key in sorted(references, key=repr):
            candidates = state.split_findings.get(finding_key)
            if not candidates:
                continue
            _link(state.graph, cast(Level, entity.kind), entity.key, ("exam", finding_key[0]))
            state.issues.append(issue("ambiguous_finding_reference", "Clinical record retains its exam; finding needs review", subject=(entity.kind, entity.key), context={"grain": entity.kind, "identity": entity.key,
                         "finding_key": finding_key, "candidates": candidates}))


def _store_unresolved(state: _Snapshot) -> None:
    """Replace each addressed attachment's unresolved snapshot with this call's.

    Unkeyed facts have no identity to merge by, so the latest snapshot is kept
    rather than accumulating repeated loads; merge leaves untouched ones alone.
    Each named patient's ``unresolved_clinical_records`` follow the same
    replacement.
    """

    graph = state.graph
    for address in state.addressed:
        incoming = state.unresolved.get(address) or []
        if state.merge and not incoming:
            continue
        rows = {id(entry["record"]): entry for entry in incoming}
        previous, current = graph._replace_unresolved(
            address, [entry["record"] for entry in incoming], merge=state.merge, append=False,
            extra=lambda record: {"payload": rows[id(record)]["payload"],
                                  "attachment": rows[id(record)]["attachment"]})
        # Mirror the replacement in the views of the patients the rows name.
        by_patient: Dict[str, List[UnresolvedClinicalRecord]] = defaultdict(list)
        for record in current:
            if record.patient_id is not None:
                by_patient[record.patient_id].append(record)
        stale = {record.patient_id for record in previous
                 if isinstance(record, UnresolvedClinicalRecord) and record.patient_id is not None}
        for patient_id in stale.union(by_patient):
            patient = graph.patient(patient_id)
            if patient is not None:
                patient.replace_unresolved_clinical_records(address, by_patient.get(patient_id, ()))


def _apply_registry(state: _Snapshot, rows: Iterable[Mapping[str, Any]], columns: ColumnMap) -> None:
    """Apply registry entries keyed by patient and tumor record, and unkeyed snapshots.

    A row without a tumor record ID is still a registry record of its
    patient, so it is kept as an unkeyed entry rather than dropped. Refresh
    replaces the unkeyed snapshot of every patient the rows address,
    including with an empty one once all of a patient's rows carry IDs;
    merge keeps the stored snapshot because unkeyed records cannot be
    matched to it. The registry group ID is an ordinary attribute, except
    that rows of one patient and tumor number under different registry
    groups (here or already in the graph) are never merged: see
    ``_split_registry``.
    """

    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    unkeyed: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        patient_id = _id_at(row, columns.get("patient_id"))
        if patient_id is None:
            column = columns.get("patient_id")
            state.issues.append(
                issue("incomplete_registry_identity", f"Registry needs a patient ID ({column or 'unbound'})", context={"payload": dict(row), "missing_fields": ("patient_id",),
                               "columns": {"patient_id": column}})
            )
            continue
        record_id = _id_at(row, columns.get("record_id"))
        if record_id is None:
            unkeyed[patient_id].append(row)
        else:
            grouped[(patient_id, record_id)].append(row)
            unkeyed.setdefault(patient_id, [])
    payload_columns = {name: column for name, column in columns.items() if name not in {"patient_id", "record_id"}}
    _apply_unkeyed_registry(state, unkeyed, payload_columns)
    for key, group in _split_registry(state, grouped, payload_columns.get("registry_id")):
        payload, conflicts = _combine([(row, payload_columns) for row in group], state.issues, key, "registry")
        unreadable = date_parse_issue(payload.get("diagnosis_date"), grain="registry", identity=key,
                                      field="diagnosis_date", subject=("registry", key),
                                      column=payload_columns.get("diagnosis_date"))
        if unreadable is not None:
            state.issues.append(unreadable)
        group_id = {"registry_id": identifier(payload.pop("registry_id"))} if "registry_id" in payload else {}
        entity = state.graph.get("registry", key)
        if entity is None:
            state.graph.register(CancerRegistryEntry(key[0], key[1], payload=payload,
                                                     registry_id=group_id.get("registry_id"),
                                                     identity_group=key[2] if len(key) == 3 else None))
            continue
        updates = _for_mode(payload, conflicts, state.merge)
        group_id = _for_mode(group_id, conflicts, state.merge)
        current = dict(entity.payload)
        if state.merge:
            reconcile_merge(current, updates, grain="registry", key=key, issues=state.issues)
            reconcile_merge({"registry_id": entity.registry_id}, group_id, grain="registry", key=key,
                            issues=state.issues)
        changes: Dict[str, Any] = {"payload": {**current, **updates}, **group_id}
        state.graph._apply_update(entity, changes)


def _split_registry(
    state: _Snapshot, grouped: Mapping[Tuple[str, str], List[Mapping[str, Any]]], group_column: Optional[str]
) -> List[Tuple[Tuple[str, ...], List[Mapping[str, Any]]]]:
    """Entry keys for each tumor's rows, never merging tumors of different groups.

    A patient's tumor number is expected to identify one tumor. When rows
    (in this load, in an entry already split, or, when merging, in a stored
    entry) put it under several registry groups, each group is a separate
    tumor: its entry is keyed
    ``(patient, record, group)``, a stored entry keyed by the pair alone is
    rekeyed to its group, and rows without a group keep the pair key on
    their own entry rather than joining one of them. Every value is kept;
    ``ambiguous_registry_identity`` names the entries. With a single group,
    rows without one merge into it as before.
    """

    graph = state.graph
    result: List[Tuple[Tuple[str, ...], List[Mapping[str, Any]]]] = []
    for (patient_id, record_id), rows in grouped.items():
        by_group: Dict[Optional[str], List[Mapping[str, Any]]] = {}
        for row in rows:
            by_group.setdefault(_id_at(row, group_column), []).append(row)
        stored = graph.registry_record_entries(patient_id, record_id)
        # Refresh rewrites an unsplit entry's values, group included; merge
        # accumulates, so a stored group unlike the rows' is another tumor.
        groups = list(dict.fromkeys([*(entry.identity_group or (entry.registry_id if state.merge else None)
                                       for entry in stored), *by_group]))
        named = [group for group in groups if group is not None]
        if len(named) < 2:
            # A lone stored entry keeps its key, split or not.
            result.append((stored[0].identity if len(stored) == 1 else (patient_id, record_id), rows))
            continue
        for entry in stored:
            group = entry.registry_id
            if entry.identity_group is None and group is not None:
                graph.rekey(entry, identity_group=group)
        for group, members in by_group.items():
            key = (patient_id, record_id) if group is None else (patient_id, record_id, group)
            result.append((key, members))
        stored_keys: List[Tuple[str, ...]] = [entry.identity for entry in
                                               graph.registry_record_entries(patient_id, record_id)]
        keys = tuple(dict.fromkeys([*stored_keys, *(key for key, _ in result[-len(by_group):])]))
        state.issues.append(issue(
            "ambiguous_registry_identity",
            f"Tumor record {record_id!r} of patient {patient_id!r} appears under registry groups "
            f"{', '.join(map(repr, named))}; each group is kept as its own entry, never merged",
            subject=("registry", (patient_id, record_id)),
            context={"grain": "registry", "identity": (patient_id, record_id), "registry_ids": tuple(named),
                     "candidates": keys, "patient_id": patient_id}))
    return result


def _apply_unkeyed_registry(
    state: _Snapshot, rows_by_patient: Mapping[str, List[Mapping[str, Any]]], payload_columns: ColumnMap
) -> None:
    loaded = 0
    for patient_id, rows in rows_by_patient.items():
        if state.merge:
            if rows:
                state.issues.append(
                    issue("registry_merge_requires_record_id", "Unkeyed registry merge requires tumor record IDs; stored records preserved", subject=("patient", patient_id), context={"patient_id": patient_id, "rows": len(rows)})
                )
            continue
        patient = state.graph.patient(patient_id)
        if patient is None:
            if not rows:
                continue
            patient = state.graph.register(Patient(patient_id))
        entries = []
        for row in rows:
            payload, _ = _combine([(row, payload_columns)], state.issues, (patient_id, None))
            unreadable = date_parse_issue(payload.get("diagnosis_date"), grain="registry",
                                          identity=(patient_id, None), field="diagnosis_date",
                                          subject=("patient", patient_id),
                                          column=payload_columns.get("diagnosis_date"))
            if unreadable is not None:
                state.issues.append(unreadable)
            entries.append(UnkeyedRegistryEntry(payload))
        patient.set_unkeyed_registry_entries(entries)
        loaded += len(entries)
    if loaded:
        state.issues.append(
            issue("unkeyed_registry_entries", "Registry rows without a tumor record ID were loaded as unkeyed patient records", context={"rows": loaded})
        )


def _apply_associations(state: _Snapshot, rows: Iterable[Mapping[str, Any]], columns: ColumnMap) -> None:
    """Set each exam's linked accessions and registry assignments from MagView rows.

    Refresh replaces a supplied set and merge extends it. A column absent from
    the rows leaves the set unchanged; an explicit null clears it.
    """

    assignment_column = columns.get("registry_assignment")
    linked_column = columns.get("linked_accession")
    assignments: Dict[str, Set[Tuple[str, str]]] = defaultdict(set)
    links: Dict[str, Set[str]] = defaultdict(set)
    for row in rows:
        accession = _id_at(row, columns.get("accession"))
        if accession is None:
            continue
        _claim(state, row, "magview", columns)
        if assignment_column is not None and assignment_column in row:
            patient_id = _id_at(row, columns.get("patient_id"))
            for registry_id in _identifiers(cell(row, assignment_column)):
                if patient_id is None:
                    state.issues.append(
                        issue("incomplete_registry_assignment", "Confirmed registry assignment lacks source patient", context={"accession": accession, "registry_id": registry_id})
                    )
                else:
                    assignments[accession].add((patient_id, registry_id))
            assignments.setdefault(accession, set())
        if linked_column is not None and linked_column in row:
            links[accession].update(_identifiers(cell(row, linked_column)))
    for accession, keys in assignments.items():
        state.graph.set_registry_assignments(_exam(state.graph, accession), keys, merge=state.merge)
    for accession, targets in links.items():
        state.graph.set_linked_accessions(_exam(state.graph, accession), targets, merge=state.merge)


# -- helpers -------------------------------------------------------------------


def _id_at(row: Mapping[str, Any], column: Optional[str]) -> Optional[str]:
    """Return the normalized identifier in a bound column of a row, or None."""

    return identifier(cell(row, column))


def _identifiers(value: Any) -> List[str]:
    """Return the identifiers in a scalar or list-like cell, skipping missing ones."""

    values = value if isinstance(value, (list, tuple, set)) else [value]
    return [normalized for normalized in (identifier(item) for item in values) if normalized is not None]


def _attachment(row: Mapping[str, Any], columns: ColumnMap) -> Attachment:
    accession = _id_at(row, columns.get("accession"))
    if accession is None:
        return None
    finding = _id_at(row, columns.get("finding_number"))
    # Keep the reported number as an unresolved reference, never attach it to
    # every split lesion or infer a finding side from biopsy laterality.
    return ("finding", (accession, finding)) if finding is not None else ("exam", accession)


def _record_attachment(attachment: Attachment, row: Mapping[str, Any], columns: ColumnMap) -> Attachment:
    """Return where an unresolved record of the row is kept.

    A row without an accession is kept under its patient, so the patient can
    reach it; only a row naming neither stays unattached.
    """

    if attachment is not None:
        return attachment
    patient_id = _id_at(row, columns.get("patient_id"))
    return ("patient", patient_id) if patient_id is not None else None


def _invalid_accession_clinical_records(
    row: Mapping[str, Any], table: str, columns: Mapping[str, ColumnMap],
) -> Tuple[UnresolvedClinicalRecord, ...]:
    """Normalize reported clinical evidence without creating any entity."""

    if table not in {"magview", "procedures", "pathology"}:
        return ()
    procedure_columns = columns["pathology" if table == "pathology" else "procedures"]
    records = []
    if any(cell(row, procedure_columns.get(name)) is not None
           for name in ("performed_date", "procedure_date", "procedure_type", "laterality")):
        records.append(_unresolved_record("procedure", "invalid_accession", dict(row), procedure_columns))
    if table in {"magview", "pathology"}:
        pathology_columns = columns["pathology"]
        facts, descriptors = normalize_pathology(row, pathology_columns)
        if facts.keys() - _LOCATION_ONLY or descriptors or cell(row, pathology_columns.get("record_id")) is not None:
            records.append(_unresolved_record("pathology", "invalid_accession", dict(row), pathology_columns))
    return tuple(records)


def _unresolved_record(
    kind: str, reason: str, payload: Dict[str, Any], columns: ColumnMap
) -> UnresolvedClinicalRecord:
    """Normalize what an unresolved row does report, guessing nothing it lacks.

    The side is read only from the bound procedure laterality column, never
    from the finding side, and stays UNKNOWN when missing.
    """

    pathology: Dict[str, Any] = {}
    descriptors: Tuple[PathologyObservation, ...] = ()
    if kind == "pathology":
        pathology, descriptors = normalize_pathology(payload, columns)
    return UnresolvedClinicalRecord(
        kind=kind,
        reason=reason,
        patient_id=_id_at(payload, columns.get("patient_id")),
        accession_number=_id_at(payload, columns.get("accession")),
        finding_number=_id_at(payload, columns.get("finding_number")),
        laterality=Laterality.coerce(text(cell(payload, columns.get("laterality")))),
        performed_date=canonical_procedure_date(cell(payload, columns.get("performed_date", columns.get("procedure_date"))))[0],
        procedure_type=PROCEDURE_TYPE.decode(source_code(cell(payload, columns.get("procedure_type")))),
        severity=pathology.get("severity"),
        raw_severity=pathology.get("raw_severity"),
        report_documented_date=pathology.get("report_documented_date"),
        descriptors=descriptors,
        payload=payload,
    )


def _exam(graph: DatasetGraph, accession: str) -> Exam:
    """Return the exam with this accession, registering an empty one if needed."""

    return graph.exam(accession) or graph.register(Exam(accession))


def _claim(state: _Snapshot, row: Mapping[str, Any], table: str, columns: ColumnMap) -> None:
    """Ensure the row's patient and exam exist and record its claim for ``table``."""

    accession = _id_at(row, columns.get("accession"))
    patient_id = _id_at(row, columns.get("patient_id"))
    if patient_id is not None and state.graph.patient(patient_id) is None:
        state.graph.register(Patient(patient_id))
    if accession is not None:
        _exam(state.graph, accession)
        if patient_id is not None:
            record_claims(state.claims, accession, table, (patient_id,))


def _link(graph: DatasetGraph, kind: Level, key: Hashable, attachment: Attachment) -> None:
    """Add the attachment's key to the entity's reference set for that kind."""

    entity = graph.get(kind, key)
    if attachment is None or entity is None or attachment[0] not in _REFERENCE_FIELDS:
        return
    name = _REFERENCE_FIELDS[attachment[0]]
    current = getattr(entity, name)
    if attachment[1] not in current:
        graph._apply_update(entity, {name: {*current, attachment[1]}})


def _comparison_key(value: Any) -> Optional[str]:
    """Return the text two clinical values are compared by, or None when missing.

    Values compare after normalization, not as raw cells: ``1``, ``1.0``,
    ``"1"`` and ``"1.0"`` are the same value, as are numbers and numeric text
    from a narrow table and a wide MagView table read with different dtypes.
    Other text compares stripped, keeping its case.
    """

    key = identifier(value)
    if key is None:
        return None
    try:
        number = Decimal(key)
    except InvalidOperation:
        return key
    if not number.is_finite():
        return key
    return str(int(number)) if number == number.to_integral_value() else str(number.normalize())


def _descriptor_slots(group: List[_PathologyRow]) -> Dict[int, List[Code]]:
    slots: Dict[int, List[Code]] = defaultdict(list)
    for item in group:
        for descriptor in item.descriptors:
            if descriptor.descriptor not in slots[descriptor.source_ordinal]:
                slots[descriptor.source_ordinal].append(descriptor.descriptor)
    return slots


def _combine(
    rows: Iterable[Tuple[Mapping[str, Any], ColumnMap]],
    issues: List[Issue],
    key: Any,
    grain: Optional[str] = None,
) -> Tuple[Dict[str, Any], Set[str]]:
    """Combine clinical rows' raw values, compared after numeric normalization.

    See ``_reconcile.combine``; ``grain`` None marks rows without an entity identity.
    """

    return combine(rows, grain=grain, key=key, issues=issues, compare=_comparison_key)


def _for_mode(values: Mapping[str, Any], conflicts: Set[str], merge: bool) -> Dict[str, Any]:
    return for_mode(values, conflicts, merge)


def _current(entity: Any, updates: Mapping[str, Any]) -> Dict[str, Any]:
    return {name: getattr(entity, name, None) for name in updates}
