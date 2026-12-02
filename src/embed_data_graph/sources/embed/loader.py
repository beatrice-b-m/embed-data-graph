"""Semantic-grain EMBED loading with mutable refresh and merge semantics."""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from types import MappingProxyType
from datetime import date
from decimal import Decimal, InvalidOperation
from math import isfinite
from numbers import Integral, Real
from typing import Any, Callable, Iterable, Literal, Mapping, Optional, Sequence, Union

from embed_data_graph.clinical.attributes import PatientAttributeObservation
from embed_data_graph.clinical.exams import Exam
from embed_data_graph.clinical.incomplete import InvalidAccessionRecord, UnkeyedFinding, UnresolvedClinicalRecord
from embed_data_graph.clinical.findings import (
    Finding,
    FindingNormalizationEvidence,
    FindingNormalizationWarning,
    FindingRecordType,
)
from embed_data_graph.clinical.histories import (
    CancerHistoryObservation,
    MedicationHistoryObservation,
    ProcedureHistoryObservation,
)
from embed_data_graph.clinical.interpretations import ImagingInterpretation
from embed_data_graph.clinical.patients import Patient
from embed_data_graph.clinical.pathology import Pathology
from embed_data_graph.clinical.procedures import Procedure
from embed_data_graph.core.anatomy import AnatomicalPosition, Quadrant
from embed_data_graph.core.codes import Code, Vocabulary
from embed_data_graph.core.dates import parse_clinical_day
from embed_data_graph.core.graph import DatasetGraph
from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.source import Issue, SourceRef
from embed_data_graph.sources.embed.issue_codes import issue, registered
from embed_data_graph.sources.embed._rows import TableInput, TableNormalizationError, TableRecord, iter_records
from embed_data_graph.sources.embed._values import (
    cell,
    code,
    identifier,
    Claims,
    is_missing,
    outside_graph_issue,
    record_claims,
    scalar,
    text,
)
from embed_data_graph.core.parsers import number
from embed_data_graph.sources.embed._reconcile import combine, for_mode, reconcile_merge, same as _same
from embed_data_graph.sources.embed import vocabulary
from embed_data_graph.sources.embed.columns import resolve_columns
from embed_data_graph.sources.embed._identity import apply_space_pairs, requested_spaces, resolve_spaces
from embed_data_graph.sources.embed.spaces import TableVersion
from embed_data_graph.sources.embed.specs import ColumnLevel
from embed_data_graph.sources.embed._router import route_values
from embed_data_graph.core.identity import Space
from embed_data_graph.sources.embed._histories import (
    normalize_cancer_history,
    normalize_medication_history,
    normalize_procedure_history,
)
from embed_data_graph.sources.embed._magview import normalize_magview_location


SourceKeySelector = Union[str, Callable[[Mapping[str, Any]], Any]]
_MISSING = object()


@dataclass(frozen=True)
class TableCounts:
    """Row counts for one input table of one ``load_embed`` call.

    Attributes
    ----------
    rows : int
        Rows read from the table, including rows later skipped or kept as
        incomplete or invalid-accession records.
    outside_graph : int
        Rows not loaded because ``parents="existing"`` and a patient or exam
        they address was not in the graph; 0 under ``parents="create"``. The
        matching ``rows_outside_graph`` issue carries the same number.

    Examples
    --------
    >>> from embed_data_graph import load_embed
    >>> load_embed(exams=[{"acc_anon": "A1"}]).counts["exams"]
    TableCounts(rows=1, outside_graph=0)
    """

    rows: int
    """Rows read from the table."""
    outside_graph: int = 0
    """Rows skipped because they address a patient or exam not in the graph."""


@dataclass(frozen=True)
class LoadReport:
    """Result of one synchronous loading invocation.

    Attributes
    ----------
    graph : DatasetGraph
        Live owning graph, identical to ``into`` when supplied to load_embed.
    issues : tuple of Issue
        Diagnostics from this invocation only, in adapter emission order. An
        empty tuple is not a guarantee of clinical completeness or validity.
    source_scope : str
        Effective physical-source label used for this invocation.
    counts : mapping of str to TableCounts
        Read-only row counts for each table passed to this invocation, keyed by
        the ``load_embed`` argument name, in argument order. Tables not passed
        are absent. Default empty.

    Notes
    -----
    The report is frozen; its graph remains mutable. Run validate explicitly
    for quality checks. ``repr`` summarizes the graph, issue severities and
    tables without printing issues; use ``collections.Counter(issue.code for
    issue in report.issues)`` to tally issue codes.
    """

    graph: DatasetGraph
    """Live owning graph, identical to ``into`` when supplied to load_embed."""
    issues: tuple[Issue, ...]
    """Diagnostics from this invocation only, in adapter emission order. An empty
    tuple is not a guarantee of clinical completeness or validity.
    """
    source_scope: str
    """Effective physical-source label used for this invocation."""
    counts: Mapping[str, TableCounts] = dataclass_field(default_factory=lambda: MappingProxyType({}))
    """Row counts for each table passed to this invocation."""

    def __repr__(self) -> str:
        severities = Counter(issue.severity.value for issue in self.issues)
        issues = ", ".join(f"{name}={severities[name]}" for name in sorted(severities)) or "none"
        tables = ", ".join(f"{name}={count.rows}" for name, count in self.counts.items()) or "none"
        return (f"LoadReport(graph={self.graph!r}, issues=({issues}), rows=({tables}), "
                f"source_scope={self.source_scope!r})")


@dataclass(frozen=True)
class _InputRow:
    """One materialized source mapping and optional physical diagnostics."""

    table: str
    mapping: Mapping[str, Any]
    source: Optional[SourceRef]
    ordinal: int


