# Library review: synthesis and decision log

> **The implementation plan is [ROADMAP.md](ROADMAP.md).** It supersedes the
> phases in §5 and §5b below, and the phase placements in the design
> documents. This file is kept as the decision log and history of the
> review.

This reviews `main` at `0b2a84f` (v0.3.1 plus unreleased changes) as of
2026-11-23. Six parallel read-only reviews fed it:

| Report | Scope | Findings | Feedback on revision 1 |
|---|---|---|---|
| [loading.md](loading.md) | `sources/embed/` loading pipeline | LOAD-1–14 | [feedback/loading.md](feedback/loading.md) |
| [graph-core.md](graph-core.md) | `DatasetGraph`, entity protocol, source, validation, selection | CORE-1–13 | [feedback/graph-core.md](feedback/graph-core.md) |
| [domain-model.md](domain-model.md) | `clinical/`, `imaging/`, primitives, anatomy, codes | MODEL-1–16 | [feedback/domain-model.md](feedback/domain-model.md) |
| [tabular.md](tabular.md) | Projection: `records`/`table`/`tables`/`select` | TAB-1–11 | [feedback/tabular.md](feedback/tabular.md) |
| [periphery.md](periphery.md) | Tests, benchmarks, tools, docs inventory, packaging | REPO-1–13 | [feedback/periphery.md](feedback/periphery.md) |
| [user-journeys.md](user-journeys.md) | 19 researcher journeys run on synthetic rows | UX-1–15 | [feedback/user-journeys.md](feedback/user-journeys.md) |

Revision 2 incorporates all six feedback files. Every reviewer returned
"agree with corrections"; none returned "disagree". §7 records how each
correction and conflict was resolved.

The review lead re-ran the headline claims and they reproduce:

- LOAD-1: mixed date types produce duplicate procedures.
- CORE-3: `attach` and `add_exam` set ownership differently.
- UX-2: `validate(graph)` passes silently.
- UX-8: `to_dict` output is not JSON-safe.
- MODEL-1: `BreastGeometry` has no callers.
- TAB-2: the DataFrame-index parameters are dead.

The reviewers then found the following additional bugs, each confirmed by a
probe:

- Pickling fails on any graph that has a load issue, and an unpickled graph has
  stale indexes. This was graph-core feedback point 1 and domain-model feedback
  point 11.
- `tabular._date` parses differently on Python 3.9 than on 3.12 (tabular
  feedback point 2).
- `add_exam` on a contested exam sets an owner that the next reconcile undoes
  (graph-core feedback point 3).

## 0. Goals and the governing principle (added after maintainer correction)

**What the library is for.** It builds a graph of the clinical and mammography
objects that EMBED tables describe. Downstream projects should get everything
EMBED says about a patient, exam, finding, procedure, image or ROI from the
graph, as typed objects and tables, without reloading the source tables or
opening DICOM files.

**Scope (maintainer definition).**

- **In scope: presenting what EMBED contains.**
  - Loading everything in EMBED.
  - Parsing values into cleaner types where that aids comprehension, such as
    codes, dates, enums, anatomy and ROI boxes.
  - Linking everything in the graph.
- **Out of scope: processing that derives new features *from* EMBED content.**
  This covers data processing and feature extraction, for example breast
  landmark identification, finding localization, image alignment and
  transforms. Those belong to downstream projects such as
  `mammo-landmark-pipeline` and `mammo-aligner`.

**Principle.** The library never removes the representation of information
EMBED provides. Each kind of unwired code is handled differently:

- **A field, type or column that EMBED supplies but the library does not bind
  is a gap.** Bind it; never delete it.
- **Code may be removed or moved only in two cases:**
  - it performs downstream processing or feature extraction from EMBED
    content (D3: landmark identification and localization);
  - it serves an input that no EMBED table has, and removing it loses no EMBED
    data.

**Items to classify under this definition** (lead flags these; maintainer
call, Q5):

- `RegionOfInterest` matching geometry: `iou`, `intersection_area`,
  `containment_ratio` and `center_distance`. These compute relations between
  ROIs rather than present them, which reads as downstream processing.
  MODEL-11 currently proposes moving them onto `Box`.
- `RegionOfInterest.realign` and `resize`. They transform coordinates into
  another frame. That likely belongs in `mammo-aligner` (see its interop
  report).
- Derived image and exam interpretations: `dbt_form`, `view_modification`,
  `recovered_laterality`, `recovered_view_position`, `imaged_laterality` and
  `breast_sides`. These look like parsing EMBED codes into cleaner types and
  grouping linked objects, which is in scope. Confirm.

**What the first pass missed.** All six reviews, and revision 2.2 of this
synthesis, judged unused code by whether anything populated it, not by
whether EMBED provides the data. Two recommendations were therefore wrong:

- MODEL-2 proposed deleting `FovRotation` and `FovHorizontalFlip`.
- Q2/D9 recommended dropping `PatientOrientation`.

EMBED's V1c image metadata has `PatientOrientation`,
`FieldOfViewRotation`, `FieldOfViewHorizontalFlip` and `FieldOfViewOrigin`
columns. These types were written for those columns and never bound. Both
recommendations are reversed below.

**A larger gap that no review found (lead probe).** The image adapter silently
discards every column it does not bind. An image row carrying `PixelSpacing`,
`PatientOrientation`, `BreastImplantPresent`, `BodyPartThickness` and the FOV
columns loads with none of them: no attribute, empty `metadata`, and nothing
in the `images` table. The catalog maps many of these as direct features,
including pixel spacing, body-part thickness, compression force, implant
present, detector type, dose, device model and software, photometric
interpretation, bits stored, presentation intent, series and instance number,
and the PNG locator. The catalog's `acquisition_group_id` is excluded: the
maintainer confirmed it is a derived output of an earlier workflow, not EMBED
data. MagView `loc` (biopsy location, a
direct catalog feature) is also unbound. Closing this gap is now workstream
**C** (§5); its scope comes from the coverage audit in Q4.

**Re-audit of every reducing item against the principle:**

| Item | Removes EMBED data? | Verdict |
|---|---|---|
| D3 landmarks and `BreastGeometry` | No. EMBED has no landmark columns. Landmark identification and finding localization are feature extraction from EMBED content. | Stands (maintainer decision; out of scope by definition). |
| MODEL-2 delete FOV enums | **Yes** | **Reversed:** bind the FOV columns. |
| D9 drop `PatientOrientation` | **Yes** | **Reversed:** bind it. |
| Q3 MagView `clock_code=` parameter | No. Clock data comes from `location` and is kept (`clock_hour` is projected; probe-verified). No EMBED table has a separate clock column. | Removal is safe; awaiting the maintainer (Q3). |
| LOAD-10 dead normalizer parameters, `TableRecord` helpers, TAB-2 index parameters | No | Stands. |
| MODEL-10 evidence and warnings consolidated into `Issue` | Only if the raw codes are lost | Stands **on condition** that the raw source codes stay on the finding (`source_location_codes` and related). |
| TAB-10/D4 `record_key` digest | No. The readable locator stays in `address`. | Stands. |
| LOAD-10 registry pathology-shaped slots renamed | No. They stay bindable. | Stands. |
| MODEL-16 custom-binding-only pathology fields | No. They are kept and documented. | Stands; also queued for the coverage audit. |
| D5 sentinel rows | Increases what is loaded | Stands. |

All other items are structural, or add data or feedback.

## 1. Overall verdict

The architecture is sound and worth keeping. Its main strengths:

- a key-based graph with a generic `Reference` index;
- an atomic rekey cascade;
- explicit unresolved records;
- careful domain modeling with distinct, contract-backed types;
- a public surface of the right size: `load_embed`, the projection methods and
  `partition`.

The problems come from accretion, not design:

1. **Rules are duplicated in parallel engines that have drifted apart.** There
   are three reconciliation engines, four date parsers, two subgraph builders
   and two patient-scope indexes. Several of the drifts are now correctness
   bugs.
2. **Modules reach into each other's private state.** The loader writes entity
   privates. `Patient`, `Selection` and `tabular` read graph privates. The
   graph imports tabular privates.
3. **Some code is unwired or speculative.** This includes the localization
   geometry, unused DICOM enums, dead parameters, applied patches and a vendored
   visualization kit.
4. **Researchers get little feedback.** Objects have no reprs. Some mistakes
   succeed silently. There are four issue channels with no map. The object view
   and the table view disagree.

Every item below preserves current capabilities. All behavior changes ship
together in 0.4.0 under the migration policy in §4.

## 2. Cross-cutting themes (each fixed once)

