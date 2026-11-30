# Review: tabular / projection layer

Scope: `src/embed_data_graph/core/tabular.py`, `core/tables.py`,
`core/selection.py`, the `DatasetGraph.records/table_schema/table/tables/select`
methods (`core/graph.py:860-1012`), `docs/tabular.md`, `examples/tabular_views.py`,
`benchmarks/tabular_projection.py`, `benchmarks/label-pipeline-loading.md`,
`tests/graph/test_tabular.py`, `tests/graph/test_views.py`.
Read-only review at `0b2a84f`. Claims marked *verified* were checked by running
code (scripts in the session scratchpad; commands are quoted where useful).

## 1. Summary and verdict

The **public surface is mostly right-sized.** A researcher needs three concepts
to get a DataFrame: a table name, `records` (no pandas) vs `table` (pandas), and
optionally `select` to scope it. Optional pandas is handled cleanly. Pandas is
imported only inside `tabular.dataframe`, typing uses `TYPE_CHECKING`, and a
subprocess test asserts that `records` never imports pandas. The output contract
is deterministic, typed and well tested: 47 tests pass across the tabular, views
and source-key suites, and the example runs.

The **internals carry the overengineering and the organization problems**, along
with one real UX gap:

- **No batched-table API.** `table(name)` re-projects the graph on every call.
  The main downstream consumer (ELP) calls it 17 times, and the repository's own
  benchmark reaches into the private `project` helper to work around this
  (TAB-1).
- **`core/tables.py` belongs to the loader, not the projection layer.** It
  normalizes *input* rows for `sources/embed/loader.py` and has nothing to do
  with `tables()`. Its name collides with the output API, and it carries dead
  parameters (TAB-2).
- **Graph core depends on projection internals.** Issue attribution is a
  heuristic private to `tabular.py` (it parses grain names out of issue codes),
  yet `graph.partition` and `Selection` import it to filter diagnostics (TAB-3).
- **Two subgraph builders do the same job.** `Selection._projection`
  re-implements most of `graph._copy` by poking private registries (TAB-4).
- **The schema has no single declaration.** It is assembled from name-keyed
  type sets, string field lists, special cases in `table_schema`, and special
  cases in `_entity_row`. The 420 lines of column tables in `docs/tabular.md`
  are a hand-made copy that has already drifted (TAB-5, *verified*).
- **`project()` is one 150-line function.** The recent performance work is
  correct, but it threaded `wanted` checks through all of it. Most of that
  complexity comes from the `issues` table, which mixes load history with
  date-parsing diagnostics made during projection (TAB-6).
- **Dates follow three contracts.** Entities store raw strings, projection
  accepts ISO and `MM/DD/YYYY`, and `validate()` accepts only ISO (TAB-7,
  *verified*).

**Verdict:** keep the public model (`records` / `table` / `tables` /
`table_schema`, plus `select`). Add selected-table batching and typed table
names. Move input-row normalization out of `core/`, move issue addressing out
of `tabular.py`, and unify the two subgraph builders. Replace the imperative
schema assembly with one declarative spec that generates the doc column lists.
All of this preserves current outputs. The 600-line doc reflects duplicated
column lists and misplaced loading semantics more than an intricate API. The
intrinsic complexity sits in one place: the supplementary `unresolved` /
`issues` tables (TAB-10).

## 2. Concept map and data flow