def load_embed(
    *,
    patients: Optional[TableInput] = None,
    exams: Optional[TableInput] = None,
    findings: Optional[TableInput] = None,
    images: Optional[TableInput] = None,
    rois: Optional[TableInput] = None,
    hormone_history: Optional[TableInput] = None,
    procedure_history: Optional[TableInput] = None,
    body_measurements: Optional[TableInput] = None,
    cancer_history: Optional[TableInput] = None,
    procedures: Optional[TableInput] = None,
    pathology: Optional[TableInput] = None,
    magview: Optional[TableInput] = None,
    registry: Optional[TableInput] = None,
    into: Optional[DatasetGraph] = None,
    source_scope: Optional[str] = None,
    source_keys: Optional[Mapping[str, SourceKeySelector]] = None,
    columns: Optional[Mapping[str, Mapping[str, Optional[str]]]] = None,
    mode: Literal["refresh", "merge"] = "refresh",
    parents: Literal["create", "existing"] = "create",
    invalid_accessions: Iterable[object] = ("999",),
    spaces: Optional[Iterable[Space]] = None,
    table_versions: Optional[Mapping[str, TableVersion]] = None,
    phi_pairs: Optional[Mapping[str, Mapping[str, Optional[str]]]] = None,
    levels: Optional[Mapping[str, Mapping[str, ColumnLevel]]] = None,
    release: Optional[str] = None,
) -> LoadReport:
    """Load any supported subset of EMBED tables into a mutable graph.

    Parameters
    ----------
    patients, exams, findings : iterable of mappings or DataFrame-like, optional
        Narrow clinical tables. Default None skips the grain. Each iterable is
        consumed and materialized once; rows need semantic IDs in mapped columns.
        Findings sharing an accession and number but different populated valid
        sides split into separate findings with opaque disambiguated numbers,
        retaining ``source_finding_number`` and reporting
        ``duplicate_finding_number``. Missing/null sides alone do not initiate
        splitting. Once split, missing/invalid sides have an UNKNOWN group and
        supplied nulls a bilateral group. Partial reloads keep split identities.
        Number-only procedure/pathology references remain unresolved with
        ``ambiguous_finding_reference`` addressed to the clinical record; exam
        links are retained. Biopsy side does not select a finding.
        On first split, an existing finding is reused only for its known side;
        an UNKNOWN aggregate is detached rather than copied into either side.
    images, rois : iterable of mappings or DataFrame-like, optional
        Image metadata and complete image-local ROI collections. Default None
        skips explicit input. Image rows can also project ROI collections.
        An image's source SOP UID is the mapped explicit SOP column, else the
        source-path filename minus a case-insensitive ``.dcm`` suffix in any
        directory layout; the last four components of a path, read as EMBED's
        ``patient/study/series/SOP.dcm`` layout, also supply patient, study
        and series facts, whatever directories precede them. Rows with neither, and no
        explicit ``image_id``, are dropped with ``unresolved_image_identity``.
        Missing/null ROI coordinates preserve the collection; an explicit empty
        list clears it. Explicit rois take precedence for addressed images.
    hormone_history, procedure_history : iterable of mappings or DataFrame-like, optional
        Patient-reported facts, not verified performed procedures. Default None
        skips the table. Merge of unkeyed history requires explicit record IDs.
    body_measurements : iterable of mappings or DataFrame-like, optional
        Dated patient body measures (EMBED ``magview_bmi_anon``) with no
        accession. Default None skips the table. Each supplied height, weight
        and BMI becomes a ``PatientAttributeObservation`` named
        ``height_inches``, ``weight_pounds`` or ``bmi`` (kg/m²) dated by the
        collection date, read with ``Patient.attribute_as_of``. Refresh
        replaces each addressed patient's series for every supplied measure;
        merge adds dates and turns a disagreeing value into unknown with an
        issue. Same-day disagreeing values become unknown with
        ``conflicting_body_measurement``; non-numeric values are dropped with
        ``body_measurement_numeric_parse``.
    cancer_history : iterable of mappings or DataFrame-like, optional
        Reported cancer history (CancerHist) about the patient or a relative,
        loaded as ``CancerHistoryObservation`` values with the same snapshot
        and merge rules. Default None skips the table. Only the subject flag is
        decoded; codes keep their source values without meanings.
    procedures, pathology : iterable of mappings or DataFrame-like, optional
        Performed procedures and reported pathology bundles; default None.
    magview : iterable of mappings or DataFrame-like, optional
        Wide rows projected into clinical grains and supplied associations.
        Default None. Wide and narrow projections are reconciled together.
        A MagView row is read with the narrow tables' column maps: its
        patient, exam and finding fields with ``columns["patients"]``,
        ``["exams"]`` and ``["findings"]``, its procedure and pathology fields
        with ``["procedures"]`` and ``["pathology"]``. ``columns["magview"]``
        binds only the identity and association columns. So a custom MagView
        extract with renamed columns is bound by overriding those narrow
        tables, which then applies to their own inputs in the same call too.
    registry : iterable of mappings or DataFrame-like, optional
        Registry tumor records keyed by patient and tumor record ID (defaults
        ``empi_anon`` and ``TUMOR_RECORD_NUMBER``). The group ID
        ``cancer_outcome_registry_id`` is a nullable attribute; MagView's
        pointer reaches every entry of its patient/group, regardless of load
        order. Default None. A row with a patient but no tumor record ID is
        kept as an ``UnkeyedRegistryEntry`` of that patient with an INFO
        ``unkeyed_registry_entries`` issue; refresh replaces each addressed
        patient's unkeyed records and merge preserves them with a
        ``registry_merge_requires_record_id`` warning. Registry fact columns
        have default bindings; use ``columns`` to override them or bind
        ``record_id`` to a documented alternative.
    into : DatasetGraph or None, optional
        Existing graph to mutate in place; None creates a graph. Existing entity
        objects and consumer metadata survive refresh at matching semantic keys.
    source_scope : str or None, optional
        Non-empty diagnostic materialization label. None uses the target graph's
        scope ("in-memory" for a new graph); does not change an existing scope.
    source_keys : mapping or None, optional
        Table name to physical column name or row callback. None omits physical
        keys. These diagnose rows; neither keys, indexes nor ordinals supply
        missing clinical identity. Callback/key failures become issues.
    columns : mapping or None, optional
        Table name to ``{semantic field: physical column}`` overrides. None
        uses ``sources.embed.columns.DEFAULT_COLUMNS``. Partial maps retain
        defaults; a None binding disables an optional field. Required fields
        cannot be unbound. Supported table names are the input table names.
        Validated by ``sources.embed.columns.resolve_columns``, which returns
        the effective bindings; a reversed ``{column: field}`` map raises.
    mode : {"refresh", "merge"}, optional
        Default "refresh" replaces bound adapter-managed scalars at addressed
        grains whose columns the rows supply, including explicit nulls; a
        column absent from every row leaves its field unchanged. "merge"
        applies non-null values; a value conflicting with another supplied
        value or with the populated graph value becomes unknown with an
        issue. Missing tables
        and unspecified descendant grains survive either mode.
    parents : {"create", "existing"}, optional
        Whether rows may add the patients and exams they address. Default
        "create" registers any that are missing, and ROI rows register the
        images they address. "existing" requires ``into`` and loads a row
        only when every patient and exam it addresses is already in the
        graph when the call starts, so loading a whole table into a subset
        graph attaches to that subset without growing it. ROI rows then
        attach only to images already present or loaded by admitted image
        rows. History, patient and registry rows are checked by patient only;
        their accession is context, not an exam they create. A row that
        addresses no patient or exam is not loaded. Skipped rows are counted
        in one INFO issue per table with code ``"rows_outside_graph"``.

    invalid_accessions : iterable of scalar identifiers, optional
        Values excluded from exam identity; default ("999",), the internal V2
        sentinel. Pass () to disable. In tables whose accession is part of a
        row's identity (exams, findings, procedures, pathology, magview),
        matching rows remain patient-scoped in ``invalid_accession_records``
        and graph unresolved records with an issue. In tables where the
        accession is only context (patients, images, histories, body
        measurements), the row loads with no exam link and one INFO
        ``invalid_accession_context`` issue per table counts them. Reported procedure/pathology facts also become typed patient-scoped
        unresolved clinical records; they never create exams or clinical entities.
        Refresh replaces addressed patient/table snapshots; merge
        appends incoming unkeyed rows and reports that no identity can deduplicate
        them. Repeated merge loads therefore retain repeated rows.
    spaces : iterable of {"anon", "orig"} or None, optional
        Identity spaces to read. Default None reads the graph's primary space
        and ``"anon"``, so an anonymized-primary graph reads no original
        space: original (PHI) columns are left out of every row before
        loading, except columns bound explicitly through ``columns``. Must include the graph's primary space. With both
        spaces, each entity is keyed in the primary space and the other
        space's identifiers are stored in ``entity.ids`` and indexed for
        ``graph.patient(..., space=...)`` and the other space lookups. Pairs
        are learned only from rows where both values are populated. Reading
        ``"orig"`` sets ``graph.contains_phi``.
    table_versions : mapping of table name to {"anon", "phi", "phi_anon"}, optional
        Declared table versions. Default None detects each version from its
        column names, never from DICOM tag names. A declaration that
        contradicts the columns wins, with a ``table_version_mismatch``
        WARNING. A ``phi`` table requires ``"orig"`` in ``spaces``. Declare
        image metadata tables: their detection may rest on one column.
    phi_pairs : mapping of table name to ``{anonymized column: original column}``, optional
        Per-load pairing overrides; None as a value means "no original
        partner". They beat ``sources.embed.spaces.PHI_EXCEPTIONS`` and the
        strip-``_anon`` rule. See ``sources.embed.spaces.classify_columns``.
    levels : mapping of table name to ``{column: level}``, optional
        Per-load moves of exact columns to other levels of the table's
        ``TableSpec`` (``sources.embed.specs``), forwarded to
        ``resolve_columns(levels=)``. Changes only where the raw value is
        stored, never identity. Default None keeps the shipped specs.
    release : str, optional
        Release label recorded in the provenance of every source value this
        load stores, such as ``"v1c"``. A label only: releases are not ranked.
        Values from different releases are kept side by side; a reload of the
        same ``(table, release)`` replaces (refresh) or combines with (merge)
        that table's earlier values. Default None.

    Returns
    -------
    LoadReport
        The live graph, invocation-local issues, effective source scope and
        per-table row counts. Loading does not automatically run quality
        validation.

    Raises
    ------
    TypeError
        Invalid into, source_keys, columns, levels, spaces, table_versions or
        phi_pairs shape.
    ValueError
        Invalid mode or parents, ``parents="existing"`` without ``into``, or
        an invalid scope, column binding or source-key table; ``spaces``
        without the graph's primary space; a ``phi`` table without ``"orig"``
        requested; an unknown table or version in ``table_versions``; a
        ``phi_pairs`` entry naming a column its table does not have or pairing
        with a site MRN; an identity field bound to a site MRN; a blank
        ``release``; or a ``levels`` entry naming an unknown or unreachable
        level, or moving a key column.

    Notes
    -----
    Every source column of every loaded row is stored raw on the entity of
    its level (``entity.source_values``), after identity is resolved: the cell
    as read, before identifiers are rewritten to the primary space, with its
    identity space and a ``Provenance(table, release, source_scope, load)``.
    Rows of one table that reach one entity combine per column; different
    populated values are kept as a ``Conflict``. A row that does not name an
    entity at a column's level stores it on the nearest entity it does name
    (MagView finding columns of a row without a finding number go on the
    exam). History and body-measurement columns stay on their typed
    observations. Unlisted MagView columns are reported once per load as
    INFO ``default_level_columns``.

    One invocation is one complete grouped snapshot. Assemble complete semantic
    objects across stream chunks before refresh. The call is synchronous, has no
    cancellation control, and may partially mutate the graph before an exception.
    There is no row limit; memory use grows with the materialized inputs. No files
    or pixels are opened. Objects own metadata, not file resources.

    Coded values (assessment, recommendation, procedure type, pathology
    descriptors) are trimmed and uppercased before comparison and storage.

    Source patient claims are kept per table. Refresh replaces the claims a
    table supplied before; claims from other tables remain, so an exam's
    ``asserted_patient_ids`` does not depend on load order.

    Identity spaces: a column that holds a value in the graph's primary
    space supplies the typed field. When a table has the value only in the
    other space, identifiers (patient, accession, image path) are translated
    through pairs learned earlier in this call or in earlier loads, and
    other fields (dates, ages) are not loaded, because the library never
    shifts dates. An identifier no pair translates is left out, with one
    ``missing_primary_identity`` ERROR per row; one that pairs with several
    primary identifiers (an original image accession shared by several
    ``acc_anon``) is left out with ``ambiguous_phi_pair``, never guessed.
    In the other direction, an entity whose rows pair it with several
    secondary values keeps none, also with ``ambiguous_phi_pair``; every
    unambiguous pair keeps working. A merge that contradicts a stored
    secondary identifier gives ``conflicting_value``
    (``field="ids.<space>.<role>"``). An explicit
    ``columns`` binding is trusted as the primary-space column and pairs
    nothing.

    A row whose every cell equals its own column name (a CSV header repeated
    inside the data) is skipped with one INFO ``repeated_header_rows`` per
    table; it is counted in ``TableCounts.rows``.

    ROI input replaces the complete addressed collection in either mode, including
    manual annotations. Save/pop manual ROIs before replacement if needed.
    Association refresh replaces supplied sets; merge unions them. Explicit null
    clears a supplied association set in refresh; absent columns preserve it.

    Examples
    --------
    >>> from embed_data_graph import load_embed
    >>> report = load_embed(patients=[{"empi_anon": "P1"}])
    >>> report.graph.patient("P1").patient_id
    'P1'
    >>> report.issues
    ()

    Load a whole image table into a graph without adding exams to it:

    >>> graph = load_embed(exams=[{"acc_anon": "A1", "empi_anon": "P1"}]).graph
    >>> report = load_embed(
    ...     images=[
    ...         {"acc_anon": "A1", "empi_anon": "P1", "anon_dicom_path": "cohort1/P1/S/SE/I1.dcm"},
    ...         {"acc_anon": "A2", "empi_anon": "P2", "anon_dicom_path": "cohort1/P2/S/SE/I2.dcm"},
    ...     ],
    ...     into=graph,
    ...     parents="existing",
    ... )
    >>> [image.image_id for image in graph.exam("A1").images], graph.exam("A2")
    (['I1'], None)
    >>> [(issue.code, issue.context["rows"]) for issue in report.issues]
    [('rows_outside_graph', 1)]

    Load both identity spaces of a ``phi_anon`` table and look an exam up by
    its original accession:

    >>> rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1"}]
    >>> graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
    >>> graph.exam("X1", space="orig").accession_number, graph.patient("P1").ids["orig"].patient_id
    ('A1', 'M1')
    >>> graph.contains_phi, load_embed(magview=rows).graph.patient("P1").ids.keys()
    (True, dict_keys(['anon']))
    """

    if into is not None and not isinstance(into, DatasetGraph):
        raise TypeError("into must be a DatasetGraph or None")
    if mode not in {"refresh", "merge"}:
        raise ValueError("mode must be 'refresh' or 'merge'")
    if parents not in {"create", "existing"}:
        raise ValueError("parents must be 'create' or 'existing'")
    if parents == "existing" and into is None:
        raise ValueError("parents='existing' requires an existing graph in into")
    if source_scope is not None and (
        not isinstance(source_scope, str) or not source_scope.strip()
    ):
        raise ValueError("source_scope must be a non-empty string or None")
    if release is not None and (not isinstance(release, str) or not release.strip()):
        raise ValueError("release must be a non-empty string or None")

    inputs = (
        ("patients", patients), ("exams", exams), ("findings", findings), ("images", images), ("rois", rois),
        ("hormone_history", hormone_history), ("procedure_history", procedure_history),
        ("body_measurements", body_measurements), ("cancer_history", cancer_history),
        ("procedures", procedures), ("pathology", pathology), ("magview", magview), ("registry", registry),
    )
    for table, value in inputs:
        _check_table_input(table, value)
    column_maps = resolve_columns(columns, levels=levels)
    selectors = _resolve_source_keys(source_keys)
    graph = into or DatasetGraph(source_scope=source_scope)
    requested = requested_spaces(spaces, graph.primary_space)
    resolved_scope = source_scope or graph.source_scope
    issues: list[Issue] = []

    headers: dict[str, int] = {}
    materialized = {
        table: _materialize(value, table, selectors[table], resolved_scope, issues, headers)
        for table, value in inputs
    }
    materialized, space_plan = resolve_spaces(materialized, graph, column_maps, columns or {}, requested,
                                              table_versions, phi_pairs, issues)
    invalid = {identifier(value) for value in invalid_accessions}
    materialized = _retain_invalid_accessions(materialized, graph, column_maps, invalid, mode, parents, issues)
    supplied = [table for table, value in inputs if value is not None]
    read = {table: len(materialized[table]) + headers.get(table, 0) for table in supplied}
    if parents == "existing":
        materialized = _keep_existing_parents(materialized, graph, column_maps, issues)
    counts = MappingProxyType({table: TableCounts(read[table], read[table] - headers.get(table, 0)
                                                  - len(materialized[table]))
                               for table in supplied})

    magview_rows = materialized["magview"]
    projected = _project_core_rows(magview_rows, column_maps)
    core_rows = {
        "patients": materialized["patients"] + projected["patients"],
        "exams": materialized["exams"] + projected["exams"],
        "findings": materialized["findings"] + projected["findings"],
    }
    # Source patient claims per accession, applied once after every adapter ran.
    claims: Claims = {}
    _load_patients(core_rows["patients"], graph, column_maps["patients"], mode, issues)
    _load_exams(core_rows["exams"], graph, column_maps["exams"], mode, issues, claims)
    finding_references = {
        key for table, grain in (("procedures", "procedures"), ("pathology", "pathology"),
                                 ("magview", "procedures"), ("magview", "pathology"))
        for row in materialized[table]
        if (key := _semantic_key(row.mapping, column_maps[grain], ("accession", "finding_number"))) is not None
    }
    _load_findings(core_rows["findings"], graph, column_maps["findings"], mode, issues,
                   resolved_scope, claims, finding_references)
    _load_body_measurements(materialized["body_measurements"], graph, column_maps["body_measurements"], mode, issues)

    history_patients = _load_history(
        materialized["hormone_history"],
        graph,
        column_maps["hormone_history"],
        mode,
        issues,
        kind="medication",
    )
    history_patients |= _load_history(
        materialized["procedure_history"],
        graph,
        column_maps["procedure_history"],
        mode,
        issues,
        kind="reported_procedure",
    )
    history_patients |= _load_history(
        materialized["cancer_history"],
        graph,
        column_maps["cancer_history"],
        mode,
        issues,
        kind="cancer",
    )

    # Source adapters share the one normalized invocation snapshot.
    from embed_data_graph.sources.embed.clinical import _load_clinical
    from embed_data_graph.sources.embed.imaging import _load_imaging

    _load_clinical(
        procedures=[item.mapping for item in materialized["procedures"]],
        pathology=[item.mapping for item in materialized["pathology"]],
        magview=[item.mapping for item in materialized["magview"]],
        registry=[item.mapping for item in materialized["registry"]],
        graph=graph,
        columns=column_maps,
        mode=mode,
        issues=issues,
        claims=claims,
    )
    _load_imaging(
        images=[item.mapping for item in materialized["images"]],
        rois=None if rois is None else [item.mapping for item in materialized["rois"]],
        graph=graph,
        columns=column_maps,
        mode=mode,
        issues=issues,
        claims=claims,
        create_images=parents == "create",
    )
    apply_space_pairs(graph, space_plan, mode, issues)
    _apply_patient_claims(graph, claims, mode, release)
    _report_patient_conflicts(graph, claims, materialized["images"], column_maps["images"], issues)
    _report_history_anchors(graph, history_patients, issues)
    graph._loads += 1
    route_values(graph, column_maps, materialized, space_plan.raw_rows, space_plan.table_spaces,
                 release=release, source_scope=resolved_scope, load=graph._loads, merge=mode == "merge",
                 issues=issues)

    if issues:
        graph.load_issues = tuple(dict.fromkeys((*graph.load_issues, *issues)))
    return LoadReport(graph=graph, issues=tuple(issues), source_scope=resolved_scope, counts=counts)