| Theme | Findings | One fix |
|---|---|---|
| **Dates** | LOAD-1, MODEL-6, TAB-7, UX-13 | One parser, `core/dates.py` `parse_clinical_date`, rewired into all four call sites in Phase 0 (D2). **Only identity components are canonicalized to ISO:** `ProcedureIdentity.performed_date`, and through it the pathology `("procedure", …)` keys and procedure references. Non-identity date fields (`exam_date`, `report_documented_date`, registry `diagnosis_date`) keep the reported text, and typed `*_day` properties are derived from them. This supersedes MODEL-6's "identity unchanged" wording. |
| **Diagnostics (issues)** | LOAD-3, LOAD-5, LOAD-6, TAB-3, CORE-8, CORE-11, UX-3 | Move `Issue`, `IssueSeverity` and `UnresolvedReference` to `core/diagnostics.py`. Add an explicit `Issue.subject` that the loader stamps. Add a private `_Diagnostics` component for **issues only**, indexed by subject, with `subset()`. Then, in Phase 3, one issue-code registry with fixed codes, intended severities and a generated old→new table. Add a docs map of the four issue channels. |
| **Unresolved and incomplete records** | LOAD-8, MODEL-3, CORE-8, TAB-10 | The four record types gather in the existing `clinical/incomplete.py`. A graph-owned unresolved store owns `unresolved_records`, its entry shape, the address→entity index (today's `_record_index`) and `subset()`. **LOAD-8 supersedes MODEL-3's entity setters.** `Patient` and `Exam` record collections become read-only views. |
| **Graph internals** | CORE-1, CORE-2, CORE-7, CORE-9, CORE-13, TAB-4 | A private `_GraphIndex` with declared hooks (group key, patient claims, source aliases). `Patient` uses a declared **private** index API, `patient_members(pid, kind)`, with no new public graph methods. Partition and `Selection` share one subgraph builder (§2 reconciled approaches). |
| **Declared once** | MODEL-5, TAB-5, LOAD-9 | Entity `Field` specs own coercion and export. Table `Column` specs own projection, and the column docs are generated from them. The loader's `FINDING_FIELDS` owns source semantics, combine rules and derivation, and may call `Field.coerce` but never re-declares it. Explicit `__init__` signatures stay. |
| **Unwired surface** | MODEL-1, MODEL-2, LOAD-10, TAB-2, UX-15, REPO-1, REPO-2 | Apply the §0 principle. A type or field for data EMBED provides gets **bound** (D9, workstream C). Out-of-scope computation moves out (D3). Tooling moves out (D7). Internals with no EMBED input become private (D8) or are deleted. Each change gets a migration row. |
| **Overlapping verbs** | CORE-3, CORE-4, CORE-5, CORE-6, MODEL-14, UX-11, UX-12 | One path per intent. The Exam-specific verbs move onto `Exam` and **the graph methods are removed**, with a migration row. Add/replace becomes one `merge=` convention. |
| **Docs drift** | REPO-3, REPO-5, TAB-9, UX-7, LOAD-13 | One home per topic. A public-surface parity test. A generated column reference with a parity test. A task index. |

**Reconciled approaches:**

- **TAB-3 + CORE-8 (narrowed).** `Issue.subject` is the address and
  `_Diagnostics` indexes issues by it. The LOAD-8 store owns unresolved
  records. `Issue.subject` is `compare=False` and stays out of `_fingerprint`,
  so `load_issues` dedup counts do not change.
- **CORE-7 + TAB-4 + UX-10.**
  - `copy=True` builds a real graph. It is used by `partition` and
    `Selection.to_graph()`.
  - `copy=False` builds a read-only member index (`_GraphIndex.from_members`)
    that **never assigns `entity._graph`**, runs no `_check_available` and does
    no linked-exam fix-up. It is private to projection.
  - Add a regression test that `entity._graph` and `linked_accessions` are
    unchanged after `sel.tables()`.
- **MODEL-5 vs TAB-5.** These stay separate. The public schema is not coupled to
  entity internals.
- **LOAD-10 (MagView part) + MODEL-10.** These become one item. MagView returns
  `Issue` warnings and a single evidence type. The finding stores the same
  `Issue` objects. The loader emits them once.

## 3. Maintainer decisions

| # | Decision | Implementation constraints from feedback |
|---|---|---|
| D1 | (a) `attach(patient, exam)` is a claim. | `attach` means "add the claim, then reconcile" (`set_patient_claims(claims ∪ {pid})`). `Patient.add_exam` routes through `attach`, like every other `add_*`. `detach(patient, exam)` removes that claim and reconciles. Keep the current `ValueError` whenever the exam's `patient_id` is set to a different patient, whether that ownership is explicit or comes from a claim. Only an unowned exam, including a contested one, accepts the new claim. This is today's behavior, so it needs no extra migration row. Migration rows cover `attach` (no longer explicit), `add_exam` on a contested exam (now left unowned) and `detach`. |
| D2 | (a) One grammar: ISO, `YYYYMMDD` (text **and** integer) and `MM/DD/YYYY`. | Parse those formats explicitly, with no `fromisoformat` fall-through, so results are identical on 3.9–3.13. CHANGELOG: on 3.9 and 3.10, projection newly accepts `YYYYMMDD`. On 3.11 and later, ISO-week and other extended forms stop parsing. `validate` stops emitting `date_format` for US dates. `history_known_on` and `history_as_of` resolve US-dated exams. Update the "without an ISO date" wording in the contract and api docs. `parse_clinical_date` returns a naive-UTC `datetime` and keeps ISO time and offset, as projection does today. The 1678–2262 range check stays in projection. `core/dates.py` also exposes `parse_clinical_day(value) -> Optional[date]`, which uses the same grammar and returns the calendar day as reported, without UTC conversion. Only projection calls `parse_clinical_date`. Every day-level consumer calls `parse_clinical_day`: validation, `history_known_on` and `history_as_of`, the loader's `_date_value` sites (patient attribute `context_date` and body-measurement dates), LOAD-1 identity text (`parse_clinical_day(v).isoformat()`) and the `*_day` properties. A parser test pins both readings: for `2020-01-02T23:30:00-05:00`, projection gives `2020-01-03 04:30` and the day is `2020-01-02`. |
| D3 | Remove the landmark and localization geometry and move it to `/Users/beatrice/data/projects/embed/mammo-landmark-pipeline` as reference snippets, with a provenance note. | **Move:** `imaging/landmarks.py` in full (`ImageLandmark`, `LandmarkType`, `BreastGeometry`, `_distance`). `core/anatomy.py` `ContinuousAnatomicalPosition` and `_quantize_*`. The `MammogramImage` `landmarks` field, constructor parameter, `to_dict` key, `add_landmark` and `breast_geometry`. `"landmarks"` in the validation traversal. The `ContinuousAnatomicalPosition` tests. `docs/mammography-breast-coordinate-system.md`, leaving a one-line pointer in `docs/README.md`. **Stays:** discrete anatomy (`Quadrant`, `AnatomicalPosition`, `ClockFacePosition`, the axis enums, `DepthThird`), `coordinate_frame_id` and the ROI pixel geometry. Consumers can keep landmarks in `image.metadata`. |
| D4 | (a) `record_key` becomes a fixed-length digest. | Compute the digest once per record and use it for `unresolved.record_key`, `unresolved_values.record_key` and `issues.entity_key`. The CHANGELOG lists the affected `issue_key` values as changed, and warns that cached keys are invalid. |
| D5 | (a) Divert sentinel rows only from identity tables. | **Identity tables** (exams, findings, procedures, pathology, magview) keep the current diversion. **Context tables** (patients, images, histories) load the row with the sentinel accession treated as missing, so no `Exam("999")` and no claim is created. They emit one INFO `invalid_accession_context` issue per table with a row count. |
| D6 | (a) `update()` with an unknown field name warns in 0.4, then raises unless `allow_new=True`. | The check runs once, on the names the caller passed, in a base-class step that subclasses do not override, such as `MutableEntity._check_update_names(values, allow_new)`. Two paths call it: `graph.update`, before `_prepare_update` (`core/graph.py:778`), and the unregistered branch of `entity.update` (`core/entity.py:161-166`). `Exam._prepare_update` does not call `super()`, so a check placed there would skip exams. Tests cover `Exam.update(typo=…)` and `Patient.update(typo=…)`, both registered and unregistered. "Known" means declared fields, attributes already in `__dict__`, and the graph's private names such as `_owner_explicit`. Internal calls never warn. `allow_new` is keyword-only on `graph.update` and `entity.update`. |
| D7 | Move the contents of `tools/visualization` to `/Users/beatrice/data/projects/embed/embed-graph-vis`. Delete the ELP profiling. | D7 is split so the first step does not depend on Q1. **D7a, Phase 0 step 1 (visualization):** move `graph_assembly.py` and `.html`, `README.md`, `bea/` and `tests/tools/test_graph_assembly.py`. The target folder is not a git repo, so initialize it. Fix `REPO = HERE.parents[1]`, stamp the page with the library version instead of the vis repo's commit, pin the library to `0b2a84f`, and fix the test import. Delete `tools/visualization/`, `tests/tools/` and `tools/__init__.py` here. Update `CONTRIBUTING.md:71-72` (the `tests/tools/` bullet) and `:79-81` (the figures paragraph). D7a runs first because the vis test pins loader output that Phase 0 changes. **D7b, after Q1 is answered and before Phase S (benchmarks):** delete `benchmarks/profile_elp_inputs.py` and `benchmarks/experiments/`, cut the ELP sections of `label-pipeline-loading.md`, and update `benchmarks/README.md:3-6` and the `CHANGELOG.md` link. ⚠ **Q1 is pending:** `label_pipeline_loading.py` is a library benchmark, not ELP profiling. If Q1 is kept, rename the script and the document as Q1 states. If Q1 is declined, first port `--wide` and `--visits` into `graph_loading.py` and `--compare-views` into `tabular_projection.py`, then delete the script. |
| D8 | `Selection` becomes a root export. The `magview`, `histories` and `procedures_pathology` modules become private. | The private list extends to the other public-looking adapter internals: `core.graph.ensure_graph`, `sources.embed.load_clinical` and `load_imaging` (UX-15). `IssueSeverity` also becomes a root export, because it has no supported home today and CORE-11 moves it. Rewrite `test_magview_location.py` through `load_embed`. The MagView clock-code path is never called by the loader, so either delete it or bind a clock column and test that through `load_embed` (§6, Q3). |
| D9 | **Bind, not drop** (lead correction, §0): `PatientOrientation`, `FieldOfViewRotation`, `FieldOfViewHorizontalFlip` and `FieldOfViewOrigin`. | Specified by ALIGN-1 to ALIGN-3 ([mammo-aligner-interop.md](mammo-aligner-interop.md) §5.3). Every typed field keeps a **lossless raw sibling**. Coercing with today's types as they stand would lose data: `PatientOrientation.coerce` raises on DICOM `A\R` and on NaN, `OrientationDirection` is a closed set of codes, and `FovRotation` turns 90° and 270° into UNKNOWN (lead-verified). So ALIGN-1 makes orientation parsing total and DICOM-aware first. These are additive ◆ schema changes, part of workstream C. |

## 4. Migration policy and CHANGELOG requirements

**Policy (maintainer).** There are no deprecation stubs, re-exports or aliases.
Every move, rename and removal ships directly in 0.4.0, and each one gets a
migration row. The one staged change is D6, which is runtime behavior rather
than an import. Permanent input synonyms such as a `hormone` history kind are
not added. The error message names the mapping instead.

**Pickles.** Graphs pickled by 0.3.x cannot be loaded by 0.4.0. Shims would not
help, because Phase 2 changes the private layout. Before this change, 0.3.x
pickles of real loads already failed or were corrupt. From 0.4.0, a pickle is
valid only for the library version that wrote it. The UX-8 documentation says
so, and round-trip tests cover the same version only.

**CHANGELOG.** The skeleton is created before the first ◆ commit (REPO-7a,
Phase 0 step 2). Each
surface-changing commit adds its own row in that same commit. The CHANGELOG
must contain:

1. **Migration table** with the columns *kind* (import / rename / behavior /
   identity / key / schema / removed), *old*, *new*, *action* and *item id*. It
   includes old→new import paths for every documented specialist path. It also
   covers private names known to be used downstream, such as
   `core.tabular.project`, `dataframe` and `table_schema`.
2. **Per-table schema diff and per-entity `to_dict` diff:**
   - for tables: columns added, removed or renamed, dtype changes, and
     **column order**;
   - for `to_dict` output: keys and value types.

   Generate both from the Phase S golden tests at release.
3. **Key encodings:** `record_key` (D4), and the procedure and pathology
   `entity_key` values affected by LOAD-1, each with a before/after example.
4. **Issue codes:** the complete old→new code and severity table, generated from
   the LOAD-6 registry and tested to cover every emitted code.
5. **Silent changes**, meaning changes that produce no error for an unmodified
   consumer. Each one gives the symptom, the affected tables and how to restore
   the old behavior. They are:
   - LOAD-6 issue codes;
   - D1, D2, D4 and D5;
   - LOAD-1 and LOAD-2;
   - the projection `missing_date` severity;
   - UX-2;
   - `to_dict` key renames and removals: MODEL-11 `frame_indices`, D3
     `landmarks`, and MODEL-13 `source` → `sources`;
   - UX-8a dates becoming ISO text.
6. **Rebuild instruction:** "Rebuild graphs from source after upgrading. Do not
   refresh or merge into graphs built by ≤0.3.1, and do not load 0.3.x pickles."
   A LOAD-1 refresh into an old graph would silently duplicate procedures.
7. **Verification recipe:** load one snapshot under 0.3.1 and under 0.4.0, then
   compare per-table row counts and natural-key sets against the expected shifts
   in item 5.
8. **Backfill** of breaking changes that are already unreleased (#20–#38,
   including the finding-number split and the registry tumor split).

## 5. Roadmap

Each bullet is one commit (AGENTS.md). **◆** marks an observable change: it
gets a migration row, and a golden-test diff is expected.

### Phase 0: extractions, dates and correctness fixes

1. **D7a:** move the visualization out (see §3). This runs first because it
   removes the test that pins loader output.
2. **REPO-7a:** normalize `Unreleased`, add the migration table, backfill
   #20–#38, and set the version to `0.4.0.dev0` (REPO-13). This has to land
   before the first ◆ commit.
3. **D3** extraction (see §3) ◆. It removes code before Phase 2 would refactor
   it.
4. **`core/dates.py`:** `parse_clinical_date` and `parse_clinical_day`, with the
   D2 grammar and return contracts. Pure functions plus tests.
5. Rewire the loader's `_date_value`, `patients._iso_day`, validation and
   `tabular._date` to the shared parser ◆ (D2 behavior).
6. **LOAD-3:** emit a `value_parse` WARNING with
   `context={"grain", "identity", "field", "value"}`, so today's issue
   attribution still places it.
7. **LOAD-1** ◆ silent: canonicalize identity dates with the shared parser. An
   unparseable date keeps its stripped text as the identity component and emits
   the LOAD-3 `value_parse` WARNING (`grain="procedure"`,
   `field="performed_date"`).
8. **LOAD-2** ◆ silent: compare values after conversion. Payload fields that
   have no converter are compared as `identifier()`-normalized text, and the
   first supplied value is stored.
9. **LOAD-6 (part)** ◆: sentinel-accession `rows_outside_graph` is emitted once
   per table at INFO.
10. **UX-2** ◆: `validate(graph)` visits every registered entity of every kind,
    with de-duplication, and never reports "valid" for an uninspected graph.
11. **UX-8a:** make `to_dict` JSON-safe in `plain_value` (`date`/`datetime` →
    ISO, plus pandas `Timestamp`/`NaT` and NaN). Test `json.dumps` across every
    entity and record type built from typed inputs.
12. **UX-8b pickle:** `Issue` becomes picklable (plain dict behind a read-only
    `context`). `DatasetGraph.__getstate__`/`__setstate__` rebuild the indexes
    from entities, with context stored as `(kind, key)`. `deepcopy` gets the
    same treatment. Tests cover load issues, a partition with context, and a
    mutation after unpickling.
13. **CORE-12:** `partition_by_validation` keeps `source_scope`.
14. **UX-4a/b** ◆: a `str`, `Path` or single-`Mapping` table input raises
    `TypeError`. `graph.procedure(<tuple>)` coerces the tuple or raises.
15. **I-7 (bug)** ◆: ROIs projected from image rows must take `source_path`
    from the image binding. Today `metadata_roi_columns` reaches
    `_roi_image` but not `_collection` (`sources/embed/imaging.py`).
    - Lead repro: with `columns={"images": {"source_path": "orig_dicom_path"}}`,
      the image gets `/orig/…` but its ROI gets `/anon/…`.
    - The fix lets embed-roi-curation drop its frozen `rois.source_path`
      override.

### Phase 1: additive UX (◆ marks exceptions)

- **UX-1:** reprs for entities, `DatasetGraph`, `Selection` and `LoadReport`.
  `graph.summary()`, `report.issue_counts()` and `LoadReport.counts` (from
  LOAD-13).
- **UX-5 + TAB-8:** errors list the valid choices and detect a reversed `columns`
  mapping. Add the `TableName` Literal and `TABLE_NAMES`. A `hormone` history
  kind gets an error naming the mapping, not an alias.
- **CORE-6:** `Level`-typed `get`, `children` and `parents`. `get` raises
  `ValueError` with the valid choices ◆.
- **TAB-1:** `tables(names=None)` on the graph and on `Selection`. First extend
  `benchmarks/tabular_projection.py` with per-table and batched cases. On
  current `main` the gain is about 16–19% in warm runs. The 55% figure
  predates the requested-views change. The benchmark reports warm medians.
  TAB-1 is justified mainly by UX.
- **TAB-11:** a `[pandas]` extra (`pandas>=2.0`) and an `ImportError` that
  explains it.
- **UX-9:** add `RegionOfInterest.y_stop`/`x_stop`. Removing `y_max`/`x_max` is
  in Phase 3.
- **MODEL-8 + MODEL-9 + UX-11:** upward navigation on `Pathology` and
  `Procedure`. `Pathology.patient_id`, `procedure_identity` and `record_id`.
  Typed `exam` and `image`. `graph.require(kind, key)` raises `KeyError` with
  near matches.
- **UX-14:** widen the `ProcedureIdentity.procedure_type` annotation to
  `Union[Code, str]`.
- **UX-4c:** add `Code.matches("S")`. No `__eq__` warning is planned.
- **UX-3 additive parts:**
  - one INFO `unused_columns` issue per table, with a capped list and a count;
  - missing-identity issues name the expected physical column.
- **D8 + REPO-3:** root exports for `Selection` and `IssueSeverity`. One
  public-surface table in `docs/api.md` and a parity test against `__all__`.
- **LOAD-11:** document that MagView inherits the grain column maps, and add a
  test that pins it.
- **UX-7:** a task index; a "Diagnostics" map of the four channels; a label
  recipe in both the object and the table view; fixed stale lists.
- **UX-8 docs:** pickle is the way to reuse a graph, and a pickle is bound to
  the library version that wrote it.

### Phase S: test scaffolding and golden tests (before Phase 2)

- **D7b** benchmark cleanup (see §3), once Q1 is answered.

- **REPO-4 + REPO-8:** `tests/support/` holding the row builders and the scale
  fixture. `benchmarks/graph_loading.py` imports it.
- **REPO-6:** one docs test per code block, and every `examples/*.py` executed.
- **REPO-9:** test-file merges, and `tests/tabular/`.
- **Golden tests:**
  - all 20 schemas;
  - the `records()` output of every table for:
    - (a) a fixture with unkeyed, invalid-accession, ambiguous and
      unresolved-pathology rows;
    - (b) its patient partition;
    - (c) the equivalent `Selection`;
  - `to_dict` of the fixture, and of the graphs that `pop(patient)` and
    `partition(level="patient")` produce, which pins the CORE-2 order;
  - `validate` codes for each fixture;
  - loader issue codes, severities and unresolved addresses.
- **A wide-MagView loading benchmark** (`--wide`), either in
  `projection_workload.py` (Q1) or ported into `graph_loading.py`.

### Phase 2: internal consolidation (outputs unchanged except ◆)

1. **Graph index:** CORE-9 → CORE-2 (order preserved; golden) → CORE-1 →
   CORE-13 `_GraphIndex` → CORE-5. Benchmark afterwards.
2. **Diagnostics:** CORE-11 ◆ (`core/diagnostics.py`) → TAB-3 `Issue.subject`,
   which the loader stamps → CORE-8 `_Diagnostics` (issues only).
3. **Records:** MODEL-3 ◆ (consolidate into `clinical/incomplete.py`, and
   widen its docstring to cover keyless registry rows) → MODEL-4
   ◆ (`clinical/registry.py`) → LOAD-8 store. `set_unkeyed_registry_entries` is
   removed ◆. Addresses stay unchanged.
4. **Subgraph:** CORE-7/TAB-4 (see §2).
4a. **Entity specs:** MODEL-7 helpers (no key stripping) → MODEL-5 field specs
   (no source tightening). These depend only on `core/entity.py`, and LOAD-9
   needs them.
5. **Loader:**
   1. Wide benchmark baseline.
   2. LOAD-4 `_reconcile.py`. Codes stay byte-identical.
   3. MODEL-13 ◆ additive: a `sources` tuple everywhere, with `source` as a
      property, and `MammogramImage.sources`.
   4. LOAD-5 ◆ additive: `source` is threaded through clinical and imaging.
   5. D8 privatization ◆.
   6. LOAD-10 (MagView part) + MODEL-10 ◆.
   7. LOAD-7 adapter split.
   8. LOAD-9 `FINDING_FIELDS`, following the boundary rule. The MODEL-5 field
      specs are already in place from step 4a.
   9. LOAD-10 remainder. Renaming the registry slots is ◆.
   10. Benchmark.
6. **Tabular:** TAB-2 ◆ (`core/tables.py` → `sources/embed/_rows.py`; drop the
   dead parameters; add a public `TableInput` at its final home) → TAB-5
   declarative spec, generated docs and a parity test → TAB-6, after steps 2 and
   3 → UX-6 ◆ additive. UX-6 covers:
   - **named** resolved link tables that mirror the object accessors, for
     example `exam_pathology`;
   - **structural** parent columns only, for example `findings.exam_date`. There
     is no exam time on pathology rows (co-location guardrail);
   - derived image columns: `dbt_form`, `view_modification` and `recovered_*`;
   - history tables.
7. **Model:** MODEL-12 ◆ module moves → MODEL-16 → MODEL-11 internal (store a
   `Box`, geometry on `Box`) → CORE-10 validation rules beside their types →
   UX-13 `exam_day`/`performed_day`, with `as_of` accepting ISO text → a
   long-history observation index (benchmark with `--visits 300` in whichever
   module holds that flag after D7b).

### Phase 3: breaking and behavior changes (each ◆)

- **D1/CORE-3** as specified in §3. Under UX-12, cascaded-collision errors name
  the entity the user changed.
- **CORE-4:**
  - Exam verbs live on `Exam`, and the five graph methods are removed.
  - `claim_patient` is replaced by `exam.set_patient_claims(…, merge=True)`.
  - Assigning an exam that belongs to another graph changes contract.
  - Update the loader callers, `docs/contract.md:42`, `docs/api.md:55`,
    `docs/downstream-integration.md:121` and four test files.
- **MODEL-14:** consistent verbs for history and attribute updates.
- **LOAD-6 issue vocabulary:**
  - a registry of fixed codes with intended severities;
  - an old→new table generated from it;
  - `Issue.severity` becomes required;
  - UX-3c: projection `missing_date` becomes INFO and `invalid_date` becomes
    WARNING, because projection cannot tell an unsupplied column from a null.
- **D4**, **D5**, **D6**, and **D9** once decided.
- **MODEL-2:** ~~delete `FovRotation` and `FovHorizontalFlip`~~ **reversed**
  (§0). They are bound under D9 and workstream C.
- **MODEL-11 / UX-9 removals:**
  - remove `y_max`/`x_max`; they are never reintroduced with an inclusive
    meaning;
  - ~~fold `resize` into `realign`~~ → **remove `realign`, `resize` and the
    matching metrics** (ALIGN-8, pending Q5). `Box` keeps only single-box
    presentation: coordinates, inclusive and exclusive forms, `height`, `width`
    and `area`;
  - remove the `frame_indices` alias, and rename the `to_dict` key
    `frame_indices` → `source_frame_indices`;
  - rename `**metadata` to `**options`;
  - the table columns `source_y_max`/`source_x_max` **keep their names**: they
    are inclusive source values, so the names are accurate.
- **MODEL-15:** keyword-only constructors after the key.
- **MODEL-5/7 tightenings:**
  - `source` is coerced on `Patient`, `Exam` and `Finding`;
  - `image_id` and `roi_key` are stripped.
- **LOAD-13:** `load_embed(source_scope=)` stays and is documented as a label
  only. No change.
- **UX-10:** composable `Selection`, with `to_graph`, `select` and iteration.

### Phase 4: repo hygiene and release

- **REPO-5 + TAB-9**, after TAB-5:
  - loading rules go in `contract.md`;
  - projection keys, dates, dtypes and diagnostics go in `tabular.md`;
  - the user guide links to both and repeats neither;
  - install and pinning go in `downstream-integration.md`;
  - dev commands go in `CONTRIBUTING.md`.
- **REPO-10 remainder:** explicit dev dependencies (`numpy`,
  `typing-extensions`), urls and classifiers. Drop `pythonpath` once nothing
  imports `benchmarks`.
- **REPO-11:** the generator path and its requirements.
- **REPO-12:** CONTRIBUTING owns the policy, and AGENTS.md is thin.
- **REPO-7b release:**
  - date the entry and tag `v0.4.0`;
  - update the hard-coded version strings in the README, CONTRIBUTING and the
    integration guide, or add a test that checks them against `pyproject.toml`;
  - run the verification recipe in §4.

### Workstream C: EMBED coverage (new; scope set by Q4)

- **C0. Coverage audit.** For every EMBED table the loader accepts, build a
  matrix of physical column → catalog feature → library binding (field, table
  column, or none) → verdict (bound / bind / pass through / out of scope, with
  a reason).
- **C1. Bind D9's orientation and FOV columns,** plus the high-value image
  attributes the audit confirms, such as pixel spacing, body-part thickness,
  compression force, implant present, detector and device, bits stored,
  photometric interpretation, presentation intent, and series and instance
  number. Also bind MagView `loc` (biopsy location) to `Procedure`. Each binding
  adds a field, a column in the projected table, a test through `load_embed`,
  and a migration row ◆ (additive schema).
- **C2. Stop silent loss.** Unbound physical columns must stop disappearing.
  The design is a maintainer choice (Q4). It could be an opt-in passthrough
  into `metadata`, a per-table extras record, or the binding report from UX-3,
  which at least names what was dropped.
- **C-ALIGN. mammo-aligner interop** (full design in
  [mammo-aligner-interop.md](mammo-aligner-interop.md)).
  - **Contract:** plain DICOM-encoded values at the boundary. There are no
    shared types, no dependency in either direction, and no `[aligner]` extra.
    mammo-aligner needs Python ≥3.10 and this library supports 3.9.
  - **ALIGN-1:** make orientation parsing total and DICOM-aware.
  - **ALIGN-2, 2b, 2c and 3:** bind and project orientation, the FOV
    attributes, `PixelSpacing`/`ImagerPixelSpacing`, and the source
    `ImageLaterality`/`Laterality`. Each field is raw plus parsed.
  - **ALIGN-4:** document `source_view_position` and the stored-frame meaning
    of `height`/`width`.
  - **ALIGN-5:** add `IMAGE_DICOM_KEYWORDS` and
    `MammogramImage.dicom_attributes()`, which emit `None` for missing and
    UNKNOWN values. The keyword mapping later moves into the TAB-5 spec.
  - **ALIGN-6:** inclusive-box accessors (`Box.inclusive()` and
    `RegionOfInterest.inclusive_coordinates`), because the aligner and EMBED
    both use inclusive maxima.
  - **ALIGN-9 and ALIGN-10:** a recipe, and an optional interop test guarded by
    `importorskip`.
  - **Lead adjustment for the migration policy.** The report's ALIGN-7 and
    ALIGN-11 stage removals behind `DeprecationWarning`s, and it suggests
    re-exports for MODEL-12. Under the maintainer's no-stub policy:
    - `realign`, `resize` and the four matching metrics are **removed
      directly** in 0.4.0, with migration rows that point to the ALIGN-9
      recipe;
    - MODEL-12 moves modules without re-exports.

    ALIGN-7 and ALIGN-11 therefore merge into ALIGN-8, which lands in Phase 3.
    The orientation and FOV enums move with MODEL-12 before ALIGN-2, or ALIGN
    lands against `core/primitives.py` and MODEL-12 moves them later.
  - **Suggestions for mammo-aligner itself** (report §5.5) are A1 to A5, for
    example unwrapping foreign enums. They are outside this roadmap.
- **C-CURATION. Boundary with embed-roi-curation** (from the session
  rebuilding `embed-roi-curation`; these are its working positions, pending
  its user):
  - **Agreed:**
    - Remove the ROI matching metrics and `realign`/`resize` from this library.
      Curation already owns IoU, containment, centre distance and frame overlap
      on its own canvas boxes, which pass its regression fixture 100/100. It
      does not need our code.
    - Curation is neutral on `centroid`.
    - Every ROI that curation stores on a graph image is in the image's stored
      pixel frame. It prefers an explicit `"dicom-pixel"` frame label (Q-A4)
      because it is easier to assert in tests.
  - **Acquisition grouping (corrected by the maintainer, relayed by the
    curation session):**
    - **`acquisition_group_id` is not EMBED data.** It is a derived column from
      the maintainer's original cross-modality translation workflow, and it
      appears only in the V1c metadata table because V1c includes that
      pipeline's outputs.
      - It is manufacturer-specific and breaks for Siemens.
      - The lead's earlier framing of it as an EMBED column was wrong.
      - **Do not present it as acquisition identity.** If C1 binds it at all,
        label it as derived output of an earlier curation version.
    - Acquisition identity is owned by embed-roi-curation, which needs a
      manufacturer-aware rule. Group validation stays there.
    - **Bind the true EMBED facts in C1:** raw `ProtocolName`, `ContentTime`
      as written, and `Manufacturer` (already bound).
    - **`ContentTime` must be kept losslessly.** The catalog warns that numeric
      parsing discards zero padding and fractional seconds.
  - **C0 must also cover:**
    - curation's PACS metadata artifact;
    - the identity columns curation rebuilds beside the graph today:
      `anon_dicom_path`, `acc_anon`, `empi_anon`, `SeriesInstanceUID_anon`,
      and `orig_dicom_path`/`original_dicom_path`. These tie into Q4.
  - **MR (Q6 decided: in scope, lower priority than mammography).**
    - Maintainer, relayed: "MR table loading will need to be implemented in
      `embed-data-graph` too. These images are part of the unreleased V2 set …
      lower priority under support for mammograms, but these do need to be
      implemented at some point."
    - Curation loads MR slices as `MammogramImage` with modality UNKNOWN and
      `source_modality` "MR", as a workaround.
    - It needs these per-slice values: `ImagePositionPatient`,
      `ImageOrientationPatient`, `PixelSpacing`, `SliceThickness`,
      `FrameOfReferenceUID`, `TemporalPositionIdentifier`, series and instance
      numbers and UIDs, `SOPClassUID`, `ImageType` and `SeriesDescription`.
    - The embed-context catalog does not document the MR tables yet, because
      they are part of the unreleased V2 set. C0 needs their schema from the
      maintainer or from curation's loaders.
    - Slice geometry maths, volume building and series translation stay in
      curation. They are processing.
  - **Ultrasound (new, V2, maintainer relayed).** Mostly single-frame captures,
    plus some cines that need "a principled way to handle them eventually". It
    is lower priority, like MR.
  - **Multi-modality image design (new item, C-MOD).** Before either MR or US
    is implemented, decide how one image model covers all of them. The options
    are to generalize `MammogramImage` into a modality-neutral image, or to add
    sibling types.
    - The design must handle MR slices with geometry, US single frames, US
      cines (multi-frame, with time), and DBT.
    - It must keep mammography first-class and fit the field specs (MODEL-5).
    - This is design work, so it needs its own short review before MR or US
      implementation starts.
  - **Siemens DBT stored one file per frame (new gap, priority set by the
    maintainer).**
    - Today a DBT is one image with `frame_count`, and its
      `source_frame_indices` index that one file.
    - Siemens saves DBT CT-style, with each frame as a separate file. Supporting
      it needs:
      - a stack made of per-frame files;
      - a frame-index ↔ file mapping, by `InstanceNumber` or position along
        the stack;
      - a `frame_count` for the stack;
      - resolving a frame index to its file.
    - Curation's rule that "frame evidence belongs to its source stack"
      depends on the graph identifying that stack.
    - The pipeline is not yet validated for Siemens. This belongs in C-MOD's
      design.
- **C-NOTEBOOK. Upstream-gap drafts from the curation notebook review.**
  - **Source.** The drafts are in
    `/Users/beatrice/data/projects/embed/embed-roi-curation/docs/embed-data-graph-review.md`,
    with reproducers on `0b2a84f`. Nothing is filed on GitHub yet, and filing
    needs maintainer approval.
  - **Already covered by this plan:** orientation, FOV, pixel spacing,
    inclusive accessors, `dbt_form`.
  - **I-3 → C1:** raw `ProtocolName` and `ContentTime` (as text, not coerced).
    `acquisition_group_id` is **not** EMBED identity (see C-CURATION). Bind it
    only with a "derived output of an earlier curation version" label.
  - **I-4 → Q6:** MR representation. It also asks for `frame_count` from
    `NumberOfFrames` on non-DBT images. It wants no Series entity and no
    geometry maths in the graph.
  - **I-6 (P1, design) → Q7:** identity spaces.
    - An image holds only one identity space. Original-space loads therefore
      lose `anon_dicom_path`, `empi_anon` and `acc_anon`, and curation has to
      rebuild identity for every export.
    - Mixing both path spaces in `source_paths` makes `source_path`, the
      lexicographically first one, arbitrary.
    - Proposal: named identity spaces, with a primary space chosen at load
      time and the secondary space opt-in and excluded from serialization by
      default.
  - **I-7 (P2, bug) → Phase 0 step 15** (reproduced).
  - **I-8 (P3):** `load_embed(image_rois=False)`. Today image rows cannot be
    loaded without their ROI collections, because `rois.coordinates` cannot be
    unbound. This is additive, Phase 1.
  - **I-9 (P2) → Q8:** an EMBED image-row writer, the inverse of the ROI load.
    It writes `ROI_coords` inclusive, `ROI_frames` for DBT only, and
    `ROI_depth_derived` from frame provenance, with a round-trip guarantee.
    Fractional boxes get either a documented covering rule or a refusal.
  - **I-10 (P2):** typed ROI lineage, `RegionOfInterest.derived_from=(image_id,
    roi_key)` plus `derivation_method`, for translated and predicted ROIs. It
    is distinct from the ALIGN-8 frame label. It represents provenance, which
    is in scope under §0, and is additive.
  - **I-11 (P3):** a `FrameProvenance` vocabulary. The loader writes exactly
    `source_supplied`/`source_derived`, but the field is documented as free
    text. This parses into a cleaner type, which is in scope. Do it with
    MODEL-16.
  - **Update:** the maintainer approved embed-roi-curation adopting
    mammo-aligner v0.3.0 (relayed by the curation session). The ALIGN-1 and
    MODEL-12 freeze lifts once curation's cutover **merges**, and that session
    will confirm when it does. Until then, ALIGN-1 stays additive-only and
    MODEL-12 waits.
  - **Freeze released by curation's cutover.** Curation will stop importing
    the orientation and FOV primitives and stop relying on `coerce` raising,
    so ALIGN-1 and MODEL-12 are free. It will build `RegionOfInterest` with
    keywords, so MODEL-15 no longer conflicts. It may stop using `partition`.
- **Placement.** C0 runs now, before implementation, so the roadmap is final.
  C1 starts in Phase 1, since bindings are additive, and its later items land
  after the MODEL-5 field specs (Phase 2 step 4a). C2 lands with UX-3.

## 5b. Core loading-model redesign (triggered by Q4, Q7 and Q-A3)

**Maintainer intent (Q4).**

- By default, every column for a level is loaded into the objects at that
  level: all image metadata columns into each image, all finding columns into
  each finding, all exam columns into each exam.
- Attributes are sparse and allow missingness. A finding that needs two tables
  to be fully populated tolerates missing columns when only one is loaded.
- Specific columns are parsed into cleaner representations.
- Rules are not hard-coded column by column. EMBED is a living dataset across
  versions, so the system parses features where relevant and otherwise exposes
  the source data in full.

**Today's design.** The loader binds a fixed `DEFAULT_COLUMNS` map of semantic
fields per table and silently discards every other column (§0). Each new EMBED
column therefore needs code. The redesign has to settle the following.

1. **Source-column store on every entity.**
   - Raw values are keyed by source column, with each value's provenance:
     table, release or version, and identity space.
   - Typed attributes become parsed *views* over that store.
   - Loading a second table fills more of the same store instead of failing.
2. **Assigning columns to levels.**
   - Wide tables such as MagView mix patient, exam, finding, procedure and
     pathology columns. Each column needs a level.
   - Candidate approach: a declarative per-table column→level map for known
     columns, plus a rule for unknown columns. The default could be the
     table's grain level, or a level inferred from constancy within each key,
     using C0 evidence.
   - Conflicts across rows within one object keep today's reconcile semantics,
     extended to unparsed columns.
3. **Parsers as a registry.** Parsers are keyed by column or semantic name and
   attach typed views: dates (D2), codes, orientation and FOV, ROI boxes,
   spacing. A parse failure keeps the raw value and emits a `value_parse`
   issue. This absorbs MODEL-5 field specs, LOAD-9 `FINDING_FIELDS` and much
   of LOAD-4/7.
4. **Projection.** Tables expose parsed columns plus the raw source columns
   (opt-in or default), with schema stability for the parsed part. This
   interacts with TAB-5's declarative spec.
5. **Identity spaces (Q7).** Store the anonymized and original identifiers
   side by side, with the primary space chosen at load. This is designed in
   its own session and must fit this model.
6. **Alignment at load (Q-A3).**
   - The loader calls mammo-aligner's `Alignment.from_metadata` on each
     image's raw columns and stores the parsed alignment.
   - `image.realign_*` and `roi.realign_*` delegate to mammo-aligner, and are
     never applied by default.
   - Consequences:
     - mammo-aligner becomes a runtime dependency. It has no runtime
       dependencies of its own, but it is git-only and needs Python ≥3.10.
     - **Q10:** raise this library's floor from 3.9 to 3.10. Python 3.9
       reached end-of-life in October 2025, but AGENTS.md mandates 3.9, so the
       maintainer must approve.
     - The ROI transforms and coordinate-frame labels (Q-A4) become part of
       this library's surface again, delegated to mammo-aligner rather than
       hand-written. That is distinct from the removed hand-rolled
       `realign`/`resize` (Q5).
7. **Modalities.** The design must leave room for the Q9 sequence: other
   manufacturers' mammograms, including Siemens per-frame DBT stacks, then MR,
   then ultrasound (single-frame and cine). This replaces the separate C-MOD
   design item.

**What this supersedes in the roadmap.**

- **Phase 2 restructuring:** LOAD-4, LOAD-7, LOAD-9, MODEL-5, TAB-5 and TAB-6
  are re-planned against the new model, and should not be implemented as
  written.
- **Workstream C:** C1 changes from "bind each missing column" to "pick which
  columns get parsers". C2 is resolved by design, because nothing is dropped.
- **Unchanged:** Phase 0 correctness fixes, Phase 1 UX additions, and Phase 3
  decisions. They are compatible, but each must be re-checked against the new
  model in P2.

**Process.**

1. A dedicated design session produces `reviews/core-model-redesign.md`.
   **Done.**
   - **Recommendation:** a source-value store on every entity; typed
     attributes as parsed views materialized at load; a declarative,
     release-versioned column→level map with audit evidence for unknown
     columns; a parser registry; raw columns projected opt-in; alignment at
     load through mammo-aligner.
   - **New items:** CORE2-0 to CORE2-14.
   - **Superseded:** LOAD-4, LOAD-9, MODEL-5, TAB-5, C1, C2, C-MOD and
     ALIGN-5.
   - **Unchanged:** Phases 0 and 1.
2. The Q7 identity-spaces session produces `reviews/identity-spaces.md`.
   **Done.**
   - **Recommendation:** named identity spaces (`anon`, `orig`) as a
     provenance dimension of the store, with one primary space per graph
     (default `anon`).
   - Per-space views and lookups.
   - Proportionate safeguards: secondary spaces excluded from outputs unless
     requested; a `contains_phi` flag; `without_space()`, `anonymized()` and
     `require_no_phi()`.
   - It can ship additively under the curation freeze.
   - The two designs fit without conflict.
3. The C0 audit output from the maintainer feeds both. The script is
   `reviews/audit/embed_coverage_audit.py`. It writes aggregate output only,
   and Q-A1 is included in it. For every column it reports:
   - null rate and distinct count;
   - masked value formats, plus value counts for low-cardinality coded
     columns;
   - which object level the column is constant at (patient, exam, series,
     finding or image), which is evidence for §5b item 2;
   - whether the library binds it today.

   For image tables it also reports the orientation and FOV value forms, and
   mammo-aligner's orientation-vs-FOV agreement per manufacturer.
4. P2 re-check by the six reviewers.
5. Implementation.

## 5c. Necessity pass (fresh reviewers, 2026-11-24)

Four fresh reviewers re-checked 183 plan items against the current decisions.
Their reports are in [necessity/](necessity/):
[loading-identity](necessity/loading-identity.md),
[core-tabular-ux](necessity/core-tabular-ux.md),
[model-imaging](necessity/model-imaging.md) and
[process-release](necessity/process-release.md).

| Verdict | Count |
|---|---|
| keep | 31 |
| keep, reduced | 74 |
| drop | 26 |
| superseded | 41 |
| move to another project | 6 |
| needs the maintainer | 5 |

The lead re-verified the key consumer facts. ELP hard-codes
`conflicting_clinical_values`. Both ELP and curation import the private
`resolve_columns`. Curation calls only `load_embed(images=…)`.

**Facts that drive the cuts:**

- **Consumers.** There are two code consumers. embed-roi-curation is pinned to
  a commit SHA, loads images only, and uses `partition`, `source_image`,
  `replace_rois` and `update`. ELP uses `load_embed` plus `graph.table(...)`
  for 17 tables, and reads the `issues` table.
- **The Q4 raw store and Q-A3 alignment make much of the plan unnecessary:**
  - binding work;
  - the library's own orientation and FOV parsing (mammo-aligner's is already
    total);
  - most of workstream C;
  - `dicom_attributes`.
