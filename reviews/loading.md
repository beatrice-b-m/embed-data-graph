# Review: EMBED loading pipeline (`src/embed_data_graph/sources/embed/`)

Scope: `loader.py`, `clinical.py`, `imaging.py`, `histories.py`, `magview.py`,
`procedures_pathology.py`, `_values.py`, `columns.py`, `vocabulary.py`, `LoadReport`.
Read-only review at `0b2a84f` (main). `uv run --frozen pytest tests/loading -q`
gives 290 passed in 0.33 s. Every claim marked **(probed)** was reproduced with
a small synthetic script. The scripts are in the session scratchpad and are not
committed.

## 1. Summary and verdict

The loader's semantic contract is strong and well tested. Rules for refresh
versus merge, absent versus null columns, split findings, unresolved records and
claims per table were clearly worked out against real failure modes. The git
history is a run of `fix(loading)` commits, each closing a specific clinical
ambiguity. The implementation, however, grew by accretion around that contract.
`loader.py` is three things at once: the orchestrator, the adapter for the
patient, exam, finding, history and body-measurement grains, and a second copy
of the shared value helpers. `clinical.py` and `imaging.py` each re-implement
"combine rows → detect conflicts → apply for mode", and each does it
differently. The differences are not cosmetic. They cause real correctness
divergence: raw versus normalized comparison, untyped dates in identities,
silent parse failures, and inconsistent issue severity, codes and provenance.
Diagnostics are the weakest part of the researcher experience. Most adapter
issues are `ERROR` only because that is `Issue`'s default, and several codes
are generated with f-strings, so no vocabulary is documented.

**Verdict:** keep the public surface (`load_embed`, `LoadReport`, `columns`,
`vocabulary`) and the behavioral contract. Fix 2–3 identity and comparison
defects first. Then consolidate the three reconciliation engines into one
`_values`/`_reconcile` layer and move the core-grain adapters out of
`loader.py`. None of this needs a breaking API change. The `load_embed`
signature is large but mostly justified. The real overengineering sits in the
internals, not the options.

## 2. Module map (as of today)

| File | Lines | What it does today |
|---|---:|---|
| `__init__.py` | 5 | Re-exports `load_embed` and `LoadReport`. |
| `loader.py` | 1864 | `LoadReport`; `load_embed` (18 kwargs, ~170-line docstring). It also holds input materialization and `source_keys` checks, the sentinel-accession pre-pass (`_retain_invalid_accessions`), the `parents="existing"` filter, MagView→core projection, and the patient, body-measurement, exam, finding, unkeyed-finding, split-finding and history adapters. Patient-claim application, the generic `_group_rows`/`_combine_fields`/`_updates_for_mode` engine, finding anatomy and descriptor logic, value converters (`_number`, `_birth_year_value`, `_date_value`, `_decoder`), and `FINDING_DESCRIPTORS` are here too. |
| `clinical.py` | 670 | Procedures, pathology, registry (keyed and unkeyed) and MagView associations. It has its own `_Snapshot` state object and its own `_combine`/`_for_mode`/`_current`/`_id_at`/`_exam`/`_claim`. It writes `graph.unresolved_records` and mirrors them into `Patient` private state. |
| `imaging.py` | 382 | Image rows → `MammogramImage` (SOP/path identity, field coercion), and ROI collections from image or ROI rows. It has its own field combine loop and `_distinct`, and a local `_issue()` with no severity. |
| `histories.py` | 422 | Per-row normalizers for medication, procedure and cancer history. These normalizers are "public" (`__all__`, NumPy docstrings) but are only called by `loader._load_history`. |
| `procedures_pathology.py` | 164 | `normalize_procedure` and `normalize_pathology`. Their `source` parameter and returned issues are never used by the caller. |
| `magview.py` | 654 | `normalize_magview_location`, which turns location, depth and clock codes into an `AnatomicalPosition` plus its own evidence and warning dataclasses. The loader then copies these into `Finding*` equivalents. |
| `_values.py` | 188 | Missing-value rule, `scalar`, `cell`, `text`, `code`, `identifier`, `whole_number`, `same`, `reconcile_merge`, `Claims`, `outside_graph_issue`. This is the intended shared layer, but only part of it is shared. |
| `columns.py` | 336 | `DEFAULT_COLUMNS` (13 tables), `_REQUIRED`, `resolve_columns`. Documented specialist module. |
| `vocabulary.py` | 569 | Generated code tables. Documented specialist module; fine as is. |