# Tables whose accession is context rather than part of a row's identity: a
# sentinel accession there drops only the exam link, never the row (D5).
_ACCESSION_CONTEXT_TABLES = frozenset({
    "patients", "images", "hormone_history", "procedure_history", "cancer_history", "body_measurements",
})


def _retain_invalid_accessions(
    tables: Mapping[str, list[_InputRow]], graph: DatasetGraph,
    columns: Mapping[str, Mapping[str, Optional[str]]], invalid: set[Optional[str]],
    mode: str, parents: str, issues: list[Issue],
) -> dict[str, list[_InputRow]]:
    from embed_data_graph.sources.embed.clinical import _invalid_accession_clinical_records

    result: dict[str, list[_InputRow]] = {}
    for table, rows in tables.items():
        result[table] = []
        snapshots: dict[Optional[str], list[InvalidAccessionRecord]] = {}
        clinical_snapshots: dict[Optional[str], list[UnresolvedClinicalRecord]] = {}
        context_rows = 0
        for row in rows:
            cmap = columns[table]
            accession = _id_at(row.mapping, cmap.get("accession"))
            patient_id = _id_at(row.mapping, cmap.get("patient_id"))
            if accession is None or accession not in invalid:
                result[table].append(row)
                if patient_id is not None:
                    snapshots.setdefault(patient_id, [])
                continue
            if table in _ACCESSION_CONTEXT_TABLES:
                # The accession is only context here, so the row still loads,
                # with the sentinel treated as a missing accession (D5).
                physical = cmap["accession"]
                assert physical is not None
                result[table].append(replace(row, mapping={**row.mapping, physical: None}))
                context_rows += 1
                continue
            if parents == "existing" and (patient_id is None or graph.patient(patient_id) is None):
                # Left for the parents filter, which counts it once per table.
                result[table].append(row)
                continue
            grains = ("patients", "exams", "findings", "procedures", "pathology", "magview") if table == "magview" else (table,)
            values = {f"{grain}.{name}": scalar(row.mapping[physical])
                      for grain in grains for name, physical in columns[grain].items()
                      if physical is not None and physical in row.mapping}
            record = InvalidAccessionRecord(patient_id, accession, table, values, row.source)
            snapshots.setdefault(patient_id, []).append(record)
            clinical_snapshots.setdefault(patient_id, []).extend(
                _invalid_accession_clinical_records(row.mapping, table, columns)
            )
            issues.append(issue("invalid_accession", "Invalid accession retained without an exam identity", source=row.source, subject=("patient", patient_id) if patient_id is not None else None, context={"patient_id": patient_id, "accession_number": accession, "table": table}))
        if context_rows:
            issues.append(issue("invalid_accession_context", "Rows with an invalid accession loaded without an exam link", context={"table": table, "rows": context_rows}))
        for patient_id, records in snapshots.items():
            patient = (graph.patient(patient_id) or (_ensure_patient(graph, patient_id) if records else None)) if patient_id is not None else None
            address = ("invalid_accession", table, ("patient", patient_id))
            if mode == "merge":
                if not records:
                    continue
                issues.append(issue("unkeyed_merge_requires_identity", "Incoming invalid-accession rows appended without identity matching", subject=("patient", patient_id), context={"patient_id": patient_id, "table": table}))
                previous = graph.unresolved_records.get(address, ())
                records = [entry["record"] for entry in previous] + records
            if patient is not None:
                patient._invalid_accessions[table] = tuple(records)
            if records:
                graph.unresolved_records[address] = [{"record": r, "reason": r.reason, "kind": table} for r in records]
            else:
                graph.unresolved_records.pop(address, None)
            clinical_address = ("invalid_accession_clinical", table, ("patient", patient_id))
            clinical_records = clinical_snapshots.get(patient_id, [])
            if mode == "merge":
                clinical_records = [entry["record"] for entry in graph.unresolved_records.get(clinical_address, ())] + clinical_records
            if patient is not None:
                patient._set_unresolved_clinical(clinical_address, clinical_records)
            if clinical_records:
                graph.unresolved_records[clinical_address] = [
                    {"record": r, "reason": r.reason, "kind": r.kind} for r in clinical_records
                ]
            else:
                graph.unresolved_records.pop(clinical_address, None)
    return result