- **Several items serve no current user.** Neither consumer uses the
  graph-internals restructuring, a composable `Selection`, the multi-space
  lookup machinery, or the ownership-editing verbs.

**Biggest proposed cuts:**

1. **Process.**
   - Drop P2, the six-reviewer re-check.
   - Collapse the six phases into four stages: housekeeping and golden
     snapshots, correctness fixes, the CORE2/ID core, and docs plus release.
   - Capture golden snapshots *before* the behavior fixes, so each commit's
     golden diff serves as its migration evidence.
   - Do one docs pass at the end.
   - The migration table is compiled at release and has a "silent" column.
2. **Graph internals.** Only three items remain: CORE-2 (remove the O(graph)
   scan), CORE-7 (Selection stops faking a graph) and TAB-3 (explicit issue
   subject). CORE-1, CORE-5, CORE-9, CORE-11, CORE-13 and UX-10 are dropped.
3. **Identity spaces** shrink from about 12 items to about 4:
   - classify columns by the strip-`_anon` rule, plus exceptions and an
     override map;
   - leave PHI out unless requested;
   - per-entity `ids[space]` views;
   - `primary_space`, `contains_phi` and `without_space`.

   Cross-load space resolution, secondary indexes, redaction and version
   detection are dropped.
4. **Column map.** Use table-grain routing plus a single hand-written MagView
   map, which is Q4's own wording. The generator, the shipped evidence and the
   release-scoped rules are dropped. `release=` is deferred until MR.