Call flow of `load_embed`: validate → `resolve_columns` → `_materialize` × 13
→ `_retain_invalid_accessions` → `_keep_existing_parents` →
`_project_core_rows(magview)` → patients → exams → findings (unkeyed retain,
side split, anatomy) → body measures → 3 × history → `clinical.load_clinical`
(procedures, pathology, unresolved, registry, associations) →
`imaging.load_imaging` → `_apply_patient_claims` → `_report_history_anchors` →
`graph.load_issues` append → `LoadReport`.

## 3. Findings (ranked)

### LOAD-1: Procedure identity uses the date's string form, so typed and text dates create duplicate procedures **(probed)**
- **Location:** `procedures_pathology.py:48`, `clinical.py:563`. Contrast with `loader.py:1838` (`_date_value`, used only for patient context and body measures).
- **Evidence:** `performed_date = text(cell(...))`. A `datetime(2020,1,5)` (what you get from `pd.read_csv(parse_dates=...)`) becomes `"2020-01-05 00:00:00"`, but a MagView string gives `"2020-01-05"`. Loading `procedures=` with datetimes and `magview=` with strings for the same biopsy produced **two procedures**: `['2020-01-05 00:00:00', '2020-01-05']`. Pathology then attaches to one of them. `Exam.exam_date` is likewise stored as raw text (`loader.py:909`, `"20200102"` kept verbatim), while patient-attribute contexts store `datetime.date`. A single invocation therefore holds three date representations.
- **Category:** duplication (two date paths) / correctness. **Severity: high.** This is an identity defect that is silent, depends on dtype, and is exactly the case CONTRIBUTING flags ("identity … can change downstream results without an import error").
- **Proposed change:** canonicalize `performed_date`/`procedure_date` with `_date_value` → ISO `YYYY-MM-DD` text before building `ProcedureIdentity`. This keeps the `str` field type and so preserves the API. An unparseable date should become an issue plus an unresolved record, not a distinct identity. Decide separately (it is a minor-version change) whether `exam_date` and `report_documented_date` should also be canonicalized.
- **API/behavior:** behavior change to identity keys for non-ISO inputs. Needs a CHANGELOG entry. Graphs loaded with mixed types will rekey.
- **Effort:** S (half a day plus tests).

### LOAD-2: Clinical conflict detection compares raw cells, so `1` and `"1"` disagree **(probed)**
- **Location:** `clinical.py:604-611` (`_severity_differs`), `clinical.py:637-645` (`_combine`, `value not in values` on raw `cell()` output).
- **Evidence:** a narrow `pathology` row with `path_severity=1` and a MagView row with `path_severity="1"` for the same procedure yield **no pathology**. Both become `ambiguous_pathology_identity` unresolved records, because `_severity_differs` sees two values. The same applies to every procedure and registry payload field via `_combine` (e.g. registry `T_Stage` int versus str between files). By contrast, `loader._combine_fields` converts values first and compares with `_same`. `imaging._distinct` compares coerced values with `in`. That makes three engines with three equality rules.
- **Category:** duplication → correctness. **Severity: high.** Mixed dtypes across the narrow and wide tables are the normal case with pandas, where object columns with NaN become strings or floats.
- **Proposed change:** one `combine(rows, fields: Mapping[str, Converter])` in `_values` (see LOAD-4). Compare after conversion, using `same`. For severity, compare `_severity(raw)` (and raw only when both fail to parse).
- **API/behavior:** behavior fix. Previously unresolved records may now resolve.
- **Effort:** S once LOAD-4 exists. The `_severity_differs` patch alone is XS.

### LOAD-3: Unparseable values are silently nulled; refresh erases stored values with no issue **(probed)**
- **Location:** `loader.py:1428-1431` (converter exceptions swallowed), `loader.py:1805-1817` (`_number` returns None for non-numeric input), `loader.py:1820` (`_birth_year_value`), `procedures_pathology.py:138-151` (`_severity`), `_optional_bool`.
- **Evidence:** an exam loaded with `age_at_study_anon=55, total_L_find=2`, then refreshed with `"fifty"`/`"two"`, ends with `patient_age=None, total_left_findings=None` and **zero issues**. Body measurements (`body_measurement_numeric_parse`), images (`image_numeric_parse`) and histories (`invalid_history_time_component`) *do* report the same situation. So the policy exists, but only some adapters implement it.
- **Category:** UX / duplication. **Severity: high** for data-quality transparency.
- **Proposed change:** converters return a sentinel (or raise a `_ParseError`). The shared combine step emits one `value_parse` issue (WARNING, with `grain`, `key`, `field`, `value`). Under refresh the field then becomes unknown, which is what happens today, but now it is reported. Retire the per-adapter `*_numeric_parse` codes in favor of that one code, keeping the old codes as aliases for a release if consumers filter on them.
- **API/behavior:** new issues only. The graph result does not change.
- **Effort:** S–M.