def _retain_unkeyed_findings(
    rows: Sequence[_InputRow], graph: DatasetGraph, columns: Mapping[str, Optional[str]],
    mode: str, issues: list[Issue], claims: Claims,
) -> list[_InputRow]:
    keyed = []
    snapshots: dict[tuple[str, str], list[UnkeyedFinding]] = {}
    for row in rows:
        accession = _id_at(row.mapping, columns.get("accession"))
        number = _id_at(row.mapping, columns.get("finding_number"))
        if accession is None:
            keyed.append(row)
            continue
        snapshots.setdefault((accession, row.table), [])
        if number is not None:
            keyed.append(row)
            continue
        exam = _ensure_exam(graph, accession)
        _claim_exam_from_rows(graph, exam, [row], columns, claims)
        def raw(name: str) -> Any:
            physical = columns.get(name)
            return row.mapping.get(physical) if physical is not None else None
        record = UnkeyedFinding(
            accession, _interpretation(_decoder(vocabulary.ASSESSMENT)(raw("assessment")),
                                       _decoder(vocabulary.RECOMMENDATION)(raw("recommendation")), row.source),
            {name: _decoder(vocab)(raw(name)) for name, vocab in FINDING_DESCRIPTORS.items() if not is_missing(raw(name))},
            row.source,
            reported_laterality=_finding_laterality(
                {"laterality": None if is_missing(raw("laterality")) else Laterality.coerce(raw("laterality"))},
                {}, [row], columns,
            ),
        )
        snapshots[(accession, row.table)].append(record)
        issues.append(issue("missing_finding_identity", f"Assessment retained on exam without finding number ({columns.get('finding_number') or 'unbound'})", source=row.source, subject=("exam", accession), context={"accession_number": accession, "missing_fields": ("finding_number",),
                                                        "columns": {"finding_number": columns.get("finding_number")}}))
    for (accession, table), records in snapshots.items():
        exam = _ensure_exam(graph, accession)
        if mode == "merge":
            if not records:
                continue
            issues.append(issue("unkeyed_merge_requires_identity", "Incoming unkeyed assessments appended without identity matching", subject=("exam", accession), context={"accession_number": accession}))
            records = [*exam._unkeyed_findings.get(table, ()), *records]
        exam._unkeyed_findings[table] = tuple(records)
        address = ("unkeyed_finding", table, ("exam", accession))
        if records:
            graph.unresolved_records[address] = [{"record": r, "reason": r.reason, "kind": "finding"} for r in records]
        else:
            graph.unresolved_records.pop(address, None)
    return keyed


def _check_table_input(table: str, value: Any) -> None:
    """Reject inputs that are clearly not rows, instead of loading nothing from them."""

    if isinstance(value, (str, bytes, os.PathLike)):
        raise TypeError(
            f"{table}= received a path or text ({value!r}); this library does not read files. "
            "Read the table first and pass its rows or a DataFrame."
        )
    if isinstance(value, Mapping):
        raise TypeError(f"{table}= received a single mapping; pass an iterable of row mappings, such as [row].")


def _resolve_source_keys(
    source_keys: Optional[Mapping[str, SourceKeySelector]],
) -> dict[str, Optional[SourceKeySelector]]:
    tables = (
        "patients",
        "exams",
        "findings",
        "images",
        "rois",
        "hormone_history",
        "procedure_history",
        "body_measurements",
        "cancer_history",
        "procedures",
        "pathology",
        "magview",
        "registry",
    )
    resolved: dict[str, Optional[SourceKeySelector]] = {table: None for table in tables}
    if source_keys is None:
        return resolved
    if not isinstance(source_keys, Mapping):
        raise TypeError("source_keys must be a mapping")
    unknown = set(source_keys).difference(resolved)
    if unknown:
        names = ", ".join(sorted(str(name) for name in unknown))
        raise ValueError(f"Unknown source_keys table(s): {names}; valid tables: {', '.join(resolved)}")
    for table, selector in source_keys.items():
        if not callable(selector) and not (
            isinstance(selector, str) and selector.strip()
        ):
            raise TypeError(
                f"source_keys[{table!r}] must be a non-empty column name or callable"
            )
        resolved[table] = selector
    return resolved


def _materialize(
    table: Any,
    table_name: str,
    source_key: Optional[SourceKeySelector],
    source_scope: str,
    issues: list[Issue],
    headers: dict[str, int],
) -> list[_InputRow]:
    if table is None:
        return []
    try:
        records = iter_records(table, key=source_key)
        result: list[_InputRow] = []
        skipped: list[int] = []
        for record in records:
            source = _record_source(record, source_scope, table_name)
            for table_issue in record.issues:
                issues.append(
                    issue(registered(table_issue.code), table_issue.message, source=source, context={
                            "table": table_name,
                            "ordinal": table_issue.ordinal,
                            "key_name": table_issue.key_name,
                            "raw_key": table_issue.raw_key,
                        })
                )
            if _is_header_row(record.mapping):
                skipped.append(record.ordinal)
                continue
            result.append(
                _InputRow(
                    table=table_name,
                    mapping=record.mapping,
                    source=source,
                    ordinal=record.ordinal,
                )
            )
        if skipped:
            headers[table_name] = len(skipped)
            issues.append(issue("repeated_header_rows", "Rows repeating the column names were skipped",
                                context={"table": table_name, "rows": len(skipped), "ordinals": tuple(skipped)}))
        return result
    except TableNormalizationError as error:
        issues.append(
            issue(registered(error.code), str(error), context={"table": table_name, "ordinal": error.ordinal})
        )
        return []


def _is_header_row(row: Mapping[str, Any]) -> bool:
    """Whether every cell of ``row`` is its own column name: a CSV header repeated in the data.

    Such a row carries no values, only names, so loading it would invent an
    image or exam keyed by a column name (``anon_dicom_path``, ``acc_anon``).
    """

    return bool(row) and all(isinstance(value, str) and value.strip() == str(name).strip()
                             for name, value in row.items())


def _record_source(
    record: TableRecord,
    source_scope: str,
    table_name: str,
) -> Optional[SourceRef]:
    if record.source_key is None:
        return None
    return SourceRef(source_scope, table_name, record.source_key)


# The identity fields whose absent targets each table's rows would register.
# ROI rows address images and are scoped by the imaging adapter instead.
_CREATED_PARENTS: dict[str, tuple[str, ...]] = {
    "patients": ("patient_id",),
    "exams": ("patient_id", "accession"),
    "findings": ("patient_id", "accession"),
    "images": ("patient_id", "accession"),
    "hormone_history": ("patient_id",),
    "procedure_history": ("patient_id",),
    "body_measurements": ("patient_id",),
    "cancer_history": ("patient_id",),
    "procedures": ("patient_id", "accession"),
    "pathology": ("patient_id", "accession"),
    "registry": ("patient_id",),
    "magview": ("patient_id", "accession"),
}


def _keep_existing_parents(
    materialized: Mapping[str, list[_InputRow]],
    graph: DatasetGraph,
    columns: Mapping[str, Mapping[str, Optional[str]]],
    issues: list[Issue],
) -> dict[str, list[_InputRow]]:
    """Drop rows that would add a patient or exam, counting them per table.

    Membership is read once, before any adapter runs, so the rows of one call
    cannot admit each other and the outcome does not depend on table order.
    """

    result: dict[str, list[_InputRow]] = {}
    for table, rows in materialized.items():
        fields = _CREATED_PARENTS.get(table)
        if fields is None:
            result[table] = rows
            continue
        kept = [row for row in rows if _parents_present(row.mapping, table, fields, graph, columns[table])]
        if len(kept) < len(rows):
            issues.append(outside_graph_issue(table, len(rows) - len(kept)))
        result[table] = kept
    return result


def _parents_present(
    row: Mapping[str, Any],
    table: str,
    fields: Sequence[str],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
) -> bool:
    """Return whether the row addresses a patient or exam and all are present."""

    patient = _id_at(row, columns.get("patient_id")) if "patient_id" in fields else None
    if table == "images" and patient is None:
        # The imaging adapter claims the patient named by an EMBED path.
        from embed_data_graph.sources.embed.imaging import _parse_embed_path

        parsed = _parse_embed_path(_id_at(row, columns.get("source_path")))
        patient = parsed["patient_id"] if parsed else None
    accession = _id_at(row, columns.get("accession")) if "accession" in fields else None
    if patient is None and accession is None:
        return False
    return (patient is None or graph.patient(patient) is not None) and (
        accession is None or graph.exam(accession) is not None
    )