5. **Parsers and alignment.**
   - Add parsers only for values that are not directly usable: spacing, codes,
     flags, dates and alignment.
   - ALIGN-1, ALIGN-2, ALIGN-2c and the raw-sibling fields are dropped.
   - CORE2-10 is reduced to `image.alignment`, plus possibly
     `roi.realigned()`.
   - Remove the `"dicom-pixel"` leftovers. Stamping it would make curation
     flag every ROI as a frame mismatch.
6. **Renames.** Drop the module and verb churn in MODEL-4, MODEL-12 and
   MODEL-14. Under the no-stub policy, each is a breaking import change with
   no user-facing gain.
7. **Curation-only conveniences.**
   - I-8 is dropped.
   - I-10 and the I-9 row writer stay in curation.
   - At most the covering function comes here (Q8).
8. **Projection.**
   - Delete the projection-time date diagnostics: dates parse at load now.
     This removes the reason for TAB-6's complexity and for UX-3c.
   - UX-6 shrinks to, at most, one resolved table.
9. **`ImageStack`** stays minimal and deferred until the MR schema and the
   Siemens DBT data exist.

**New risks found:**

- **Three planned issue changes would silently break ELP:**
  - CORE2-5 renames `conflicting_clinical_values`;
  - TAB-3 and LOAD-6 reshape `kind`, `field` and `context`;
  - D4 changes keys.