```
                 input side (loader only)                       output side (projection)
 rows / DataFrame ──► core/tables.iter_records ──► TableRecord ──► sources/embed/loader._materialize ──► Issue
                      (TableIssue, TableNormalizationError)            │
                                                                       ▼
                                                                 DatasetGraph  (entities, unresolved_records, load_issues)
                                                                       │
                    ┌──────────────────────────────────────────────────┼──────────────────────────┐
                    ▼                                                  ▼                          ▼
     graph.select(level, predicate)                       graph.partition(level, key)     graph.records(name)
        → Selection (live, non-owning)                       → {group: DatasetGraph}       graph.table(name)
        Selection._projection() builds a temp graph          (deep copies + context)       graph.tables()
        (same rules as _copy, no deepcopy)                                                 graph.table_schema(name)
                    │                                                  │                          │
                    └──── records/table/tables/table_schema ───────────┴──────────► tabular.project(graph, requested)
                                                                                           │  _entity_row, _leaves, _issue_row,
                                                                                           │  _encode (keys), _date, _scalar
                                                                                           ▼
                                                                           Dict[name, List[Dict[str, Scalar]]]
                                                                                           │ tabular.dataframe(rows, schema)
                                                                                           ▼  (imports pandas here only)
                                                                                     pandas.DataFrame
```

Researcher-facing concepts and their overlap:

| Concept | Purpose | Overlap / issue |
|---|---|---|
| table name (20 strings) | picks grain/link/supplementary table | untyped `str`; plural (`exams`) while `select` levels are singular (`exam`) (TAB-8) |
| `records(name)` | list of dicts, no pandas | distinct and justified |
| `table(name)` | one DataFrame | full re-projection per call (TAB-1) |
| `tables()` | all 20 DataFrames from one snapshot | the only batch path, and it always builds the large `values` table (TAB-1) |
| `table_schema(name)` | columns, logical types, key | fine; single schema source is internal-only (TAB-5) |
| `select` → `Selection` | live, non-owning subset that exposes the same 4 methods | duplicate subgraph builder (TAB-4) |
| `partition` | independent deep-copied graphs | same projection semantics as `Selection`; parity is maintained only by a test |
| "views" | not a projection concept | ELP and `docs/api.md` call tables and Selections "views"; `test_views.py` tests entity collection properties (breast sides), not tables (cross-area note) |

## 3. Findings (ranked)

### TAB-1. No selected-table batch; per-table calls re-project the whole graph
- **Where:** `core/graph.py:928-972` (`table` calls `records`, which calls `project(self, (name,))`; `tables` calls `project(self)` for all 20 tables); `core/selection.py:107-134`; `benchmarks/label_pipeline_loading.py:89` imports the private `project`, `dataframe` and `table_schema`.
- **Evidence (*verified*):** on the 400-patient synthetic fixture
  (`benchmarks.graph_loading.fixture(400)`), the timings were:
  - `[g.table(n) for n in all 20]`: 0.855 s.
  - `g.tables()`: 0.205 s.
  - `records` for all tables except `values`: 0.138 s.

  `values` has 56,400 rows against 400 exams, so `tables()` mostly pays for
  `values`. `benchmarks/label-pipeline-loading.md` §"What to change first" item 3
  measured 13.22 s down to 6.03 s at 96k rows when ELP's 17 tables were batched.
  It explicitly proposes "a supported selected-table call".
- **Category:** researcher UX / performance placement. **Severity:** High.
- **Proposed change:** make `tables(self, names: Optional[Iterable[TableName]] = None)`
  build one snapshot of only the requested tables, on both `DatasetGraph` and
  `Selection`. Keep `table(name)` as `tables([name])[name]`. Move the benchmark
  off `project`.
- **API / behavior impact:** additive. `tables()` with no argument is unchanged.
  Outputs are identical because `project(graph, requested)` already exists and
  is tested to produce the same rows.
- **Effort:** S. The plumbing exists; it needs a signature, a docstring, a
  test, and doc updates.

### TAB-2. `core/tables.py` is loader input normalization, misplaced and partly dead
- **Where:** `core/tables.py` (all of it); its only production consumer is `sources/embed/loader.py:35,590-637`.
  - Dead parameters: `index_values`, `range_index` and `index_unique` are computed in `_dataframe_rows` (`tables.py:211-246`, including an O(n) `list(index)`), passed into `_records_from_rows` (`:249-257`), and never read.
  - `TableRecord.row` (`:110`) and `TableRecord.__iter__` (`:115`) have no callers outside the module (grep across `src`/`tests`).