### LOAD-4: Three parallel row-reconciliation engines and duplicated helpers
- **Location:**
  - loader: `_group_rows` 1367, `_combine_fields` 1404, `_updates_for_mode` 1454, `_current` 1468, `_id_at` 1795, `_ensure_patient`/`_ensure_exam` 1308/1315, `_claim_exam_from_rows` 1322
  - clinical: `_combine` 623, `_for_mode` 663, `_current` 669, `_id_at` 487, `_exam` 573, `_claim` 579 (a third `ensure_patient` inline at 584)
  - imaging: inline combine 44-53, `_distinct` 319, inline ensure exam/patient 76-81, `_mapped`/`_supplied` 306-316
  - histories: `_apply_history_snapshot` per-field candidate loop, `loader.py:1251-1264`
- **Evidence:** the same "absent vs null vs populated, refresh vs merge, conflict→unknown" rule is coded about 5 times. The copies differ in conversion, equality, issue code (`conflicting_{grain}_{field}` vs `conflicting_clinical_values` vs `conflicting_image_values` vs `conflicting_history_field`), issue severity, and whether `key`/`grain` are in the context. `load_clinical` even re-validates `mode` (`clinical.py:128`) after `load_embed` already did. The benchmark note (`benchmarks/label-pipeline-loading.md`, "Field reconciliation (`_combine_fields`) was called 11,700 times") shows this layer is also the hot path, so one tuned copy beats three.
- **Category:** duplication / organization. **Severity: high** (root cause of LOAD-2, LOAD-3 and LOAD-6).
- **Proposed change:** move to `_values.py` (or a new private `_reconcile.py`):
  - `id_at(row, column)`
  - `supplied(row, column)`
  - `combine(rows, columns, converters, *, grain, key, issues) -> Combined(values, conflicts)`
  - `for_mode(combined, mode)`
  - `reconcile_merge` (already there)
  - `ensure_patient` / `ensure_exam`
  - `claim(...)`

  Make `mode` a small enum or bool internally and validate it once.
- **API/behavior:** private only. Issue *codes* converge: map the old codes for one release (see LOAD-6).
- **Effort:** M (1–2 days; `tests/loading` is behavior-level and should carry it).

### LOAD-5: `source_keys` provenance stops at the core grains **(probed)**
- **Location:** `clinical.py:170,186,195` (`normalize_procedure(row, columns)` called without `source`, issues discarded with `_`). `load_clinical`/`load_imaging` receive `item.mapping` only (`loader.py:395-414`), so `_InputRow.source` is dropped. `imaging._issue` sets no source (`imaging.py:381`).
- **Evidence:** with `source_keys={"procedures": "rid", ...}`, `finding.source` is set but `procedure.sources == ()`. `incomplete_procedure_identity` and `image_numeric_parse` issues have `source=None`. The `load_embed` docstring says source keys "diagnose rows", and for half the tables they cannot.
- **Category:** UX. **Severity: med-high.** This is precisely the diagnostic a researcher needs when a clinical row goes unresolved.
- **Proposed change:** pass `_InputRow` (or `(mapping, source)`) into the clinical and imaging adapters. Thread `source` into `normalize_procedure`/`normalize_pathology` (the parameter already exists) and onto every issue.
- **API/behavior:** additive (more populated `source` fields).
- **Effort:** S–M.