def _project_core_rows(
    rows: Sequence[_InputRow],
    columns: Mapping[str, Mapping[str, Optional[str]]],
) -> dict[str, list[_InputRow]]:
    result: dict[str, list[_InputRow]] = {
        "patients": [],
        "exams": [],
        "findings": [],
    }
    for row in rows:
        for grain, identity in (
            ("patients", ("patient_id",)),
            ("exams", ("accession",)),
            ("findings", ("accession", "finding_number")),
        ):
            cmap = columns[grain]
            if _semantic_key(row.mapping, cmap, identity) is not None or (
                grain == "findings" and _id_at(row.mapping, cmap.get("accession")) is not None
                and any(cmap.get(field) in row.mapping for field in ("finding_number", "assessment", "recommendation"))
            ):
                result[grain].append(row)
    return result


def _load_patients(
    rows: Sequence[_InputRow],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    mode: str,
    issues: list[Issue],
) -> None:
    """Record patient attributes per exam context and derive stable scalars.

    Patient attributes repeat on every exam row and may legitimately change
    over time. Each row contributes an observation for its exam context
    (accession and exam date); refresh replaces the observation for a supplied
    context and merge fills it. The scalar attribute keeps a value only when
    every observation of the patient agrees; otherwise consumers choose one
    with ``Patient.attribute_as_of``.

    A row without the date column addresses the one dated context its
    accession already has, in the graph or among this call's dated rows, so an
    undated correction replaces that observation instead of adding another.
    """

    converters = {
        "cohort_number": identifier,
        "sex": text,
        "race": text,
        "ethnicity": text,
        "birth_year": _birth_year_value,
        "menarche_age": number,
        "menopause_age": number,
        "live_births": number,
    }
    groups = _group_rows(rows, columns, ("patient_id",), "patient", issues)
    for key in sorted(groups, key=repr):
        patient = _ensure_patient(graph, key)
        date_column = columns.get("context_date")
        contexts: dict[tuple[Optional[str], Optional[date]], list[_InputRow]] = {}
        dates: dict[Optional[str], set[Optional[date]]] = {}
        for item in patient.attribute_observations:
            dates.setdefault(item.accession_number, set()).add(item.context_date)
        undated: list[tuple[Optional[str], _InputRow]] = []
        for row in groups[key]:
            accession = _id_at(row.mapping, columns.get("accession"))
            if date_column is None or date_column not in row.mapping:
                undated.append((accession, row))
                continue
            context_date = _date_value(row.mapping.get(date_column))
            dates.setdefault(accession, set()).add(context_date)
            contexts.setdefault((accession, context_date), []).append(row)
        for accession, row in undated:
            known = dates.get(accession, set())
            context_date = next(iter(known)) if len(known) == 1 else None
            contexts.setdefault((accession, context_date), []).append(row)
        touched: set[str] = set()
        for accession, context_date in sorted(contexts, key=repr):
            context_rows = contexts[accession, context_date]
            fields, conflicts = _combine_fields(context_rows, columns, converters, "patient", key, issues)
            updates = _updates_for_mode(fields, conflicts, mode)
            if mode == "merge":
                current = {
                    item.attribute: item.value
                    for item in patient.attribute_observations
                    if item.accession_number == accession and item.context_date == context_date
                }
                reconcile_merge({name: current.get(name) for name in updates}, updates, grain="patient", key=key, issues=issues)
            for attribute, value in updates.items():
                patient.add_attribute_observation(
                    PatientAttributeObservation(attribute, value, accession, context_date)
                )
                touched.add(attribute)
        scalars = {}
        # Intake answers such as menarche age vary over time by design; only
        # the declared stable attributes get a scalar on the patient.
        for attribute in sorted(touched & _PATIENT_SCALARS):
            values: list[Any] = []
            for item in patient.attribute_observations:
                if item.attribute == attribute and item.value is not None and item.value not in values:
                    values.append(item.value)
            scalars[attribute] = values[0] if len(values) == 1 else None
        if scalars:
            graph._apply_update(patient, dict(scalars))


_PATIENT_SCALARS = frozenset({"sex", "race", "ethnicity", "birth_year", "cohort_number"})
_BODY_MEASURES = ("height_inches", "weight_pounds", "bmi")


def _load_body_measurements(
    rows: Sequence[_InputRow],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    mode: str,
    issues: list[Issue],
) -> None:
    """Record dated body measures as patient attribute observations.

    The table has no accession, so each value is dated by its collection date
    alone. A measure whose column no row supplies is left unchanged; a date on
    which a measure has no value adds no observation of it.
    """

    groups = _group_rows(rows, columns, ("patient_id",), "body_measurement", issues)
    date_column = columns.get("measured_date")
    for key in sorted(groups, key=repr):
        patient = _ensure_patient(graph, key)
        for measure in _BODY_MEASURES:
            column = columns.get(measure)
            if not _column_supplied(groups[key], column):
                continue
            by_date: dict[Optional[date], list[Any]] = {}
            for row in groups[key]:
                measured = _date_value(row.mapping.get(date_column)) if date_column else None
                raw = row.mapping.get(column) if column else None
                value = number(raw)
                if value is None and not is_missing(scalar(raw)):
                    issues.append(
                        issue("body_measurement_numeric_parse", "Body measurement is not a number and is dropped", subject=("patient", key), context={"patient_id": key, "measure": measure, "value": raw}, source=row.source)
                    )
                values = by_date.setdefault(measured, [])
                if value is not None and value not in values:
                    values.append(value)
            current = {item.context_date: item.value for item in patient.attribute_history(measure)}
            incoming: dict[Optional[date], Any] = {}
            for measured, values in by_date.items():
                if not values:
                    continue  # Nothing was measured for this measure on this date.
                if len(values) > 1:
                    issues.append(
                        issue("conflicting_body_measurement", "Same-day body measurements disagree and become unknown", subject=("patient", key), context={"patient_id": key, "measure": measure, "date": measured, "values": values})
                    )
                incoming[measured] = values[0] if len(values) == 1 else None
            if mode == "merge":
                updates = {measured: value for measured, value in incoming.items() if value is not None}
                for measured, value in list(updates.items()):
                    existing = current.get(measured)
                    if existing is not None and existing != value:
                        updates[measured] = None
                        issues.append(
                            issue("conflicting_body_measurement", "Merged body measurement conflicts with the stored value and became unknown", subject=("patient", key), context={"patient_id": key, "measure": measure, "date": measured, "values": [existing, value]})
                        )
                incoming = {**current, **updates}
            patient.replace_attribute_history(
                measure,
                [PatientAttributeObservation(measure, value, None, measured) for measured, value in incoming.items()],
            )


def _load_exams(
    rows: Sequence[_InputRow],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    mode: str,
    issues: list[Issue],
    claims: Claims,
) -> None:
    groups = _group_rows(rows, columns, ("accession",), "exam", issues)
    for key in sorted(groups, key=repr):
        group = groups[key]
        exam = _ensure_exam(graph, key)
        fields, conflicts = _combine_fields(
            group,
            columns,
            {
                "exam_date": text,
                "accession_type": text,
                "total_left_findings": number,
                "total_right_findings": number,
                "exam_description": text,
                "density": _decoder(vocabulary.DENSITY),
                "exam_type": _decoder(vocabulary.EXAM_TYPE, uppercase=False),
                "visit_type": _decoder(vocabulary.VISIT_TYPE),
                "modality": _decoder(vocabulary.EXAM_MODALITY),
                "patient_age": number,
                "location_id": identifier,
            },
            "exam",
            key,
            issues,
        )
        renamed = {"exam_description": "description"}
        updates = _updates_for_mode(
            {renamed.get(name, name): value for name, value in fields.items()},
            {renamed.get(name, name): value for name, value in conflicts.items()},
            mode,
        )
        if mode == "merge":
            reconcile_merge(_current(exam, updates), updates, grain="exam", key=key, issues=issues)
        if updates:
            graph.update(exam, **updates)
        _claim_exam_from_rows(graph, exam, group, columns, claims)


def _split_finding_groups(
    groups: dict[Any, list[_InputRow]],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    issues: list[Issue],
    source_references: set[Any],
) -> tuple[dict[Any, list[_InputRow]], dict[Any, str]]:
    """Separate populated sides without changing ordinary two-part keys.

    Missing sides do not initiate a split. Once a number is split, rows without
    a side have their own UNKNOWN bucket, and supplied nulls have a B bucket.
    Previously split numbers remain split on partial refreshes.
    """

    source_keys = set(groups) | source_references
    reserved = source_keys | {finding.key for finding in graph.findings}
    clinical_entities: list[Union[Procedure, Pathology]] = [*graph.procedures, *graph.pathology]
    for entity in clinical_entities:
        reserved.update(entity.finding_references)

    def allocate(accession: str, number: str, side: Laterality) -> tuple[str, str]:
        candidate = f"{number}~{side.value}"
        while (accession, candidate) in reserved:
            candidate += "~"
        key = (accession, candidate)
        reserved.add(key)
        return key

    known: dict[Any, dict[Laterality, Finding]] = {}
    for finding in graph.findings:
        number = finding.source_finding_number
        if number is None:
            continue
        # A later source number may literally equal an allocated split number.
        # Move the generated key first, preserving its existing graph links.
        if finding.key in source_keys:
            graph.rekey(finding, finding_number=allocate(finding.accession_number, number, finding.laterality)[1])
        known.setdefault((finding.accession_number, number), {})[finding.laterality] = finding

    result: dict[Any, list[_InputRow]] = {}
    sources: dict[Any, str] = {}
    column = columns.get("laterality")
    for key in sorted(groups, key=repr):
        group = groups[key]
        populated = {Laterality.coerce(value) for row in group
                     if (value := cell(row.mapping, column)) is not None}
        populated.discard(Laterality.UNKNOWN)
        siblings = known.get(key, {})
        if len(populated) < 2 and not siblings:
            result[key] = group
            continue
        accession, number = key
        buckets: dict[Laterality, list[_InputRow]] = {}
        for row in group:
            value = cell(row.mapping, column)
            side = (Laterality.BILATERAL if value is None and column in row.mapping
                    else Laterality.coerce(value))
            buckets.setdefault(side, []).append(row)
        existing = graph.finding(accession, number)
        sides = set(buckets) | set(siblings)
        if existing is not None and existing.laterality is not Laterality.UNKNOWN:
            sides.add(existing.laterality)
        issues.append(issue("duplicate_finding_number", "Finding number is shared by different sides", context={"grain": "finding", "key": key, "accession": accession,
                     "finding_number": number,
                     "sides": sorted(side.value for side in sides)}))
        if existing is not None:
            # Existing number-only clinical links must not silently choose the
            # side of an object we reuse. Keep their original unresolved key.
            references = [(entity, set(entity.finding_references))
                          for entity in clinical_entities
                          if key in entity.finding_references]
            if existing.laterality is not Laterality.UNKNOWN:
                new_key = allocate(accession, number, existing.laterality)
                graph.update(existing, finding_number=new_key[1], source_finding_number=number)
                siblings[existing.laterality] = existing
                for entity, keys in references:
                    graph.update(entity, finding_references=keys)
            else:
                # An earlier UNKNOWN aggregate cannot safely seed either side.
                graph.remove(existing)
        for side, side_rows in sorted(buckets.items(), key=lambda item: item[0].value):
            sibling = siblings.get(side)
            split_key = sibling.key if sibling is not None else allocate(accession, number, side)
            result[split_key] = side_rows
            sources[split_key] = number
    return result, sources