- **Evidence:**
  - The name sits next to `tabular.py` and the public `tables()`, but the module has nothing to do with projection.
  - `TableIssue` duplicates `Issue` fields (code, message, severity, ordinal), and the loader converts every `TableIssue` into an `Issue` straight away (`loader.py:593-607`).
  - `benchmarks/label-pipeline-loading.md` links this file as "Table normalization" for *graph construction* costs, which confirms it is an ingestion concern.
- **Category:** organization / dead code. **Severity:** High for orientation (a reader looking for "tables" lands in the wrong layer), Low for runtime.
- **Proposed change:**
  - Move the module to `sources/_rows.py`, or `sources/embed/rows.py` if no second source is planned, and rename it after its job (`iter_input_rows`).
  - Delete the three unused DataFrame-index parameters and the `index` materialization. The docs already promise that indexes never define identity, and the "index length mismatch" guard is the only use of `list(index)`; `len(table.index)` covers it.
  - Make `TableIssue`, `TableRecord`, `.row` and `__iter__` private, or emit `Issue` directly with `context["ordinal"]`.
- **API / behavior impact:** none on the root API. `core.tables` is not in `embed_data_graph.__all__` or in `docs/api.md`'s supported-module list. Only `tests/model/test_source_keys.py` imports `iter_records`; update that import. Source-key diagnostics keep their codes and severities.
- **Effort:** S.

### TAB-3. Issue attribution is a projection-private heuristic that graph core depends on
- **Where:** `tabular.py:295-321` (`_issue_row`); imported by `graph.py:1133-1137` (`_copy`) and `selection.py:45,61-63`.
- **Evidence:**
  - `_issue_row` decides which entity an `Issue` belongs to by context precedence. It checks `grain`, then `identity` with the grain found by splitting `issue.code` on `_` (`:305-309`), then `attachment`, `accession_number` and `patient_id`.
  - Partition and selection then filter `load_issues` with `(_issue_row(issue)["kind"], _issue_row(issue)["entity_key"]) in keys`. That calls `_issue_row` twice per issue, and each call JSON-encodes the whole context (`_encode(dict(context))`) and the row.
  - The core graph therefore depends on a private helper of an optional output layer, and an issue's "address" is a projection artifact rather than a property of the issue.
- **Category:** layering / coherence (also a modest performance cost). **Severity:** High.
- **Proposed change:**
  - Make the address explicit. Add `Issue.subject -> Optional[Tuple[str, Hashable]]` in `core/source.py`, set it when the loader creates the issue (the loader knows the grain), and keep the current inference only as a fallback for issues that lack it.
  - Partition and selection filter on `issue.subject`; `_issue_row` reads it.
  - Remove the code-string parsing once every loader issue sets the subject.
- **API / behavior impact:** additive (`Issue` gains an optional field). Partition, selection and `issues` output stay the same when the explicit subject matches today's inference; a regression test over the existing loader fixtures can check that. The `issues` table schema is unchanged.
- **Effort:** M. It touches loader issue construction, a cross-area change (see §5).

### TAB-4. `Selection._projection` duplicates `DatasetGraph._copy`
- **Where:** `selection.py:42-64` against `graph.py:1094-1138`.
- **Evidence:** both functions gather `_members`, add ancestors, rebuild unresolved records from `_record_index()`, and filter `load_issues` with the same `_issue_row` expression. Differences:
  - `Selection` writes `result._entities` and `result._registry_groups` directly instead of calling `_add`.
  - `Selection` omits deepcopy, the linked-exam inbound fix-up, the `_context` marks, and the `scope` argument for patient-level selection.
  - Parity is enforced only by `test_partition_and_selection_match_and_do_not_copy_consumer_state`.

  A probe of a patient-level and an exam-level selection against a registry entry not reached from any exam found no divergence (*verified*). The two copies can still drift, and `Selection` relies on graph internals from another module.