### LOAD-6: Issue severity and code vocabulary are accidental and undocumented **(probed)**
- **Location:** `core/source.py:292` (`Issue.severity` defaults to `ERROR`). Most constructors in `clinical.py`, `imaging.py` and `loader.py:446,458,523,530,1259,1271` pass no severity. Dynamic codes appear at `loader.py:1381,1442`, `_values.py:155` and `histories.py:269,279`.
- **Evidence:**
  - `rows_outside_graph` is documented as INFO, "one issue per table" (`load_embed` docstring and `docs/api.md`). For sentinel-accession rows it is emitted **per row at ERROR** (`loader.py:446`), alongside the correct INFO one from `outside_graph_issue`.
  - `source_patient_path_mismatch`, `invalid_accession`, `ambiguous_pathology_identity`, `missing_finding_identity` and `unkeyed_merge_requires_identity` are all ERROR even though the load handled them as documented.
  - Codes such as `conflicting_exam_density`, `missing_patient_identity` and `unknown_medication_history_code` are produced by f-strings, so there is no finite list to filter on. No document lists issue codes. `grep "issue code" docs/` finds nothing.
  - Context keys vary: `identity` vs `key` vs `accession_number` vs `accession`; `grain` present only sometimes.
- **Category:** UX. **Severity: med-high.** `report.issues` is the main feedback channel. Filtering `severity is ERROR` currently mixes "row lost" with "expected sentinel handling".
- **Proposed change:**
  1. Create a private `_issues.py` registry: `code → (severity, message, required context keys)` plus a helper `emit(issues, code, **context)`, with a test asserting every emitted code is registered.
  2. Use fixed codes with `grain`/`field` in the context (`conflicting_value`, `missing_identity`, `unknown_code`). Emit the legacy f-string codes for one minor version, or document them as deprecated.
  3. Fix the per-row ERROR `rows_outside_graph` by counting into the existing per-table issue.
  4. Generate an "Issue codes" table in `docs/api.md` from the registry (the `tools/` pattern used for vocabulary).
- **API/behavior:** code and severity values are observable. CONTRIBUTING forbids tests asserting message text but not codes, so treat this as a minor-version change with a mapping table. Fix (3) now as a bug.
- **Effort:** M.

### LOAD-7: `loader.py` mixes orchestration with five grain adapters; private helpers leak across modules
- **Location:**
  - `loader.py:731-1306`: patients, body measures, exams, findings, splits and histories.
  - Function-level imports at `loader.py:392-393,429,695` pull **private** `_invalid_accession_clinical_records` from `clinical` and `_parse_embed_path` from `imaging`. No import cycle exists (`clinical`/`imaging` never import `loader`), so these lazy imports are only indirection.
  - `_CREATED_PARENTS` (`loader.py:642`), the 13-table tuple at 324-338 and `_resolve_source_keys` at 545-559 restate `DEFAULT_COLUMNS` keys three times.
- **Evidence:** module boundaries are "whatever existed first" rather than following table or grain boundaries. Findings (the most complex grain: ~400 lines including splits, anatomy and descriptors) live in the orchestrator, while procedures live in `clinical.py`. `FINDING_DESCRIPTORS` is a public-looking constant inside `loader.py` that `core/tabular.py` re-derives independently (`tabular.py:57`).
- **Category:** organization. **Severity: med.**
- **Proposed change:** see §4. Define one `TABLES` tuple (derived from `DEFAULT_COLUMNS` plus per-table metadata: `creates_parents`, `grain`) and use it for materialization, `source_keys` validation and the `parents` filter.
- **API/behavior:** none (`load_embed` stays in `loader.py` or re-exported).
- **Effort:** M (mechanical moves after LOAD-4).

### LOAD-8: Unresolved-record bookkeeping is written by hand in three shapes, mirrored into private entity state
- **Location:** `loader.py:460-487` (invalid accessions), `loader.py:525-538` (unkeyed findings), `clinical.py:329-362` (`_store_unresolved`). The loader writes `patient._invalid_accessions`, `exam._unkeyed_findings`, `patient._set_unresolved_clinical`, and `graph.update(exam, _claim_sources=...)` (`loader.py:1364`), and reads `patient._history_anchor` (`loader.py:1215`).
- **Evidence:** `graph.unresolved_records` is a public `dict` whose entries have three shapes:
  - `{"record","reason","kind"}`
  - `{"payload","attachment","reason","record"}`
  - addresses that are 3- or 4-tuples (`clinical.py:69-70`).

  Each write must be paired by hand with a write to entity private state. `core/tabular.py:309,405,414` then reads these shapes back with `entry.get(...)` fallbacks. The refresh/merge replacement logic is restated per site; merge handling differs (invalid-accession merge appends; clinical merge skips).