def _load_findings(
    rows: Sequence[_InputRow],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    mode: str,
    issues: list[Issue],
    source_scope: str,
    claims: Claims,
    source_references: set[Any],
) -> None:
    rows = _retain_unkeyed_findings(rows, graph, columns, mode, issues, claims)
    groups = _group_rows(
        rows,
        columns,
        ("accession", "finding_number"),
        "finding",
        issues,
    )
    groups, source_numbers = _split_finding_groups(groups, graph, columns, issues, source_references)
    for key in sorted(groups, key=repr):
        group = groups[key]
        accession, finding_number = key
        exam = _ensure_exam(graph, accession)
        _claim_exam_from_rows(graph, exam, group, columns, claims)
        fields, conflicts = _combine_fields(
            group,
            columns,
            {
                "laterality": lambda value: Laterality.coerce(value),
                "finding_type": text,
                "assessment": _decoder(vocabulary.ASSESSMENT),
                "recommendation": _decoder(vocabulary.RECOMMENDATION),
                "record_type": text,
                "location": _raw_value,
                "depth": _raw_value,
                "distance": _raw_value,
                **{name: _decoder(table) for name, table in FINDING_DESCRIPTORS.items()},
            },
            "finding",
            key,
            issues,
        )
        laterality = _finding_laterality(fields, conflicts, group, columns)
        if laterality is Laterality.BILATERAL:
            # A supplied null side is a populated bilateral fact, so merge
            # applies it like any other supplied value.
            fields["laterality"] = laterality
        record_type = _finding_record_type(fields.get("record_type"), source_numbers.get(key, finding_number))
        interpretation = _interpretation(
            fields.get("assessment"),
            fields.get("recommendation"),
            _semantic_source(group),
        )
        existing = graph.get("finding", key)
        # Anatomy combines side, location, depth and distance; a component the
        # rows do not supply keeps the finding's stored value.
        anatomy = _finding_anatomy(
            _anatomy_inputs(existing, fields, conflicts, mode),
            _effective_side(existing, fields, conflicts, laterality, mode),
            group,
            source_scope,
            key,
            issues,
        )
        source = _semantic_source(group)
        evidence = anatomy["evidence"]
        warnings = anatomy["warnings"]
        updates = {
            "laterality": laterality,
            "finding_type": fields.get("finding_type"),
            "interpretation": interpretation,
            "anatomical_position": anatomy["position"],
            "source_location_codes": anatomy["location_codes"],
            "source_depth_codes": anatomy["depth_codes"],
            "source_distance_codes": anatomy["distance_codes"],
            "normalization_evidence": evidence,
            "normalization_warnings": warnings,
            "record_type": record_type,
        }
        dependencies = {
            "interpretation": ("assessment", "recommendation"),
            "anatomical_position": ("laterality", "location", "depth", "distance"),
            "normalization_evidence": ("laterality", "location", "depth", "distance"),
            "normalization_warnings": ("laterality", "location", "depth", "distance"),
        }
        managed_updates = {}
        for name, value in updates.items():
            semantics = dependencies.get(name, (_finding_field(name),))
            if not any(semantic in fields for semantic in semantics):
                continue
            if mode == "refresh" or any(conflicts.get(semantic) or fields.get(semantic) is not None for semantic in semantics):
                managed_updates[name] = value
        updates = managed_updates
        descriptors = _finding_descriptors(existing, fields, conflicts, mode, key, issues)
        if descriptors is not None:
            updates["descriptors"] = descriptors
        if existing is not None and mode == "merge":
            scalars = {name: updates[name] for name in ("laterality", "finding_type") if name in updates}
            reconcile_merge(_current(existing, scalars), scalars, grain="finding", key=key, issues=issues)
            updates.update(scalars)
        if existing is not None and "interpretation" in updates and existing.interpretation is not None:
            # Interpretations share the finding grain; refresh their bound fields
            # without discarding a consumer's live reference or extension state.
            current = existing.interpretation
            for name in ("assessment", "recommendation"):
                if name in fields and (
                    mode == "refresh" or conflicts.get(name) or fields.get(name) is not None
                ):
                    change = {name: fields.get(name)}
                    if mode == "merge":
                        reconcile_merge(_current(current, change), change, grain="finding", key=key, issues=issues)
                    current.update(**change)
            updates["interpretation"] = current
        if existing is None:
            finding = Finding(
                accession_number=accession,
                laterality=laterality,
                finding_number=finding_number,
                source_finding_number=source_numbers.get(key),
                finding_type=updates.get("finding_type"),
                interpretation=updates.get("interpretation"),
                anatomical_position=updates.get("anatomical_position"),
                source_location_codes=updates.get("source_location_codes", {}),
                source_depth_codes=updates.get("source_depth_codes", {}),
                source_distance_codes=updates.get("source_distance_codes", {}),
                normalization_evidence=updates.get("normalization_evidence", ()),
                descriptors=updates.get("descriptors", {}),
                normalization_warnings=updates.get("normalization_warnings", ()),
                record_type=updates.get("record_type", record_type),
                source=source,
            )
            graph.register(finding)
        elif updates:
            graph.update(existing, **updates)


def _load_history(
    rows: Sequence[_InputRow],
    graph: DatasetGraph,
    columns: Mapping[str, Optional[str]],
    mode: str,
    issues: list[Issue],
    *,
    kind: str,
) -> set[str]:
    """Apply one history table and return the patients it addressed."""

    groups = _group_rows(rows, columns, ("patient_id",), f"{kind}_history", issues)
    normalizer: Callable[..., Any] = _HISTORY_NORMALIZERS[kind]
    observation_type = _HISTORY_TYPES[kind]
    for patient_id in sorted(groups, key=repr):
        patient = _ensure_patient(graph, patient_id)
        observations: list[Any] = []
        for row in groups[patient_id]:
            source = row.source
            record_id = _id_at(row.mapping, columns.get("record_id"))
            observation, row_issues = normalizer(row.mapping, columns, source, record_id=record_id)
            issues.extend(row_issues)
            if observation is not None and isinstance(observation, observation_type):
                observations.append(observation)
        if not observations and not groups[patient_id]:
            continue
        _apply_history_snapshot(
            patient,
            observations,
            kind,
            mode,
            issues,
        )
    return {patient_id for patient_id in groups}


def _report_history_anchors(graph: DatasetGraph, patient_ids: set[str], issues: list[Issue]) -> None:
    """Report, once per call, loaded history whose known-on date cannot be resolved.

    Checked after every grain of the call is loaded. A context exam that is not
    in the graph is not reported, because exams are often loaded in another
    call and ``history_known_on`` resolves on each access.
    """

    reasons: dict[str, int] = {}
    for patient_id in sorted(patient_ids):
        patient = graph.patient(patient_id)
        if patient is None:
            continue
        for item in patient.history_observations:
            reason = patient._history_anchor(item)[1]
            if reason is not None and reason != "context_exam_not_loaded":
                reasons[reason] = reasons.get(reason, 0) + 1
    if reasons:
        issues.append(
            issue("history_known_on_unresolved", "Reported history without a resolvable context exam date is left out of history_as_of", context={"observations": sum(reasons.values()), "reasons": dict(sorted(reasons.items()))})
        )


def _apply_history_snapshot(
    patient: Any,
    incoming: Sequence[Any],
    kind: str,
    mode: str,
    issues: list[Issue],
) -> None:
    current = list(patient.history_observations)
    other = [item for item in current if not _history_kind(item, kind)]
    old_facts = [item for item in current if _history_kind(item, kind) and item.record_id is None]
    keyed = {item.record_id: item for item in current if _history_kind(item, kind) and item.record_id is not None}
    incoming_groups: dict[str, list[Any]] = {}
    facts = []
    for item in incoming:
        if item.record_id is None:
            facts.append(item)
        else:
            incoming_groups.setdefault(item.record_id, []).append(item)
    managed = _HISTORY_MANAGED[kind]
    for record_id, observations in incoming_groups.items():
        target = keyed.get(record_id)
        updates: dict[str, Any] = {}
        for field in managed:
            candidates: list[tuple[Any, Any]] = []
            for observation in observations:
                value: Any = getattr(observation, field, None)
                comparable = value.to_dict() if hasattr(value, "to_dict") else value
                if value is not None and not any(_same(comparable, existing[0]) for existing in candidates):
                    candidates.append((comparable, value))
            if len(candidates) > 1:
                issues.append(issue("conflicting_history_field", "Conflicting reported record values become unknown", subject=("patient", patient.patient_id), context={"patient_id":patient.patient_id,"record_id":record_id,"field":field}))
                updates[field] = None
            elif candidates:
                updates[field] = candidates[0][1]
            elif mode == "refresh":
                updates[field] = None
        if target is None:
            target = observations[0]
        target.update(**updates)
        keyed[record_id] = target
    if mode == "merge":
        if facts:
            issues.append(issue("history_merge_requires_record_id", "Unkeyed history merge requires supplied record IDs; existing facts preserved", subject=("patient", patient.patient_id), context={"patient_id":patient.patient_id,"kind":kind}))
        facts = old_facts
    elif not facts and incoming_groups:
        facts = old_facts
    _set_history_values(patient, other + list(keyed.values()) + facts)