- **Category:** duplication / encapsulation. **Severity:** Medium-High.
- **Proposed change:** add one `DatasetGraph._subgraph(selected, *, copy: bool, scope=None) -> DatasetGraph` in `graph.py`. `partition` uses `copy=True`; `Selection._projection` uses `copy=False` and keeps live objects, no context marks and no graph pointers. `Selection` then contains only its four delegating methods.
- **API / behavior impact:** none. Selection still projects live values of a snapshot membership, and partition still deep-copies.
- **Effort:** S-M. Owned jointly with the graph-core reviewer.

### TAB-5. Schemas are not declared once; the docs copy has drifted
- **Where:** `tabular.py:45-90` and `:92-140` (schema assembly), `:235-286` (`_entity_row` special cases), `docs/tabular.md:180-601` (hand-written column lists).
- **Evidence:**
  - **Column types are keyed by name across all tables.** `_DATES`, `_INTS`, `_NUMBERS` and `_BOOLS` are global name sets, so a column's type depends on its name everywhere. A new `confidence` or `height` column in another table silently inherits a type.
  - **Columns come from four places:**
    - `_FIELDS` space-separated strings, read via `getattr`.
    - `_CODES`, which adds a `_meaning` pair per code.
    - Ad-hoc appends in `table_schema`: `source_finding_number` for findings and `record_id` for registry, both "appended so earlier column positions stay stable".
    - Overrides in `_entity_row` for procedures, pathology, findings, ROIs and registry.
  - **The `unresolved` schema (85 columns) is assembled by hand** from pieces of the others plus append-only addenda.
  - **The docs have drifted (*verified*).** Parsing each `### <table>` section of `docs/tabular.md` and comparing it to `table_schema(name).columns` shows the `findings` list missing `source_finding_number` and the `registry` list missing `record_id`. Both appear only in trailing paragraphs at the end of the file (`:588-601`), against the doc's own claim that "the following schemas are the versioned public column lists".
  - **No test compares the docs with the schema.**
  - **Entity classes do not declare projection.** The mapping from attribute to column lives entirely in `tabular.py`. That is acceptable, but then it needs to be one table, not four mechanisms.
- **Category:** single source of truth / maintainability. **Severity:** Medium-High.
- **Proposed change:**
  - Declare each table once in `tabular.py`, for example `_TABLES: Dict[str, Tuple[Column, ...]]` with `Column(name, type, extract)`, where `extract` takes the entity and returns the raw value. Code columns use a `code("assessment", via=...)` helper that emits both cells.
  - Derive `table_schema`, the grain row builder and the `unresolved` union from it.
  - Generate the docs' "Column lists" section with a `tools/` script, and add a test that the generated block matches the docs, or embed only `table_schema` output and drop the hand tables.
  - Decide whether *positional* column stability is really a contract. DataFrame consumers index by name. If it stays, state it once in the contract and enforce it with an append-only snapshot test rather than inline comments.
- **API / behavior impact:** none if the spec reproduces current order and types; check this with a snapshot test of all 20 schemas before refactoring. Fixing the docs is pure correction.
- **Effort:** M.

### TAB-6. `project()` is a monolith; the performance work spread `wanted` checks through it
- **Where:** `tabular.py:324-482`, recent commit `49420b0 refactor(tabular): project only requested rows and diagnostics`.
- **Evidence:**
  - A single function builds 20 outputs with about 14 `wanted`-dependent branches: `project_rows`, `date_columns`, `include_unresolved`, `if not (wanted & {"unresolved","issues"})`, `if "unresolved" not in wanted and not isinstance(...)`, and others.
  - The root cause is that the `issues` table is not a pure projection. It merges `graph.load_issues` with `missing_date`/`invalid_date` diagnostics that are discovered *while normalizing cells*, so a request for `issues` alone must walk every grain's date columns and every unresolved record. That is the coupling the optimization had to thread through (`:344-345`, `:372`, `:401`, `:427-431`).
  - The benchmark doc attributes 77% of projection time at 96k rows to `issues`, `unresolved` and `unresolved_values`.
  - Entity keys are re-encoded per table: `_encode(entity.key)` is called for grains, links and values separately, and again in `_copy`.