- **Category:** organization / coupling to core internals. **Severity: med.** This is the main source of brittleness for future fixes like `1b8282a` and `dc60e59`.
- **Proposed change:** add one graph-level API, `graph._replace_unresolved(address, records, *, mode, patients=...)` (or a small `UnresolvedStore`), that owns the entry shape, the patient/exam mirrors and the refresh/merge rule. Adapters only build typed records. Coordinate with the graph-core reviewer (see §5).
- **API/behavior:** keep the `unresolved_records` view and its shape for one release.
- **Effort:** M.

### LOAD-9: The finding adapter encodes field dependencies with two lookup tables and a hand-rolled merge loop
- **Location:** `loader.py:1096-1141` (`updates`, `dependencies`, `managed_updates`, the interpretation in-place loop) and `loader.py:1771-1783` (`_finding_field`).
- **Evidence:** deciding which finding attributes a snapshot "manages" goes through `dependencies.get(name, (_finding_field(name),))`. Both tables map derived attributes to source semantics, partly overlapping (`normalization_evidence` appears in both). Line 1119 re-implements `_updates_for_mode`. `_effective_side` (1503) and `_anatomy_inputs` (1481) each re-implement the refresh/merge rule for one component. Each is correct, but the next contributor must understand four places to add one field.
- **Category:** overengineering / organization. **Severity: med.**
- **Proposed change:** use one declarative `FINDING_FIELDS` spec: `name → (source semantics, converter, derive fn)`. Run the generic combine + `for_mode` once over source semantics, then derive composite attributes (interpretation, anatomy) from the post-mode values. That removes `_finding_field`, `dependencies`, `_effective_side` and `_anatomy_inputs` as separate rule copies.
- **API/behavior:** none intended. `test_grouping_and_refresh.py`/`test_embed_semantics.py` cover it.
- **Effort:** M.

### LOAD-10: Speculative or dead generality in the normalizer modules
- **Locations and evidence:**
  - `histories.py:327-367`: `_number(..., minimum, maximum, integer)`. The docstring says the bounds "remain in the private signature for callers from the pre-validation adapter" and are unused.
  - `histories.py:415` `_record_id(explicit)` plus `loader.py:1184`: the record ID is read twice through two paths.
  - `procedures_pathology.py`: `source=` and the returned `Issue` tuple are never used (`clinical.py:170,195` discard them). The real incomplete-identity issue is emitted separately in `_Snapshot.keep_unresolved`, with a different context.
  - `magview.py:27-104`: `MagViewSourceEvidence`/`MagViewNormalizationWarning`/`MagViewLocationNormalization` are copied field-by-field into `FindingNormalizationEvidence`/`Warning` (`loader.py:1557-1587`). Warnings are stored on the finding **and** re-emitted as issues.
  - `normalize_magview_location(clock_code=...)` is never passed by the loader (`loader.py:1551`) and is exercised only in `tests/loading/test_magview_location.py`.
  - `_load_history` re-checks `isinstance(observation, observation_type)` against the type its own normalizer returns (`loader.py:1187`).
  - `_set_history_values` rewrites all three history kinds for every kind loaded (`loader.py:1302`).
  - `columns.py:235-241`: the registry map carries pathology-shaped slots (`diagnosis`, `result_category`, `malignant`, `severity`, `report_documented_date`, `descriptor_1..10`), all `None` by default. They are only generic payload names that users may bind (`test_clinical_associations.py:197`), but they read as if registry rows were pathology.
- **Category:** overengineering. **Severity: low-med** (each small; together they inflate the reading surface by about 300 lines).
- **Proposed change:**
  - Delete the unused parameters.
  - Have `normalize_procedure` return `Procedure | None` (or keep the tuple but actually use its issues as the single emission site).
  - Have `normalize_magview_location` return `Finding*` types directly or a neutral evidence type defined once.
  - Decide whether `magview`, `histories` and `procedures_pathology` normalizers are supported specialist API. They are undocumented in `docs/api.md` but carry `__all__` and NumPy docstrings. If they are not supported, prefix the modules with `_`.
  - Replace the registry pathology slots with a documented "extra payload" binding (`columns={"registry": {"payload.<name>": "COL"}}`), or at least rename them.
- **API/behavior:** `normalize_*` and `magview` dataclasses are importable today, so deprecate before removing. The registry slot rename needs an alias.
- **Effort:** S each.