_HISTORY_NORMALIZERS: dict[str, Callable[..., Any]] = {
    "medication": normalize_medication_history,
    "reported_procedure": normalize_procedure_history,
    "cancer": normalize_cancer_history,
}
_HISTORY_TYPES: dict[str, type] = {
    "medication": MedicationHistoryObservation,
    "reported_procedure": ProcedureHistoryObservation,
    "cancer": CancerHistoryObservation,
}
_HISTORY_MANAGED: dict[str, tuple[str, ...]] = {
    "medication": ("category", "medication", "context_accession", "continuous", "current", "reported_duration", "started", "stopped", "comment"),
    "reported_procedure": ("category", "procedure", "context_accession", "laterality", "reported_result"),
    "cancer": (
        "about_relative", "relationship", "category", "cancer_code", "context_accession", "side", "bilateral",
        "premenopausal", "diagnosis_age", "diagnosis_month", "diagnosis_year", "current_age", "brca1", "brca2", "comment",
    ),
}


def _history_kind(item: Any, kind: str) -> bool:
    return isinstance(item, _HISTORY_TYPES[kind])


def _set_history_values(patient: Any, values: Sequence[Any]) -> None:
    patient.replace_history("medication", [item for item in values if isinstance(item, MedicationHistoryObservation)])
    patient.replace_history("procedure", [item for item in values if isinstance(item, ProcedureHistoryObservation)])
    patient.replace_history("cancer", [item for item in values if isinstance(item, CancerHistoryObservation)])


def _ensure_patient(graph: DatasetGraph, patient_id: str) -> Any:
    patient = graph.get("patient", patient_id)
    if patient is not None:
        return patient
    return graph.register(Patient(patient_id))


def _ensure_exam(graph: DatasetGraph, accession: str) -> Any:
    exam = graph.get("exam", accession)
    if exam is not None:
        return exam
    return graph.register(Exam(accession))


def _claim_exam_from_rows(
    graph: DatasetGraph,
    exam: Any,
    rows: Sequence[_InputRow],
    columns: Mapping[str, Optional[str]],
    claims: Claims,
) -> None:
    patient_column = columns.get("patient_id")
    for row in rows:
        patient_id = _id_at(row.mapping, patient_column)
        if patient_id is not None:
            _ensure_patient(graph, patient_id)
            record_claims(claims, exam.accession_number, row.table, (patient_id,))


def _apply_patient_claims(
    graph: DatasetGraph,
    claims: Claims,
    mode: str,
    release: Optional[str] = None,
) -> None:
    """Apply the patient claims one invocation supplied for each exam.

    Claims are kept per source table and release. Refresh replaces the claims
    a table (of the same release) supplied before with the ones it supplies
    now, so reloading a corrected table corrects its claim; claims from other
    tables or releases, and claims added outside the loader, remain. Merge
    adds to the table's claims. The exam's ``asserted_patient_ids`` is their
    union, so the result does not depend on the order in which tables are
    loaded, and an exam two sources give to different patients is left
    without an owner rather than moved to the later one (K17).
    """

    for accession, by_table in claims.items():
        exam = graph.exam(accession)
        supplied = {(table if release is None else f"{table}@{release}"): ids
                    for table, ids in by_table.items() if ids}
        if exam is None or not supplied:
            continue
        current = set(exam.asserted_patient_ids)
        # Only claims the exam still asserts count; a caller may have removed some.
        sources = {table: set(ids) & current for table, ids in getattr(exam, "_claim_sources", {}).items()}
        untracked = current.difference(*sources.values())
        for table, ids in supplied.items():
            sources[table] = set(ids) if mode == "refresh" else sources.get(table, set()) | ids
        graph.set_patient_claims(exam, untracked.union(*sources.values()))
        graph.update(exam, _claim_sources={table: frozenset(ids) for table, ids in sources.items() if ids})


def _report_patient_conflicts(
    graph: DatasetGraph, claims: Claims, image_rows: Sequence[_InputRow],
    image_columns: Mapping[str, Optional[str]], issues: list[Issue],
) -> None:
    """Report exams and image series this load touched that meet two patients.

    Neither is re-parented: an exam with several claimed patients has no
    owner until one is assigned, and images keep their own patient.
    """

    for accession in sorted(claims):
        exam = graph.exam(accession)
        if exam is not None and len(exam.asserted_patient_ids) > 1:
            patients = tuple(sorted(exam.asserted_patient_ids))
            issues.append(issue(
                "exam_patient_conflict", "Exam is claimed by more than one patient; it is not re-parented",
                subject=("exam", accession),
                context={"accession_number": accession, "patient_ids": patients,
                         "owner": exam.patient_id, "owner_explicit": exam.owner_explicit}))
    path_column = image_columns.get("source_path")
    touched: set[str] = set()
    for row in image_rows if path_column is not None else ():
        path = identifier(row.mapping.get(path_column)) if path_column is not None else None
        image = graph.image_at_path(path) if path is not None else None
        if image is not None and image.series_instance_uid is not None:
            touched.add(image.series_instance_uid)
    if not touched:
        return
    series: dict[str, dict[str, list[str]]] = {}
    for image in graph.images:
        uid = image.series_instance_uid
        if uid in touched and image.patient_id is not None:
            series.setdefault(uid, {}).setdefault(image.patient_id, []).append(image.image_id)
    for uid in sorted(series):
        by_patient = series[uid]
        if len(by_patient) > 1:
            issues.append(issue(
                "series_patient_conflict", "Image series spans more than one patient",
                subject=None,  # A series is not a graph entity; its images are listed.
                context={"series_instance_uid": uid, "patient_ids": tuple(sorted(by_patient)),
                         "image_ids": tuple(sorted(i for ids in by_patient.values() for i in ids))}))


def _group_rows(
    rows: Sequence[_InputRow],
    columns: Mapping[str, Optional[str]],
    identity: Sequence[str],
    grain: str,
    issues: list[Issue],
) -> dict[Any, list[_InputRow]]:
    result: dict[Any, list[_InputRow]] = {}
    for row in rows:
        key = _semantic_key(row.mapping, columns, identity)
        if key is None:
            missing = tuple(name for name in identity if _id_at(row.mapping, columns.get(name)) is None)
            bound = {name: columns.get(name) for name in missing}
            named = ", ".join(f"{name} ({column or 'unbound'})" for name, column in bound.items())
            issues.append(
                issue(registered(f"missing_{grain}_identity"), f"{grain} row has no usable semantic identity; missing {named}", source=row.source, context={"table": row.table, "ordinal": row.ordinal, "missing_fields": missing,
                             "columns": bound})
            )
            continue
        result.setdefault(key, []).append(row)
    return result


def _semantic_key(
    row: Mapping[str, Any],
    columns: Mapping[str, Optional[str]],
    identity: Sequence[str],
) -> Any:
    values = tuple(_id_at(row, columns.get(field)) for field in identity)
    if any(value is None for value in values):
        return None
    return values[0] if len(values) == 1 else values


def _combine_fields(
    rows: Sequence[_InputRow],
    columns: Mapping[str, Optional[str]],
    converters: Mapping[str, Callable[[Any], Any]],
    grain: str,
    key: Any,
    issues: list[Issue],
) -> tuple[dict[str, Any], dict[str, bool]]:
    """Combine one group's converted fields; see ``_reconcile.combine``.

    Returns the values and, for every supplied field, whether its rows conflicted.
    """

    bound = {semantic: columns.get(semantic) for semantic in converters}
    values, conflicted = combine(((row.mapping, bound) for row in rows), grain=grain, key=key, issues=issues,
                                 convert=converters)
    return values, {semantic: semantic in conflicted for semantic in values}


def _updates_for_mode(
    fields: Mapping[str, Any],
    conflicts: Mapping[str, bool],
    mode: str,
) -> dict[str, Any]:
    """Select supplied field values to apply: all in refresh, populated in merge."""

    return for_mode(fields, {name for name, conflicted in conflicts.items() if conflicted}, mode == "merge")


def _current(entity: Any, updates: Mapping[str, Any]) -> dict[str, Any]:
    """Return the entity's current values for the fields an update addresses."""

    return {name: getattr(entity, name, None) for name in updates}


_ANATOMY_CODES = {
    "location": "source_location_codes",
    "depth": "source_depth_codes",
    "distance": "source_distance_codes",
}


def _anatomy_inputs(
    existing: Any,
    fields: Mapping[str, Any],
    conflicts: Mapping[str, bool],
    mode: str,
) -> dict[str, Any]:
    """Return the anatomy codes after this snapshot, filling gaps from the finding.

    A supplied component replaces the stored code (an explicit null clears it
    in refresh). An absent column, or a null in merge, keeps the stored code.
    """

    result: dict[str, Any] = {}
    for name, stored in _ANATOMY_CODES.items():
        supplied = name in fields and (mode == "refresh" or conflicts.get(name) or fields[name] is not None)
        if supplied:
            result[name] = fields[name]
        elif existing is not None:
            result[name] = getattr(existing, stored, {}).get(name)
    return result