- **Category:** complexity in the wrong place. **Severity:** Medium.
- **Proposed change:**
  - Split `project` into per-family builders (`_grain_rows`, `_link_rows`, `_value_rows`, `_unresolved_rows`, `_issue_rows`) over a shared `_Snapshot` that lazily caches encoded keys and the unresolved-record list. `project(requested)` then just calls the builders it needs.
  - Make date diagnostics their own pass (`_date_diagnostics(snapshot)`) that reads only the date columns from the TAB-5 spec, instead of a side effect of `normalize`.
  - The "only build what's requested" optimization then falls out structurally, with no flags.
- **API / behavior impact:** none. This is an internal refactor; guard it with the existing tests plus the benchmark's `--compare-views` equality check.
- **Effort:** M.

### TAB-7. Three different date contracts
- **Where:** entity fields keep raw input strings; `tabular.py:208-227` (`_date`) accepts ISO and `%m/%d/%Y`, converts to naive UTC, and drops values outside 1678–2262; `core/validation.py:169-180` accepts only `date.fromisoformat(str(value)[:10])`.
- **Evidence (*verified*):**
  - `load_embed(exams=[{..., "studydate_anon": "01/02/2020"}])` stores `exam.exam_date == '01/02/2020'`.
  - `records("exams")` parses it to 2020-01-02 with no issue.
  - `validate(exam)` reports `date_format` for the same value.
  - A researcher filtering by `validate` and one reading `table("exams")` disagree about the same cell.
- **Category:** semantic coherence. **Severity:** Medium.
- **Proposed change:** add one `parse_clinical_date(value) -> Optional[datetime]` in `core` (`source.py` or `primitives.py`), used by both projection and validation. Keep the nanosecond range clamp in `dataframe` only, or document it as part of the shared parser.
- **API / behavior impact:** `validate` stops flagging `MM/DD/YYYY`. That is a behavior change the domain/validation owner must accept, or projection should stop accepting it. Either way, pick one rule and document it in `contract.md`.
- **Effort:** S.

### TAB-8. Table names are untyped and use a different vocabulary from levels
- **Where:** `graph.py:860,906,928` (`name: str`), `selection.py:66,90,104` (`name: str`), and `select(level=Literal[...])` overloads at `graph.py:975-996`.
- **Evidence:**
  - Researchers must memorize 20 names. Editors offer no completion and type checkers accept typos, which raise `ValueError` only at runtime.
  - Levels are singular kinds (`"exam"`, `"registry"`, `"roi"`) while tables are plural (`"exams"`, `"rois"`) except `"pathology"` and `"registry"`, so `graph.select(level="exam", ...).table("exams")` mixes both.
  - AGENTS.md asks for "statically discoverable signatures".
- **Category:** researcher UX / typing. **Severity:** Medium.
- **Proposed change:** add `TableName = Literal["patients", ..., "issues"]` and `TABLE_NAMES: Tuple[TableName, ...]` in `core/tabular.py`, exported next to `TableSchema`, and use them in all signatures. Do not rename tables; they are a public contract.
- **API / behavior impact:** typing-only and additive. Runtime still accepts `str` and raises `ValueError` as today.
- **Effort:** S.