- **`resolve_columns` is private,** but both consumers use it, and CORE2-3
  replaces it.
- **Curation repeats the CORE-12 pattern** in its own code:
  `partition(...).get(True, DatasetGraph())` loses `source_scope`.

**Moves:**

- **embed-roi-curation:**
  - the I-9 row writer, I-10 lineage and the ID-11 migration;
  - its own `source_scope` fix.
- **mammo-landmark-pipeline:** D3.
- **mammo-aligner:** A4 (public transform), A5 (stable tags), a new A6
  (half-open float boxes), and exporting its type classes.
- **ELP:** update issue-code consumers in lockstep with 0.4.0.

The consolidated questions are NQ-1 to NQ-18 under §6.

## 6. Open questions for the maintainer

### Necessity-pass questions (NQ)

**Status, 2026-11-24: all answered.** The answers are recorded in the
necessity reports and applied in [ROADMAP.md](ROADMAP.md).

- **NQ-1:** cuts accepted.
- **NQ-2:** single 0.4.0, **no** split.
- **NQ-3:** the covering function lives here, and the writer stays in
  curation.
- **NQ-4:** generalized. A `TableSpec` per table plus a `levels=` override;
  MagView is not special.
- **NQ-5:** reduced identity, plus the `phi_anon` bridge workflows. The space
  set is closed.