### LOAD-11: `columns` overrides for MagView silently re-use the narrow tables' maps
- **Location:** `columns.py:243-251` (`magview` has 5 fields). `loader.py:722` and `clinical.py:136,139,151` project MagView rows through `columns["patients"|"exams"|"findings"|"procedures"|"pathology"]`.
- **Evidence:** suppose a researcher whose narrow findings extract names the side column `finding_side` passes `columns={"findings": {"laterality": "finding_side"}}`. That also rebinds the MagView side column. There is no way to bind MagView and narrow tables differently in one call. `columns={"magview": {"side": ...}}` raises `Unknown magview semantic column`, which is the opposite of the intuition that "supported table names are the input table names" (docstring) creates.
- **Category:** UX. **Severity: med** (the default EMBED names coincide, so it bites only custom extracts, but then silently).
- **Proposed change:** document the inheritance explicitly in the `columns` parameter docs and `docs/user-guide.md`. Optionally let `columns["magview"]` accept `"<grain>.<field>"` overrides layered over the grain maps. That is additive.
- **API/behavior:** docs now; additive option later.
- **Effort:** XS (docs) / S (option).

### LOAD-12: Sentinel-accession rows of *every* table are diverted, including images **(probed)**
- **Location:** `loader.py:432-459`.
- **Evidence:** `load_embed(images=[{..., "acc_anon": "999", "anon_dicom_path": ".../I1.dcm"}])` registers **no image**, only an `InvalidAccessionRecord`. Images have SOP identity independent of the accession, and the contract text says sentinel rows "never create exams or clinical entities", which does not obviously cover images or ROIs. History rows with `acc_anon == "999"` are likewise diverted wholesale, even though for histories the accession is only context (`_CREATED_PARENTS` treats it as such).
- **Category:** UX / behavior question. **Severity: med.** Confirm the intent with the domain owner.
- **Proposed change:** apply the sentinel rule only to tables where accession is part of identity (exams, findings, procedures, pathology, magview). For images and histories, null the accession context and report. If wholesale diversion is intended, state it in the `invalid_accessions` docs.
- **API/behavior:** behavior change if adopted. Minor version.
- **Effort:** S.

### LOAD-13: `load_embed` signature and docstring UX
- **Location:** `loader.py:103-295`.
- **Evidence:**
  - **Type hints.** Table parameters are typed `Optional[_TableInput]`, a *private* alias from `core/tables.py`, so editor hovers show an underscore name. This touches the AGENTS.md requirement for "precise public types".
  - **Docstring.** It is about 170 lines. The `findings` entry spends 12 lines on split-finding edge cases, and `registry` and `invalid_accessions` read as contract text. That material belongs in `docs/contract.md`, which already repeats it nearly verbatim.
  - **Options.** The 18 keyword arguments are each defensible:
    - `mode` and `parents` are used by real journeys (refresh/merge, subset loading).
    - `invalid_accessions` is data policy.
    - `source_scope` is the weakest. It only labels `SourceRef` and `LoadReport.source_scope`, and does **not** change an existing graph's scope. It is redundant with `DatasetGraph(source_scope=...)`.
  - **Report.** `LoadReport` is minimal (`graph`, `issues`, `source_scope`). It has no per-table row counts, no "loaded/skipped/unresolved" summary, and no `issues_by_code()` helper. Researchers must post-process a flat tuple whose codes are not enumerable (LOAD-6). `graph.load_issues` accumulates across calls with equality de-duplication (`loader.py:419-420`), so it grows without bound in streaming use.
- **Category:** UX. **Severity: med.**
- **Proposed change:**
  - Export a public `TableInput` alias, either from `core.tables` or `embed_data_graph`.
  - Cut the docstring to semantics per parameter plus links (`See docs/contract.md §Loading`).
  - Add `LoadReport.counts: Mapping[str, TableCounts]` (rows read / loaded / skipped / unresolved) and a `summary()` or `issue_counts()` convenience. This is additive.
  - Deprecate `source_scope` on `load_embed` in favour of the graph's scope, or keep it and document it as label-only.
  - Document `load_issues` growth or cap it.
- **API/behavior:** additive, except the optional `source_scope` deprecation.
- **Effort:** S–M.

### LOAD-14 (low): Miscellaneous loader nits worth folding into the refactor
- `loader.py:763,784,902,1048` sort groups by `repr`. This is deterministic but does string formatting per key, and the benchmark doc already called out `repr` sorting as a cost. Sorting by the tuple key directly suffices where keys are strings.
- `load_imaging` types `graph: Any` (`imaging.py:21`). `clinical._Snapshot` is fine but private-dataclass state could hold the shared invocation context (`graph`, `mode`, `issues`, `claims`, `columns`, `scope`) for *all* adapters, replacing the 6–8 positional parameters threaded through every loader function.