### TAB-9. `docs/tabular.md` is long because of duplication and misplaced content, not API intricacy
- **Where:** `docs/tabular.md` (601 lines).
- **Evidence:**
  - About 420 lines are column tables that duplicate `table_schema` (TAB-5).
  - Of roughly 150 lines of prose, much is EMBED *loading* semantics rather than projection: how a supplied null side becomes BILATERAL for unkeyed findings, invalid-accession wrappers versus typed records, conflicting-value nulling. Those belong in `contract.md`.
  - Two schema addenda trail the column lists out of place (`:588-601`).
  - There is no "which table answers my question" entry point. The intro jumps straight from method names to key encoding.
- **Category:** documentation organization. **Severity:** Medium.
- **Proposed change:** restructure into:
  1. A quick start: `records` / `table` / `tables(names)` / `select`.
  2. A table-family guide: grain, link, `values`, `unresolved`, `issues`, each with when to use it and its key.
  3. Cross-cutting contracts: keys, dates, codes, nullability and dtypes.
  4. A generated column reference.

  Move the loading semantics to `contract.md` and link to it. The target is under 200 hand-written lines.
- **API / behavior impact:** none.
- **Effort:** S-M, after TAB-5.

### TAB-10. `unresolved` is an 85-column union, and its key can be multi-kilobyte
- **Where:** `tabular.py:112-131` (schema), `:419` (`record_key = _encode((base, occurrence))`, where `base` encodes the address plus every semantic leaf); `benchmarks/label-pipeline-loading.md` §"Sentinel accessions".
- **Evidence:**
  - **Union of five record kinds.** `unresolved` combines unkeyed finding, procedure, pathology, unkeyed registry and invalid-accession wrapper rows, so each row is mostly null.
  - **Each parity fix widens it.** In git history, `c5814c9` added unkeyed descriptors and raw severity, and `91f37b1` added pathology descriptor slots; both appended columns.
  - **`record_key` embeds the full record contents.** The benchmark measured an average of 5,068 characters per `unresolved_values` row. That one column took 126 MiB of a 128 MiB frame, and every leaf row repeats it.
  - **The contract allows a shorter key.** It already calls `record_key` "a snapshot occurrence only" and opaque.
- **Category:** design / memory. **Severity:** Medium (it scales with data-quality problems, so it hits the clinical datasets hardest).
- **Proposed change:**
  - (a) Make `record_key` a fixed-length digest of the same canonical encoding, for example `sha256(base)[:32] + ":" + occurrence`. It stays deterministic, unique in practice and opaque, and the `address` column already carries the human-readable locator.
  - (b) Longer term, consider per-kind supplementary tables (`unresolved_findings`, `unresolved_procedures`, ...) as typed views next to the union table, instead of widening the union.
- **API / behavior impact:** (a) changes key *values* but not the schema or the documented semantics. Flag it as a compatibility decision for downstream caches, as the benchmark doc already notes. (b) is additive.
- **Effort:** (a) S; (b) M.

### TAB-11. Optional pandas: clean code path, but no install path or hint
- **Where:** `tabular.py:485-498`, `pyproject.toml:15-23`.
- **Evidence (*verified*):**
  - With pandas blocked, `g.table("exams")` raises the bare `ImportError: No module named pandas`.
  - pandas is listed only in the `dev` extra, so there is no `embed-data-graph[pandas]` for researchers, even though the docstrings say "Install it to use DataFrames".
  - `TableSchema.columns` documents dtypes (`Int64`, `Float64`, `string`, `boolean`) that assume pandas ≥ 2 without declaring that bound for users.
- **Category:** researcher UX / packaging. **Severity:** Low-Medium.
- **Proposed change:**
  - Add `[project.optional-dependencies] pandas = ["pandas>=2.0"]`.
  - Wrap the import in `dataframe()` and re-raise as `ImportError("graph.table/tables require pandas>=2.0; install embed-data-graph[pandas]")` with `from exc`.
- **API / behavior impact:** the exception type is unchanged and only the message improves.
- **Effort:** XS.

## 4. Proposed target design