- **NQ-6:** raw values plus `image.alignment`. The library's orientation and
  FOV types are dropped after curation's cutover.
- **NQ-7:** replaced by the `image.realigned(pixels)` API.
- **NQ-8:** keep `coordinate_frame_id`, and never stamp it.
- **NQ-9:** codes may change; **ELP is updated in lockstep.**
- **NQ-10:** a public resolver.
- **NQ-11:** wide `source_columns=` only.
- **NQ-12:** raise in 0.4.0.
- **NQ-13:** delete them.
- **NQ-14:** add `exam_pathology`.
- **NQ-15:** D1 stands.
- **NQ-16:** nobody else reads the CHANGELOG, so the 0.4.0 entry is the
  migration table.
- **NQ-17:** approved.
- **NQ-18:** CI on 3.12 + 3.13; one server run; the PACS pickle is v1b and
  stays in the audit; the V2 MG and MRI columns come from the audit; curation
  renames `frame_indices` first.

The table below is kept as asked.

| # | Question | Lead's recommendation |
|---|---|---|
| NQ-1 | Accept the necessity-pass cuts above wholesale, with exceptions listed by you? | Yes |
| NQ-2 | Release split: ship 0.4.0 after the correctness stage (#20–#38, Phase 0 fixes, 3.12) and make CORE2/ID 0.5.0? | Yes. It gets fixes to users sooner and keeps the big rewrite separate. |
| NQ-3 | Q8 location of the EMBED covering rule: a pure function here, beside the reader, imported by curation? Or entirely in curation? | Here. One function, tested against the reader for round-trips. Clamping inside the export only counts as format conformance. |
| NQ-4 | Column routing: table grain plus a hand-written MagView map, instead of a generated, evidence-driven map? | Yes |
| NQ-5 | Reduced identity scope enough? Will anyone load one-space clinical tables into a graph keyed in the other space? Is the space set closed at `anon`/`orig`? | Yes; no; closed |
| NQ-6 | Typed orientation/FOV fields: are the raw values plus `image.alignment` enough? May the library drop its duplicate types in favour of mammo-aligner's after curation's cutover (O-5)? | Yes; yes |
| NQ-7 | Re-align API: `image.alignment` (the aligner's own methods) plus a `roi.realigned()` wrapper only? | Yes |
| NQ-8 | `coordinate_frame_id`: keep it, with the contract "`None` = stored pixel frame, and the library never stamps it"? | Yes |
| NQ-9 | ELP compatibility: keep issue codes and `context` shape stable in 0.4.0? Or change them, with ELP updated in lockstep? | Keep stable in 0.4.0 |
| NQ-10 | `resolve_columns`: offer a public resolver from the new column map, or have ELP and curation stop calling it? | Public resolver |
| NQ-11 | Raw projection: wide `source_columns=` on grain tables, the long `source_values` table, or both? | Wide only |
| NQ-12 | D6: may `update(typo=…)` raise directly in 0.4.0, with no warning release? | Yes (no-stub policy) |
| NQ-13 | Delete the projection-time `missing_date`/`invalid_date` issues once dates parse at load? | Yes |
| NQ-14 | UX-6: would ELP use a library `exam_pathology` resolved table instead of its own join? | Your call; otherwise drop it |
| NQ-15 | Does anyone edit exam ownership and claims by hand? If not, D1/CORE-3 become documentation only. | Your call |
| NQ-16 | Who reads the CHANGELOG besides you and curation? If nobody, §4 shrinks to a short list of breaking changes. | Your call |
| NQ-17 | D7a: delete `tools/visualization` here and copy the files to `embed-graph-vis` as they are, with no git init and no port? | Yes |
| NQ-18 | Logistics: CI on 3.12 + 3.13 (add 3.14?). One server session covering the C0 audit, the memory measurement and later the release verification. Is `metadata_all_cohorts_new_ROIs_DBTs_PACS` still an audit input? When will the MR columns and Siemens DBT rows be available? Should curation rename its 9 `frame_indices` uses first? | 3.12 + 3.13; yes; your answers |

### Decision status (2026-11-23)

**Decided:**

| Decision | Outcome |
|---|---|
| D1–D8 | As in §3 |
| Migration policy | No stubs; one migration table |
| Scope (§0) | Load, parse and link EMBED is in scope; downstream processing is out |
| Q1 | Keep `projection_workload.py` |
| Q2/D9 | **Bind** orientation and FOV (corrected after your pushback) |
| Q6 | MR in scope, lower priority (relayed by curation) |
| Ultrasound | In scope, lower priority (relayed) |
| `acquisition_group_id` | Not EMBED data (relayed) |
| Validated manufacturers | Hologic and GE only; Siemens DBT failed in notebooks, and no outputs are in use (from the curation session) |
| embed-roi-curation | Adopts mammo-aligner v0.3.0 (relayed) |
| P1 | C0 runs as **one inspection script that the maintainer runs** on the EMBED server. It returns aggregate outputs only. Q-A1 (V1c orientation and FOV value forms) is part of the same script. The maintainer supplies the MR table columns. |
| P2 | Re-run the six-reviewer check. It runs **after** the core redesign (§5b) and the Q7 design, so the reviewers check the plan once more rather than twice. |
| P3 | Commit `reviews/` |
| Q3 | Remove only the unused `clock_code=` parameter |
| Q4 | **Every source column is preserved on its object by default.** Objects carry sparse attributes that allow missingness. Selected columns are parsed into cleaner types. There is to be no hard-coding of every rule, because EMBED is a living, multi-version dataset. This triggers the **core loading-model redesign** in §5b. |
| Q5 | Remove `realign`, `resize`, `iou`, `intersection_area`, `containment_ratio` and `center_distance`. Keep `centroid`. |
| Q7 | Support **both** identity spaces. Design in a separate session (§5b). Risk is calibrated: PHI pipelines run only on approved servers, under the same rules as direct pandas work on PHI. |
| Q9 | Sequence: **core refactor → other-manufacturer mammograms (FFDM, S2D, DBT, …; this includes Siemens per-frame DBT) → MR → ultrasound.** |
| Q-A2 | Clipping stays in curation |
| Q-A3 | **New direction:** this library may import mammo-aligner and parse each image's alignment at load time. It exposes re-align methods for images and ROIs but does not apply them by default. This is classed as data harmonization, which is in scope. This **supersedes** the interop report's "no dependency" recommendation; see §5b for the Python-floor consequence. |

**Open:**

| # | Question | Status |
|---|---|---|
| Q8 | ROI convention shared with embed-roi-curation (I-9 writer) | **Re-assessed after the maintainer's pushback.** "Refuse fractional boxes" was wrong. The ROIs are ours to regenerate, so we keep the data and round it. Curation's `export.inclusive_box` already uses a covering rule: floor the starts; take ceil(stop) − 1; clamp to the image; snap values within 1e-9 of an integer. Proposed single convention: continuous half-open boxes are canonical in both libraries, and one documented rule converts them to EMBED's inclusive integers. That rule lives with the format owner (this library's I-9 writer) and curation imports it. Awaiting the maintainer. |
| Q-A4 | `"dicom-pixel"` frame label | **Withdrawn by the lead.** `coordinate_frame_id` is this library's own field, not EMBED's: it exists since the model began, is unbound on load, and inside this library is used only by the D3 landmark code. Curation uses it for its own frame checks (`"image:<id>"`). The proposed stamp solved "stored vs aligned ROIs on the graph". That problem does not arise: curation stores only stored-frame ROIs, and the Q-A3 realign methods return new values rather than mutating ROIs. The field's ownership goes to the necessity pass. |
| Q-A6 | `dicom_attributes()` | **Dropped (maintainer).** It is not needed once all source columns are preserved (Q4) and alignment is parsed at load (Q-A3). |
| Necessity pass | Re-check every plan item against today's decisions | **Requested by the maintainer.** Find items that solve problems that don't exist: workarounds for issues that another project owns (curation, mammo-aligner, or the upcoming ROI regeneration) and could fix at the source, or items made moot by later answers (Q4 store-everything, Q-A3, Python 3.12, ROI regeneration). |
| Q6-confirm | Relayed statements | Quoted in chat for the maintainer to confirm |
| Q10 | Python floor | **Decided in the core-redesign session: 3.12 for both embed-data-graph and embed-roi-curation.** All environments are `uv`-managed, so server interpreters are not a concern. The floor change lands early in Phase 0 (CORE2-11), paired with the change in curation's branch. AGENTS.md's 3.9 rule is amended with it. |
| O-11 | Memory budget | **Decided:** about 4 GB per million images is acceptable (lower is better). Measure it in CORE2-1. |
| O2 | Unrequested PHI columns | **Decided:** leave them out unless requested. |
| O3/O4 | PHI column names and tables | **Answered:** there is no single answer, so the design needs configurable name pairing with per-instance overrides. Details are under "Identity-space naming" below. |
| O-9 | `ImageStack` / Series entity | Maintainer leans yes: MR series and DBT need it. Curation never objected; its draft only said it wasn't requesting one. See "O-9 context" below. Waiting for curation's confirmation. |
| O-1 … O-11 | Core redesign questions ([core-model-redesign.md](core-model-redesign.md) §14). They cover the store name, raw-column naming, conflict severity, release precedence, duplicate orientation types, issue volume, catalog export, pathology specimen, `ImageStack`, Q10 and the memory budget (≈4 GB per million images). | Open |
| O1 … O7 | Identity-space questions ([identity-spaces.md](identity-spaces.md) §8). They cover: whether the set of spaces is closed; whether unrequested PHI columns are stored; original column names; whether PHI tables carry anonymized dates; the default primary space; `columns=` remaps; issue redaction. | Open |
| C0 run | CORE2-0 and ID-1 both extend the audit script. The extensions should land **before** the maintainer runs it, so it runs only once. | Waiting for the extensions |

- **Identity-space naming (maintainer, O3/O4).**
  - **Default pairing rule for ID, date and age columns:** strip `_anon` to
    get the PHI column. For example `empi_anon`→`empi`,
    `studydate_anon`→`studydate`, `procdate_anon`→`procdate`,
    `age_at_study_anon`→`age_at_study`.
  - **Exceptions are declared,** for example `acc_anon`→`accession`.
  - **Instance-level overrides must be easy,** for when the current tables
    name a feature differently.
  - **Three table versions:**
    - `phi` holds PHI columns only;
    - `anon` holds anonymized columns only;
    - `phi_anon` holds both, so it carries both the PHI and the anonymized
      dates.
  - **Image metadata:**
    - The DICOM files themselves are anonymized: `anon_dicom_path` points to
      them.
    - `orig_dicom_path` (in `phi_anon`) points to the original files.
    - The anonymized accession is `AccessionNumber_anon` in some metadata
      table versions and `acc_anon` in others.
    - PHI identifiers generally use DICOM tag names (`PatientID`,
      `AccessionNumber`), but this varies.
- **O-9 context (lead).**
  - **Curation's MR draft (I-4) never objected to a Series entity.** It said
    "No Series/Volume entity is requested; grouping, volume assembly and
    translation stay in curation." That kept the upstream request minimal,
    following the lead's earlier "raw values, no geometry maths" framing.
  - **Under §0, a stack or series entity is linking, which is in scope:**
    membership, ordering by `InstanceNumber` or position, frame↔file mapping,
    and series-level attributes.
  - **Volume assembly and geometry maths stay in curation,** because they are
    processing.
  - **Recommendation:** adopt `ImageStack` in CORE2-13, covering DICOM series
    (MR) and multi-file DBT (Siemens). Single-file DBT stays a single image
    with frames.
  - **Curation's reply (working position, pending its user).**
    - It has no objection, and the I-4 sentence is withdrawn. Curation would
      read membership from the graph and drop its own series and time-point
      grouping.
    - **Its requirements, which go into the CORE2-13 design:**
      - **(a) A series is not a volume.** DCE series hold several temporal
        positions under one series UID, so a stack must expose per-member
        `TemporalPositionIdentifier` or support sub-stacks. It must not be
        defined as one spatial volume.
      - **(b) Source order is not spatial order.** Order members by
        `InstanceNumber`, documented as *source* order. Spatial sorting and
        the checks for mixed orientation or duplicate positions stay in
        curation. The stack promises no spatial consistency.
      - **(c) Siemens per-frame DBT.** State explicitly which ordering defines
        the frame index, and its base. Never infer it silently, because
        Siemens is unvalidated. Give each stack a stable `stack_id`.
      - **(d) ROI attachment.** A GSPS may reference one per-frame SOP UID,
        which must resolve to (stack, frame index). Decide whether ROIs attach
        to the stack or to a stack-level image.
      - **(e) One frame-resolution API for both storage styles:** multi-file
        series, and single-file multi-frame objects (Enhanced MR, Hologic DBT,
        US cines).
      - **(f) Placement of attributes.** Series-level attributes are
        `SeriesDescription`, `ImageType`, `FrameOfReferenceUID`,
        `SeriesNumber` and the anonymized series UID (identity spaces).
        Per-member geometry (IPP, IOP, `PixelSpacing`, `SliceThickness`)
        stays on members, raw plus parsed.
- **Q1 (D7 correction): answered: keep.** Rename
  `label_pipeline_loading.py` and its document as `projection_workload`, and
  cut the ELP sections.
- **Q2 (D9): corrected by the lead: bind, do not drop** (§0, §3 D9).
  `PatientOrientation`, `FieldOfViewRotation` and `FieldOfViewHorizontalFlip`
  are EMBED image-metadata columns, and the library's existing types were
  written for them. The catalog's "unresolved" status means it has not
  annotated those DICOM attributes. It does not mean the data is absent or
  unusable, and treating it as a reason to drop them was wrong.
- **Q3 (D8 detail): reframed.** No clock data is at stake.
  - EMBED encodes the clock hour inside the MagView `location` code. The loader
    already parses it from there (`_parse_clock_from_location`), stores it as
    `AnatomicalPosition.clock_position`, and projects it as `clock_hour`
    (probe-verified).
  - The unused `clock_code=` parameter serves a dedicated clock column that no
    EMBED table has.
  - **Recommended:** remove only that parameter and its parser. Location-derived
    clock parsing stays, and its tests move to go through `load_embed`.
- **Q4 (new): coverage audit and silent column loss (workstream C).** Should a
  coverage audit (C0) run before implementation starts? And how should unbound
  columns be preserved (C2): as an opt-in passthrough, or only by binding plus
  a report of what was dropped?
- **Q5 (new): classify the borderline items** listed in §0 under the
  maintainer's scope definition:
  - the ROI matching helpers;
  - `realign` and `resize`;
  - the derived image and exam interpretations.

  **Lead recommendation:**
  - the matching helpers and `realign`/`resize` are processing, so they move
    downstream (most likely `mammo-aligner` for the transforms), each with a
    migration row;
  - the derived interpretations parse EMBED codes, so they stay.

  The interop report (§5.4) reached the same classification independently:
  - **Remove:** `realign`, `resize`, `iou`, `intersection_area`,
    `containment_ratio` and `center_distance`. Flips and transposes already
    live in mammo-aligner. Scaling, cropping and matching belong to consumers.
    No EMBED data is lost: both coordinate conventions and the image size stay
    on the graph.
  - **Keep:** `height`, `width`, `area`, the inclusive and exclusive
    accessors, `coordinate_frame_id`, and `validate`'s bounds checks.
  - **Your call:** `centroid` (describes one box, but is the first step toward
    localization), and where the removed metrics should be kept as reference
    snippets.
- **Q6: MR. Decided (maintainer, relayed by the curation session):** MR is in
  scope, at lower priority than mammography. V2 ultrasound (single-frame and
  cine) is also in scope eventually. Both go through the C-MOD image-model
  design first.
  - **Still open for you:** the priority of Siemens DBT stored one file per
    frame.
  - **Please confirm:** that this relayed decision matches your intent. The
    lead received it from another session, not from you directly.
- **Q7 (new): identity spaces (I-6).** Should an image carry both the
  anonymized and original identity spaces as named spaces, with one chosen as
  primary at load time? This changes how `source_path` and `source_paths`
  behave, and it overlaps Q4. Under the §0 principle, both spaces are EMBED
  data.
- **Q8 (new): EMBED row writer (I-9).** Is exporting graph ROIs back to EMBED's
  image-row format in scope?
  - **Lead view:** yes. Re-serializing EMBED's own representation is
    presentation, not feature extraction.
  - **Constraint:** fractional boxes should be refused rather than guessed
    unless a documented covering rule is chosen, consistent with ALIGN-6.
- **Interop questions** (report §6): Q-A1 to Q-A6. The main ones are:
  - confirming the observed V1c value forms for orientation and FOV;
  - whether clipping out-of-bounds ROIs belongs in mammo-aligner;
  - whether to take suggestion A1 (unwrapping foreign enums) in mammo-aligner;
  - whether loaded EMBED ROIs should carry an explicit `coordinate_frame_id`
    (Q-A4).

## 7. Reconciliation log (feedback → resolution)

Every feedback point was accepted unless listed here as modified. The six
reviewers agreed with each other except on the four conflicts below.

| Conflict | Positions | Resolution |
|---|---|---|
| Where date rewiring lands | domain #1: all in Phase 0. loading #1 and tabular #3: only the parser in Phase 0, the rest in Phase 2.6 | **All in Phase 0.** D2 is decided. A single landing avoids a second change to identity and validation, and avoids a UX-2 `date_format` noise window. |
| UX-3 phase | journeys #3: additive parts in Phase 1, severity in Phase 2. loading #11: all in Phase 3. tabular #8: projection cannot tell unsupplied from null | **Additive parts in Phase 1**, with loading's capped one-per-table shape. **Severity in Phase 3 with LOAD-6**, using tabular's rule. |
| UX-6 phase and shape | journeys #6: end of Phase 2. tabular #9: after TAB-6, named tables, structural columns only | **End of Phase 2.6, after TAB-6**, with tabular's constraints. The label recipe docs move to Phase 1. |
| Home for the record types | domain report: `clinical/records.py`. journeys #11: keep `clinical/incomplete.py` | **`clinical/incomplete.py`.** It is already the documented home, so there is one fewer migration. Domain reviewer: please confirm. |

Points that were modified, deferred or declined:

- **journeys #12.** No `hormone` alias. An error message names the mapping
  instead, which is consistent with the policy.
- **journeys #4(c).** `Code.matches` is added. The `Code.__eq__` warning is
  **not planned**, because warning on every string comparison is noisy and
  `matches` covers the need.
- **periphery #1.** Not applied unilaterally: it changes a maintainer decision,
  so it is raised as Q1.
- **domain #8.** The `PatientOrientation` choice is raised as Q2 (D9). The
  lead's recommendation is to drop it, based on the catalog's "unresolved"
  status.
- **periphery #11 (`source_y_max` columns).** The names are kept, an explicit
  decision taken by the lead (see Phase 3).
- **loading #13 (`source_scope`).** Kept and documented as a label only. No
  change.
- **graph-core #9 and domain #13.** The CORE-10 placement was accepted. The
  evidence note on MODEL-6 is recorded here and not edited into
  `domain-model.md`.

### Sign-off round (revision 2 → 2.1)

All six reviewers returned OBJECT, each with narrow blocking fixes. All of
them were applied as proposed:

- **graph-core:**
  - The D6 check moves to a base-class step that subclasses do not override.
    `Exam._prepare_update` does not call `super()`.
  - D1 keeps today's `ValueError` for any different `patient_id`.
- **domain-model + tabular:** D2 specifies a naive-UTC `datetime` return, so
  projection keeps time of day. Day-level consumers use the reported calendar
  day.
- **domain-model + loading:** LOAD-9 ran before the MODEL-5 field specs it
  calls. The domain fix was taken: a new Phase 2 step 4a runs MODEL-7 and
  MODEL-5 before the loader steps. Loading's alternative, moving LOAD-9 into
  step 7, fixes the same dependency.
- **loading:** LOAD-3 now lands before LOAD-1, so `value_parse` has its
  context from the start.
- **periphery:**
  - REPO-7a now lands before D3.
  - D7 is split into D7a (visualization, first, with no Q1 dependency) and D7b
    (benchmarks, after Q1), with a fallback if Q1 is declined.
  - The CONTRIBUTING line numbers are corrected.
- **user-journeys:** §4 now requires a per-entity `to_dict` key and type diff,
  and lists the `to_dict` changes among the silent changes.
- **Non-blocking:**
  - The domain reviewer confirmed `clinical/incomplete.py` and accepted the Q2
    recommendation.
  - The tabular reviewer corrected the TAB-1 timing to 16–19% warm.

### Final round (revision 2.1 → 2.2)

Five reviewers confirmed. The loading reviewer objected that a naive-UTC
`datetime` cannot recover the reported calendar day for LOAD-1 and the loader
date sites. Fix: add `parse_clinical_day`, which uses the same grammar and
returns the reported day. Day-level consumers call it, and only projection
calls `parse_clinical_date`.

**Status: all six reviewers confirmed revision 2.2.** Two implementation notes
are carried into Phase 0:

- Both parsers treat pandas `NaT` and NaN as missing.
- LOAD-1 guards a `None` day, keeping the stripped text and never calling
  `.isoformat()` on `None`.

Before implementation starts, the maintainer still needs to answer Q1–Q3 (§6).

## 8. Not recommended (reviewers checked and rejected)

- Collapsing the `Reference` role system, `_plan` or `_check_available`.
- Merging the `Pathology`, registry and unresolved types, or `Laterality` with
  `BreastSide`.
- Removing the typed per-kind accessors, or merging `remove`, `pop` and
  `detach`. Document them instead.
- Shrinking the `load_embed` keyword set.
- Renaming tables or changing enum values.
- Reusing `y_max`/`x_max` with an inclusive meaning.
- Adding parent exam columns to pathology rows (temporal co-location
  guardrail).