def _effective_side(
    existing: Any,
    fields: Mapping[str, Any],
    conflicts: Mapping[str, bool],
    laterality: Laterality,
    mode: str,
) -> Laterality:
    """Return the side the finding has after this snapshot, for anatomy.

    This mirrors how the laterality field itself is refreshed or merged: an
    absent side column keeps the stored side, and merge turns a contradiction
    into UNKNOWN.
    """

    if existing is None:
        return laterality
    if "laterality" not in fields:
        return existing.laterality
    if mode == "refresh" or conflicts.get("laterality"):
        return laterality
    current = existing.laterality
    if laterality is Laterality.UNKNOWN:
        return current
    if current is Laterality.UNKNOWN or current is laterality:
        return laterality
    return Laterality.UNKNOWN


def _finding_anatomy(
    fields: Mapping[str, Any],
    laterality: Laterality,
    rows: Sequence[_InputRow],
    source_scope: str,
    key: Any,
    issues: list[Issue],
) -> dict[str, Any]:
    location = fields.get("location")
    depth = fields.get("depth")
    distance_raw = fields.get("distance")
    location_codes = {"location": location} if location is not None else {}
    depth_codes = {"depth": depth} if depth is not None else {}
    distance_codes = {"distance": distance_raw} if distance_raw is not None else {}
    has_anatomy = any(value is not None for value in (location, depth, distance_raw))
    position: Optional[AnatomicalPosition] = None
    evidence: list[FindingNormalizationEvidence] = []
    warnings: list[FindingNormalizationWarning] = []
    source = _semantic_source(rows)
    if has_anatomy:
        normalized = normalize_magview_location(
            laterality=laterality,
            location_code=location,
            depth_code=depth,
        )
        position = normalized.position
        source_fields = {
            "location_code": ("location", location),
            "depth_code": ("depth", depth),
            "laterality": ("laterality", laterality.value),
        }
        for item in normalized.evidence:
            source_field, raw_value = source_fields.get(
                item.field, (item.field, item.raw_value)
            )
            evidence.append(
                FindingNormalizationEvidence(
                    source=source,
                    source_field=source_field,
                    raw_value=raw_value,
                    normalized_kind=item.normalized_kind,
                    normalized_value=item.normalized_value,
                )
            )
        for warning in normalized.warnings:
            source_field, raw_value = source_fields.get(
                warning.field or "", (warning.field or "location", warning.raw_value)
            )
            warnings.append(
                FindingNormalizationWarning(
                    source=source,
                    source_field=source_field,
                    raw_value=raw_value,
                    code=warning.code,
                    message=warning.message,
                )
            )
        for warning in normalized.warnings:
            issues.append(
                issue(registered(warning.code), warning.message, source=source, context={"identity": key})
            )
    distance: Optional[float] = None
    if distance_raw is not None:
        try:
            distance = float(distance_raw)
            if not isfinite(distance):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            issues.append(
                issue("invalid_finding_distance", "finding distance could not be parsed as a finite number", source=source, subject=("finding", key), context={"identity": key, "value": distance_raw})
            )
        if distance is not None and distance < 0:
            # EMBED uses negative values such as -2 and -99 as undocumented
            # exceptional representations, never as physical measurements.
            # The raw code stays in source_distance_codes.
            distance = None
            issues.append(
                issue("exceptional_finding_distance", "negative finding distance is an exceptional source code, not a measurement", source=source, subject=("finding", key), context={"identity": key, "value": distance_raw})
            )
        if distance is not None and position is None and laterality is not Laterality.UNKNOWN:
            position = AnatomicalPosition(
                laterality=laterality,
                quadrant=Quadrant(laterality=laterality),
            )
        if distance is not None and position is not None:
            position = AnatomicalPosition(
                laterality=position.laterality,
                quadrant=position.quadrant,
                clock_position=position.clock_position,
                location_category=position.location_category,
                distance_from_nipple_cm=distance,
            )
    return {
        "position": position,
        "location_codes": location_codes,
        "depth_codes": depth_codes,
        "distance_codes": distance_codes,
        "evidence": tuple(evidence),
        "warnings": tuple(warnings),
    }


def _interpretation(
    assessment: Any,
    recommendation: Any,
    source: Optional[SourceRef],
) -> Optional[ImagingInterpretation]:
    if assessment is None and recommendation is None:
        return None
    return ImagingInterpretation(
        assessment=assessment,
        recommendation=recommendation,
        sources=(source,) if source is not None else (),
    )


FINDING_DESCRIPTORS: Mapping[str, Vocabulary] = {
    "mass": vocabulary.PRESENCE,
    "asymmetry": vocabulary.PRESENCE,
    "architectural_distortion": vocabulary.PRESENCE,
    "calcification": vocabulary.PRESENCE,
    "mass_shape": vocabulary.MASS_SHAPE,
    "mass_margin": vocabulary.MASS_MARGIN,
    "mass_density": vocabulary.MASS_DENSITY,
    "calcification_morphology": vocabulary.CALCIFICATION_MORPHOLOGY,
    "calcification_distribution": vocabulary.CALCIFICATION_DISTRIBUTION,
    "calcification_number": vocabulary.CALCIFICATION_NUMBER,
    "other_finding": vocabulary.OTHER_FINDING,
    "implant_finding": vocabulary.IMPLANT_FINDING,
}
"""Finding descriptors loaded into ``Finding.descriptors``, with the vocabulary decoding each."""


def _source_code(value: Any) -> Optional[str]:
    """Return a source code as text: whole numbers as ``"2"``, other text trimmed and uppercased."""

    number = scalar(value)
    if isinstance(number, Real) and not isinstance(number, bool) and float(number).is_integer():
        return str(int(float(number)))
    return code(number)


def _decoder(table: Vocabulary, *, uppercase: bool = True) -> Callable[[Any], Optional[Code]]:
    """Return a converter that decodes a source value with ``table``.

    ``uppercase=False`` keeps the source case, for label-like codes such as the
    exam type ``"screening and diagnostic"``; the lookup ignores case either way.
    """

    return lambda value: table.decode(_source_code(value) if uppercase else text(value))


def _finding_descriptors(
    existing: Any,
    fields: Mapping[str, Any],
    conflicts: Mapping[str, bool],
    mode: str,
    key: Any,
    issues: list[Issue],
) -> Optional[dict[str, Any]]:
    """Return the finding's descriptor dict after applying supplied descriptor columns.

    Each supplied descriptor follows the refresh and merge rules separately;
    descriptors whose columns are absent stay as they are. Returns None when
    no descriptor column was supplied.
    """

    supplied = [name for name in FINDING_DESCRIPTORS if name in fields]
    if not supplied:
        return None
    current = dict(existing.descriptors) if existing is not None else {}
    incoming = _updates_for_mode({name: fields[name] for name in supplied}, conflicts, mode)
    if mode == "merge":
        reconcile_merge({name: current.get(name) for name in incoming}, incoming, grain="finding", key=key, issues=issues)
    for name, value in incoming.items():
        if value is None:
            current.pop(name, None)
        else:
            current[name] = value
    return current


def _finding_laterality(
    fields: Mapping[str, Any],
    conflicts: Mapping[str, bool],
    rows: Sequence[_InputRow],
    columns: Mapping[str, Optional[str]],
) -> Laterality:
    """Return finding side, reading a supplied null side as bilateral.

    In EMBED MagView a null finding side is equivalent to code ``B`` and
    projects to both breast sides. Only a column that is absent from every row,
    or conflicting populated values, leave the side unknown.
    """

    value = fields.get("laterality")
    if value is not None:
        return value
    if conflicts.get("laterality"):
        return Laterality.UNKNOWN
    if _column_supplied(rows, columns.get("laterality")):
        return Laterality.BILATERAL
    return Laterality.UNKNOWN


def _column_supplied(rows: Sequence[_InputRow], column: Optional[str]) -> bool:
    """Return whether any row carries ``column``, including an explicit null."""

    return column is not None and any(column in row.mapping for row in rows)


def _finding_record_type(value: Any, finding_number: str) -> FindingRecordType:
    if value is None and finding_number == "-9":
        return FindingRecordType.SYNTHETIC_CONTRALATERAL_NEGATIVE
    if value is None:
        return FindingRecordType.FINDING
    try:
        return FindingRecordType(value)
    except ValueError:
        return FindingRecordType.FINDING


def _finding_field(name: str) -> str:
    return {
        "laterality": "laterality",
        "finding_type": "finding_type",
        "interpretation": "assessment",
        "anatomical_position": "location",
        "source_location_codes": "location",
        "source_depth_codes": "depth",
        "source_distance_codes": "distance",
        "normalization_evidence": "location",
        "normalization_warnings": "location",
        "record_type": "record_type",
    }.get(name, name)


def _semantic_source(rows: Sequence[_InputRow]) -> Optional[SourceRef]:
    """Return the first physical source reference among a grain's rows."""

    for row in rows:
        if row.source is not None:
            return row.source
    return None


def _id_at(row: Mapping[str, Any], column: Optional[str]) -> Optional[str]:
    """Return the normalized identifier in a bound column of a row, or None."""

    return identifier(cell(row, column))


def _raw_value(value: Any) -> Any:
    return None if is_missing(value) else scalar(value)


def _birth_year_value(value: Any) -> Optional[int]:
    value = scalar(value)
    if isinstance(value, bool):
        return None
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real):
        numeric = float(value)
        return int(numeric) if isfinite(numeric) and numeric.is_integer() else None
    if isinstance(value, str):
        try:
            decimal_numeric = Decimal(value.strip())
        except InvalidOperation:
            return None
        return int(decimal_numeric) if decimal_numeric.is_finite() and decimal_numeric == decimal_numeric.to_integral() else None
    return None


def _date_value(value: Any) -> Optional[date]:
    """Return the reported calendar day of a source date value, else None (D2 grammar)."""

    return parse_clinical_day(scalar(value))


__all__ = ["LoadReport", "load_embed"]