```
core/tabular.py            (public: TableSchema, Scalar, TableName, TABLE_NAMES)
  _TABLES: declarative column spec per table  ── single source for schema, rows, docs
  _Snapshot(graph): lazy key cache, unresolved list, subject-addressed issues
  builders: _grain_rows / _link_rows / _value_rows / _unresolved_rows / _issue_rows / _date_diagnostics
  project(graph, names) -> {name: rows}         (calls only requested builders)
  dataframe(rows, schema)                        (pandas import + friendly ImportError)

core/graph.py
  records(name: TableName) / table(name: TableName) / tables(names: Optional[Iterable[TableName]] = None)
  table_schema(name: TableName)
  _subgraph(selected, copy: bool)  ── shared by partition and Selection

core/selection.py           thin: holds objects; projection methods delegate to graph._subgraph(copy=False)
core/source.py              Issue.subject (explicit address); parse_clinical_date shared with validation
sources/_rows.py            (moved from core/tables.py; dead index params removed; private record types)
docs/tabular.md             ~200 lines hand-written + generated column reference (tested)
```

How a researcher sees it after the change: "`graph.tables(["exams", "findings", "unresolved"])`
for DataFrames, `graph.records(...)` without pandas, `graph.select(...)` to scope;
`table_schema` and the generated reference for columns." That is the same
concept count as today, with one fast batched path, typed names, and docs that
cannot drift.

Suggested order:
1. TAB-1, TAB-8 and TAB-11: small additive UX wins.
2. TAB-2: mechanical move.
3. Schema snapshot test, then TAB-5.
4. TAB-6 on top of the TAB-5 spec.
5. TAB-3 and TAB-4 with the graph-core and loading owners.
6. TAB-7 with the domain/validation owner.
7. TAB-10(a) as an explicit compatibility decision.

## 5. Cross-area notes

- **Loading (`sources/embed/`):**
  - TAB-2 moves `iter_records` next to its only consumer, `loader._materialize`.
  - TAB-3 needs the loader to stamp an explicit subject on each `Issue` it creates. Issue codes already encode the grain informally (`*_finding_*`, and so on).
  - Much of the prose in `docs/tabular.md` about unkeyed findings and invalid accessions describes loader behavior and belongs in `contract.md`.
- **Graph core (`core/graph.py`):**
  - TAB-4 proposes a shared `_subgraph(copy=...)` for `partition` and `Selection`.
  - `graph._copy` and `Selection` both import `tabular._encode` and `_issue_row`; TAB-3 removes that dependency.
  - `select` and `partition` have parallel overload ladders of 8 levels each; a `Level` → entity-type mapping could share them, but that is graph-core's call.
- **Domain model / validation:**
  - TAB-7, the date parsing disagreement between `validate()` and projection, needs a single shared parser and one documented rule.
  - Entity classes do not own their projection columns. That is fine, provided TAB-5 makes `tabular.py` the one declarative place.
- **Periphery (tests/benchmarks/docs):**
  - `tests/graph/test_views.py` tests entity collection properties (breast sides, aggregation, `to_dict`), not tabular views. Rename it (for example `test_collections.py`) to avoid implying a "views" concept.
  - Add a schema snapshot test and a docs/schema parity test (TAB-5).
  - `benchmarks/label_pipeline_loading.py:89` imports private `project`, `dataframe` and `table_schema`; switch to `tables(names)` after TAB-1.
  - `benchmarks/tabular_projection.py` measures `records("exams")` and `tables()` but not the per-table `table()` loop that real consumers use; add that case.
  - `benchmarks/label-pipeline-loading.md` is a solid investigation report, but it reads as a dated experiment log, with pinned SHAs and patch replays, inside `benchmarks/`. Consider `docs/performance/` or a dated note.
- **Terminology:** "view" is used for Selection (`docs/api.md:85`), for ELP's tables, and in `test_views.py`. Pick one meaning, or drop the word from the library's own docs.