## 4. Proposed target structure

Keep the public imports stable: `embed_data_graph.load_embed`, `LoadReport`,
`sources.embed.columns`, `sources.embed.vocabulary`, plus anything else
decided to stay supported in LOAD-10.

```text
sources/embed/
  __init__.py          # load_embed, LoadReport (unchanged)
  loader.py            # load_embed, LoadReport, _Context; orchestration only (~300 lines):
                       #   validate → materialize → sentinel/parents filters → adapters → claims → report
  columns.py           # DEFAULT_COLUMNS, resolve_columns, TABLES metadata (grain, creates_parents)
  vocabulary.py        # generated (unchanged)
  _values.py           # missing rule, scalar/cell/text/code/identifier, typed converters incl. date
  _reconcile.py        # group_rows, combine (convert→compare→conflict), for_mode, reconcile_merge,
                       #   ensure_patient/exam, claims
  _issues.py           # code registry (severity, context schema), emit(); source of the docs table
  _unresolved.py       # build typed unresolved records; single call into graph's unresolved API
  _scope.py            # invalid-accession diversion + parents="existing" filter (pre-adapter row filters)
  patients.py          # patient attributes, body measurements, histories (+ history normalizers)
  findings.py          # exam + finding adapters, split findings, anatomy, descriptors, FINDING_DESCRIPTORS
  clinical.py          # procedures, pathology, registry, associations (normalizers folded in)
  imaging.py           # images + ROIs
  magview.py           # location-code parsing only, returning Finding* evidence types
```

Sequencing that preserves behavior at each step:
1. Fix LOAD-1, LOAD-2 and the per-row `rows_outside_graph` from LOAD-6, each with a regression test.
2. Extract `_reconcile.py` and `_issues.py` (LOAD-4, LOAD-6) and switch the adapters over one at a time.
3. Thread `_InputRow`/source through the clinical and imaging adapters (LOAD-5).
4. Move the grain adapters out of `loader.py` (LOAD-7), then simplify findings (LOAD-9).
5. Unresolved store with the graph-core owner (LOAD-8).
6. API polish: `TableInput`, docstring trim, `LoadReport` counts, LOAD-10/11/12 decisions with CHANGELOG entries.

## 5. Cross-area notes for other reviewers

- **Graph core (`core/graph.py`, `entity.py`):**
  - `unresolved_records` is a public untyped `dict` written directly by two adapter modules in three entry shapes, and read by `core/tabular.py` with `.get()` fallbacks. The loader also writes entity private state (`Patient._invalid_accessions`, `Exam._unkeyed_findings`, `Exam._claim_sources` via `graph.update`, `Patient._set_unresolved_clinical`) and reads `Patient._history_anchor`. A typed graph-owned unresolved API (LOAD-8) would remove most of this coupling.
  - `Issue.severity` defaulting to `ERROR` (`core/source.py:292`) is what makes adapter diagnostics look fatal. Consider making severity required.
- **Domain model:**
  - `ProcedureIdentity.performed_date: str` and `Exam.exam_date: Optional[str]` are untyped text, while patient-attribute contexts use `datetime.date` (LOAD-1). Whatever is decided about date typing should be decided once for the whole model.
  - `FindingNormalizationEvidence`/`Warning` duplicate `magview.MagView*` dataclasses.
- **Tabular projection:**
  - `core/tabular.py:57` re-derives the finding descriptor list instead of importing `FINDING_DESCRIPTORS`.
  - It also parses unresolved-record entry dicts whose shape the loader owns (`tabular.py:309,405,414`).
- **Repo periphery / docs:**
  - No document lists issue codes (LOAD-6).
  - `docs/contract.md`, `docs/api.md` and the `load_embed` docstring restate the same loading rules three times. Pick `contract.md` as canonical and link to it.
  - `tests/loading/test_clinical_associations.py` imports `resolve_columns` to build overrides. That is fine (documented module), but no test pins the MagView→grain column inheritance (LOAD-11).
- **User journey:** `LoadReport` gives no "what happened" summary (LOAD-13). The first thing a researcher does after a load is count issues by code, and that currently requires knowing the f-string code patterns.
