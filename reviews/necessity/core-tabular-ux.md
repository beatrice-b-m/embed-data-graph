# Necessity pass: graph core, tabular projection and researcher UX

Read-only review on `docs/library-review` (code at `0b2a84f`), 2026-11-24.
Scope: CORE-1–13, TAB-1–11, UX-1–15, D1, D4, D6, CORE2-9, and the Phase 0, 1
and 3 steps whose subject is the graph, tables, validation, selection,
partition, pickle/`to_dict` or UX.

## How the evidence was gathered

**Real consumers, checked in their code rather than taken from the reviews:**

- **embed-label-pipeline (ELP).** Only worktree checkouts exist locally, under
  `embed-label-pipeline/.claude/worktrees/finding-descriptors-5cdc46`, at
  `ae6d2b9`.
  - It calls `load_embed(...)` once, then `{name: report.graph.table(name) for name in views}`
    over 17 names (`inputs.py:147-155`, `definitions/inputs.yaml:28-45`). It
    never calls `select`, `partition`, `validate`, pickle, `to_dict`, entity
    navigation or any mutation verb.
  - It **does** depend on:
    - the `issues` table: `code == "conflicting_clinical_values"`, the
      `kind`/`field` columns, tagged-JSON `context` decoded with `json.loads`,
      and `entity_key` (`steps/pathology_events.py:37, 221-243`);
    - `unresolved.record_key` joined to that (`:107-121`);
    - its own three-way pathology→procedure→finding→exam join over link
      tables (`:158-183`);
    - the private `embed_data_graph.sources.embed.columns.resolve_columns`
      (8 sites).
- **embed-roi-curation** (`minimal-refactor`).
  - Graph calls: `load_embed`; `graph.images`; `source_image` and
    `image_at_path` (`loading.py:298-301`); `partition(level="image", key=<bool>)`
    then `.get(True, DatasetGraph())` (`persistence.py:176`,
    `translation/pipeline.py:52`); `register(deepcopy(image))`;
    `replace_rois`.
  - Entity calls: `roi.update(<declared fields>)` and `image.update(metadata=…)`;
    `json.dumps(roi.to_dict())`.
  - It never uses `records`/`table`/`tables`, `select`, `validate`, graph
    pickling, `attach`/`add_exam`/claims, `children`/`parents`, or `y_max`/`x_max`.

**Probes**, run with `uv run --frozen python` on synthetic rows, on current code:

- `validate(graph)` returns `valid=True` when `validate(exam)` returns `False`.
  UX-2 is confirmed.
- `pickle.dumps(graph)` and `deepcopy(graph)` fail with
  `cannot pickle 'mappingproxy'` whenever the graph has a load issue.
- With no load issue, an unpickled graph's `exam.rekey(...)` raises `KeyError`
  from `_plan`, because the indexes are keyed by `id()`. UX-8b is confirmed.
- `partition` with issues and `deepcopy(image)` both **work**. Curation's
  paths are unaffected.
- `json.dumps(patient.to_dict())` fails on `date`. UX-8a is confirmed.
- The loader never calls `attach(patient, exam)` or `add_exam`. Its only
  ownership call is `set_patient_claims` (`loader.py:1363`).
- `partition_by_validation` still builds `DatasetGraph()` without
  `source_scope` (`graph.py:1167`).

## 1. Summary

Verdicts for the 43 numbered items (CORE 13, TAB 11, UX 15, D1, D4, D6,
CORE2-9):

| Verdict | Count | Items |
|---|---|---|
| keep | 8 | CORE-12, TAB-1, TAB-8, TAB-11, UX-2, UX-9, UX-14, D4 |
| keep, reduced | 20 | CORE-2, -3, -4, -6, -7; TAB-3, -6, -9, -10; UX-1, -3, -4, -5, -6, -7, -8, -11; D1, D6, CORE2-9 |
| drop | 6 | CORE-1, CORE-5, CORE-9, CORE-11, CORE-13, UX-10 |
| superseded | 9 | CORE-8, CORE-10, TAB-2, TAB-4, TAB-5, TAB-7, UX-12, UX-13, UX-15 |
| move | 0 numbered items. Three coordination items go to ELP and curation (§3) | |

**Biggest cuts:**

1. **The graph-internals restructuring (Phase 2 step 1) shrinks to one
   commit.** CORE-13 (`_GraphIndex`), CORE-1 (group-key hook), CORE-9
   (protocol hooks), CORE-11 (module move) and CORE-8 (`_Diagnostics`
   component) solve no researcher or integrity problem.
   - Neither consumer touches any of it.
   - `tests/loading/test_registry_tumors.py` already pins the registry
     semantics that CORE-1 would re-house.
   - What remains:
     - CORE-2: delete the O(graph) `_patient_scope` scan;
     - CORE-7: Selection stops faking a graph;
     - TAB-3: issues carry an explicit subject.
2. **Projection-time date diagnostics go, and TAB-6 and UX-3c go with them.**
   - The root cause of the `project()` monolith (TAB-6) is that `issues`
     is not a pure projection: `missing_date`/`invalid_date` are found while
     normalizing cells (`tabular.py:361`).
   - Under D2 and Q4, dates parse **at load** and a failure emits
     `value_parse` (Phase 0 step 6, CORE2-4/7). Sparse attributes make
     "missing" normal rather than an issue.
   - So the projection diagnostics become redundant. That deletes the
     coupling TAB-6 wanted to refactor around, and UX-3c's severity
     re-tuning.
   - ELP does not read those codes. It reads only
     `conflicting_clinical_values`.
3. **Selection stays a projection scope.** UX-10 (composable `Selection`,
   `to_graph`, set ops) and the `_GraphIndex.from_members` snapshot are
   dropped. No consumer uses `Selection`. Curation, the only one that
   materializes subsets, uses `partition`.
4. **UX-6 shrinks to at most one table.**
   - The derived image columns come free from CORE2-9 (grain schemas
     generated from views).
   - History tables and structural parent columns have no consumer.
   - The one remaining candidate, a resolved `exam_pathology` table,
     duplicates a join ELP already owns. That is a maintainer call.
5. **Curation verbs.** CORE-3, CORE-4 and UX-12 reduce to "one path, fewer
   names". No consumer and no loader path uses `attach(patient, exam)`,
   `add_exam` or `claim_patient`.

**New risks this pass found, not in the plan:**

- **ELP breakers, all silent.** Three planned changes break ELP without any
  error.
  - **CORE2-5** renames `conflicting_clinical_values` → `conflicting_value`.
    ELP filters on the old code (`pathology_events.py:37, 229`), and after
    the rename the filter matches nothing.
  - **TAB-3 and LOAD-6** change the issue `kind`, `field` or `context`
    shape. ELP reads all three.
  - **D4** changes `record_key` and `issues.entity_key` together. That is
    safe only if both stay consistent, which D4 specifies.
- **The private `sources.embed.columns.resolve_columns` is imported by both
  consumers:** ELP at 8 sites; curation at `loading.py:10` and
  `annotation/selection.py:12`. CORE2-3 replaces `DEFAULT_COLUMNS` with
  `COLUMN_MAP`, so a public replacement or a migration row is needed.

## 2. Item table

Abbreviations: **ELP** = label pipeline; **cur** = embed-roi-curation.
"Dependency impact" lists what changes elsewhere in the plan if the verdict is
taken.

### Graph core

| ID | What it proposes | Verdict | Reason (evidence) | Dependency impact |
|---|---|---|---|---|
| CORE-1 | One "group key" hook for registry group pointers (8 sites) | **drop** | Pure re-housing. The behavior is correct and pinned by `test_registry_tumors.py` (172 lines). The justification ("any new grouped identity would add branches") is speculative. `ImageStack` (CORE2-13) is a separate entity with membership references, not a group-pointer key. Revisit only if a second grouped identity appears. | Phase 2.1 loses a step. The tabular site (`tabular.py:391-396`) stays, so CORE2-9's generated projection must keep the registry special case. |
| CORE-2 | Delete the full-scan `_patient_scope`; use the incremental `_scoped`/`_claimants` | **keep, reduced** | Real duplication plus an O(graph) scan on every patient `pop`/partition. Smallest version: `_members` reads the incremental indexes ordered by `KINDS`, so registration order is preserved, and `_patient_scope` and the `scope` threading go. Skip the `Patient` accessor rewrite: `patients.py` reading `_scoped_to` within the package is fine. | Needs the Phase S golden for `pop`/`partition` order. It no longer depends on CORE-9 or CORE-13. |
| CORE-3 | `attach(patient, exam)` and `add_exam` set different ownership (verified) | **keep, reduced** | The inconsistency is real (probe), but only hand construction reaches it. The loader uses neither (`grep`: only `set_patient_claims`), and neither consumer calls them. Implement D1 by making `Patient.add_exam` call `attach`, with D1's claim semantics. Skip the generic `_attach_to` hook: one `isinstance` branch in `attach` is smaller. | D1 migration rows stand. UX-12 folds in here. |
| CORE-4 | Move five Exam verbs from the graph onto `Exam`; remove the graph methods | **keep, reduced** | Organizational. No consumer calls these verbs; the loader calls three of them internally (`clinical.py:479-481`, `loader.py:1363`). Moving them creates five migration rows for no user. Smallest version: remove `claim_patient` (a one-line duplicate of `set_patient_claims(merge=True)`) and list the rest in `docs/api.md`. | The CHANGELOG loses four rows. Its Phase 3 doc edits shrink to the api.md list. |
| CORE-5 | Make `graph.rekey` delegate to `entity.rekey` (duplicated validation) | **drop** | Two copies of one key-field check, with an identical message and no drift. Not a researcher or integrity problem. If touched anyway, it is a one-line delegation inside another commit, not a roadmap item. | None. |
| CORE-6 | Type `get`/`children`/`parents` with `Level`; consistent unknown-kind error | **keep, reduced** | AGENTS.md mandates statically discoverable signatures, and `get("exams", …)` type-checks today. Smallest version: annotate `kind: Level`, drop the `str -> Any` overload, and have `get` raise `ValueError` listing the levels (shared with UX-5). Skip the 16 `children`/`parents` overloads: neither consumer calls them, and the return stays `Tuple[MutableEntity, ...]`. | Phase 1 ◆ row for `get` is unchanged. |
| CORE-7 | `Selection._projection` fakes a half-indexed graph; `children()` there returns `()` | **keep, reduced** | Latent only: projection never traverses that object today. It still matters because CORE2-9 rewrites projection, and the fake graph leaves entities' `_graph` correct only by accident. Smallest version: `project(graph, names, members=…)` filters the **source** graph's rows to the member set (option (a) in graph-core.md), plus one shared private `_issues_for(graph, keys)` used by `_copy` and `Selection`. No `_GraphIndex.from_members`. | Absorbs TAB-4 and CORE-8. Drops the dependency on CORE-13. The §2 "CORE-7 + TAB-4 + UX-10" reconciliation becomes a single commit. |
| CORE-8 | Private `_Diagnostics` component indexed by subject, with `subset()` | **superseded by TAB-3 + CORE-7** | Once issues carry `subject` (TAB-3), filtering is one comprehension. Partitions have few groups in practice: cur uses 2 (a boolean key), and train/test is 2–3. So an index buys nothing measured. The unresolved half is LOAD-8, out of this scope. | Phase 2.2 shrinks to CORE-11-free TAB-3. |
| CORE-9 | Declare every entity↔graph hook; drop `isinstance(Exam)` from the indexer | **drop** | Contributor documentation for private hooks, with no failure mode. The one useful line, declaring `_source_aliases` with a `()` default on `MutableEntity`, can ride along with CORE-2. | CORE-2 no longer waits on it. |
| CORE-10 | Move validation rules from `core/validation.py` next to their types | **superseded by CORE2-4/7** | Under Q4, each parsed view is declared once in the parser registry. Plausibility ranges (dates, ages, clock hour) belong in those declarations, which also fixes the `"hour"` rule applied to any attribute of that name. A separate relocation now would be redone by CORE2-7. Neither consumer calls `validate`. | Keep the Phase S `validate`-codes golden. UX-2 stands on its own. |
| CORE-11 | Move `Issue`/`IssueSeverity`/`UnresolvedReference` to `core/diagnostics.py` | **drop** | Discoverability is solved by D8's root export of `IssueSeverity` (`Issue` is already root-exported). The module move only adds migration rows. Fix the stale "new loading surface" docstring in place. | Phase 2.2's first step disappears. |
| CORE-12 | `partition_by_validation` drops `source_scope` on an empty side (verified, `graph.py:1167`) | **keep** | Real, XS, integrity (a wrong `SourceRef` scope on later loads). Note that cur has the **same pattern** in its own code (`persistence.py:176`, `pipeline.py:52`: `.get(True, DatasetGraph())`), which is fixable only there (§3). | None. |
| CORE-13 | Split `DatasetGraph` into `_GraphIndex`/`_moves`/`_diagnostics`/`_registry` (~1200→550 lines) | **drop** | Maintainability only, with "API and behavior impact: none". The Q4 redesign changes entities and the loader, not the graph index, so this is churn on a stable core during the largest rewrite. The only concrete defects (CORE-2, CORE-7, CORE-12) have smaller fixes above. | Phase 2.1 becomes CORE-2 only. CORE-7 no longer needs `_GraphIndex`. |

### Tabular projection

| ID | What it proposes | Verdict | Reason (evidence) | Dependency impact |
|---|---|---|---|---|
| TAB-1 | `tables(names=None)` builds one snapshot of the requested tables | **keep** | ELP does exactly the per-table loop (`inputs.py:155`, 17 names). Batching measured 13.22 → 6.03 s at 96k rows (pre-patch), and 16–19% warm after it. The plumbing exists (`project(graph, requested)`). XS. | ELP switches one line. Also gives CORE2-9's "`source_values` only when named" its API. |
| TAB-2 | Move `core/tables.py` to `sources/`; delete dead index parameters; privatize `TableIssue` | **superseded by CORE2-12** | It is input normalization, and CORE2-12 (`SourceTable`, `release=`) and CORE2-6 rewrite that input path. Delete the dead `index_values`/`range_index`/`index_unique` (and `list(index)`) inside that rewrite. Doing the move first adds a migration row for code about to be replaced. | Phase 2.6 loses its first step. `tests/model/test_source_keys.py` updates once. |
| TAB-3 | Explicit `Issue.subject` stamped by the loader, not inferred by parsing codes | **keep, reduced** | Real coupling: core partition and selection call a projection-private heuristic that splits `issue.code` on `_`. CORE2-5 renames codes to `conflicting_value`, which **breaks** that inference. Smallest version: stamp the subject where the LOAD-6/CORE2-5 registry constructs issues. No long-term fallback inference. The `issues` table's `kind`/`entity_key` must stay identical, because ELP reads them. | Must land with or before CORE2-5. Needs the ELP coordination row (§3). |
| TAB-4 | One `_subgraph(copy=)` shared by `partition` and `Selection` | **superseded by CORE-7 (reduced)** | Same defect as CORE-7. The reduced CORE-7 removes the duplicate without a `copy=False` subgraph. | — |
| TAB-5 | Declarative column spec; generated docs | **superseded by CORE2-9** | Already recorded in core-model-redesign §12.2. | — |
| TAB-6 | Split `project()` into per-family builders over a `_Snapshot` | **keep, reduced** | The monolith exists because `issues` mixes load history with date diagnostics found during projection (`tabular.py:361`). Under D2 and Q4, dates parse at load and failures emit `value_parse`, so **delete the projection-time `missing_date`/`invalid_date`**. `issues` then becomes `graph.load_issues` rows, and the `wanted` threading collapses. Per-family builders then fall out of CORE2-9's generation without a separate refactor. | Removes UX-3c from Phase 3. CHANGELOG: two projection codes removed. ELP is unaffected (it does not read them). |
| TAB-7 | One date contract across entities, projection and validation | **superseded by D2** | Phase 0 steps 4–5 do exactly this. | — |
| TAB-8 | `TableName` Literal and `TABLE_NAMES` | **keep** | XS, mandated by AGENTS.md typing rules, and the only way to list tables without building all 20. CORE2-9's `source_values` and CORE2-13's `stacks` join the Literal when they land. | Shared with UX-5. |
| TAB-9 | Restructure `docs/tabular.md` (~600 → ~200 lines + generated reference) | **keep, reduced** | Real drift (`source_finding_number` and `record_id` missing from the lists). Smallest version: the generated column reference with a parity test (from CORE2-9), plus moving the loading prose to `contract.md`. Write the task-shaped guide once, under UX-7, not twice. | After CORE2-9. |
| TAB-10 | (a) `record_key` as a fixed digest; (b) per-kind unresolved tables | **keep, reduced: (a) only** | (a) is a measured problem: 5,068 characters per row, 126 of 128 MiB. It is decided as D4. (b) has no consumer: ELP reads `unresolved` by `kind`/`reason` (`inputs.py:69-74`). | (b) is removed from the plan. |
| TAB-11 | `[pandas]` extra (`pandas>=2.0`) and an explanatory `ImportError` | **keep** | XS, a real install gap (pandas is only in `dev`). | None. |

### Researcher UX

| ID | What it proposes | Verdict | Reason (evidence) | Dependency impact |
|---|---|---|---|---|
| UX-1 | Reprs on entities, `DatasetGraph`, `Selection` and `LoadReport`; `graph.summary()`; `report.issue_counts()` | **keep, reduced** | Notebook objects print as `<… object at 0x…>`. That is real, cheap and touches every journey. Cut `graph.summary()` (the repr carries the counts) and `issue_counts()` (a one-line `Counter`; put it in the UX-7 recipe). Reprs must not print `source_values` (Q4: ~170 columns per image) or secondary-space identifiers (Q7). | Constrains CORE2-2 and ID design: the repr shows keys only. |
| UX-2 | `validate(graph)` visits every registered entity | **keep** | Verified silent pass. XS–S, and it fixes an integrity-adjacent lie. | Phase 0 step 10 is unchanged. |
| UX-3 | Diagnostics map; `unused_columns`; missing-identity names the physical column; projection severities; code constants | **keep, reduced** | Keep the one-paragraph channel map (in UX-7) and missing-identity naming the physical column (XS; it tells a mapping error from bad data). `unused_columns` is **superseded by CORE2-6** (nothing is unused under Q4; `default_level_columns` replaces it). Severity re-tuning (UX-3c) is **moot** after TAB-6 removes projection diagnostics. Code constants belong to LOAD-6. | Phase 1 "UX-3 additive parts" shrinks to one bullet. Phase 3's UX-3c bullet goes. |
| UX-4 | Fail fast: `str`/`Path`/`Mapping` table input; `procedure(tuple)`; `Code.matches`; typo-safe `update` | **keep, reduced** | (a) and (b) are XS and turn silent wrong answers into errors. (c) `Code.matches("S")` is XS and stays; there is no `__eq__` warning (already decided). (d) is D6. Under CORE2-12 the `Mapping` check must not reject a `SourceTable`. | Phase 0 step 14 is unchanged. |
| UX-5 | "Valid choices" in name errors; reversed-`columns` detection; `hormone` error; `TABLE_NAMES` | **keep, reduced** | Listing valid choices is XS and real (unknown table, level and kind names). Reversed-mapping detection should be **designed into CORE2-3's new `columns=` / per-instance override validation** (identity-spaces O3/O4), not bolted onto today's resolver, which CORE2-3 replaces. `TABLE_NAMES` is TAB-8. | Hands one requirement to CORE2-3. |
| UX-6 | Resolved link tables; structural parent columns; derived image columns; history tables | **keep, reduced** (maintainer, 2026-11-24: add `exam_pathology`) | Derived image columns (`dbt_form`, `view_modification`, `recovered_*`) are **superseded by CORE2-9**: grain schemas are generated from views, so they appear as columns. History tables: **drop**; nobody reads them (ELP's 17 views exclude `values`). Structural parent columns (`findings.exam_date`): **drop**; ELP joins `exams` itself, and they invite co-location misuse (guardrail). Resolved `exam_pathology`: ELP **already owns** this three-way join (`pathology_events.py:158-183`). The maintainer chose to add it so ELP can drop that join. Document it as the one *resolved* link table, distinct from the supplied-only link tables. | Phase 2.6's UX-6 step shrinks to this one table. ELP then deletes its join. |
| UX-7 | Task index; diagnostics map; label recipe in both views; fix stale lists | **keep, reduced** | Docs debt is real (stale input lists; `get`, `image_at_path` and pickle undocumented). Smallest version: one task index in the user guide, the four-channel map, and stale-list fixes. The label recipe can link to ELP's approach instead of re-deriving it. | Merge with TAB-9 so the guide is written once. |
| UX-8 | (a) JSON-safe `to_dict`; (b) picklable graph with rebuilt indexes; (c) `from_dict` | **keep, reduced: (a), (b) minimal; drop (c)** | (a) Verified bug against a documented contract. CORE2-9's `to_dict(source=)` relies on it. (b) Verified: every real graph has issues, so pickle and deepcopy always fail, and an issue-free unpickled graph breaks on `rekey`. Neither consumer pickles a graph today (cur has its own persistence; ELP reuses `Inputs` in the kernel), but pickling is the obvious path for a 22-minute clinical load. Minimal fix: `Issue.context` picklable plus `__getstate__`/`__setstate__` that rebuild the `id()`-keyed indexes (deepcopy uses the same path). No deepcopy-specific code. Layout re-interning belongs in CORE2-2. (c) has no consumer. | Phase 0 steps 11–12 stand, smaller. Phase 1 docs keep the version-bound caveat. |
| UX-9 | `RegionOfInterest.y_stop`/`x_stop`; remove `y_max`/`x_max` | **keep** | A real off-by-one trap for pixel crops, and an API issue independent of ROI regeneration. Freeze-safe: cur uses `y_stop`/`x_stop`/`coordinates` and never `y_max`/`x_max` (grep). | Phase 1 add and Phase 3 removal are unchanged. |
| UX-10 | Composable `Selection` (`select`, `partition`, `to_graph`, `&`/`\|`) | **drop** | No consumer uses `Selection` (neither ELP nor cur). The only materializer (cur) uses `partition`. A filter predicate composes with `and`. It would also re-create the `copy=True/False` subgraph machinery that CORE-7 (reduced) avoids. Keep documenting `.objects`, `.level` and `.graph`. | Removes a Phase 3 ◆ item and the `to_graph` path from §2. |
| UX-11 | Upward navigation from `Pathology`/`Procedure`; `graph.require` | **keep, reduced** | `Pathology` has no upward accessors while every other kind does: real asymmetry, and the object-route label recipe needs it. Keep the resolved `procedures`/`findings`/`exams` properties (MODEL-8/9). Drop `graph.require`: `Optional` plus a check is idiomatic, and near-match suggestions over 1M keys are a cost. | — |
| UX-12 | One curation path per intent; cascaded-collision message names the user's entity | **superseded by CORE-3/CORE-4 (reduced)** | The path unification is CORE-3/D1 and CORE-4. The error-message tweak is XS and rides with CORE-3. | — |
| UX-13 | Typed `exam_day`/`performed_day`; `as_of` accepts ISO text | **superseded by D2 + CORE2-7** | D2 defines `*_day` properties via `parse_clinical_day`, and CORE2-7 materializes date views at load. Keep only "`as_of` accepts ISO text", which is XS and fits D2's Phase 0 rewiring. | Phase 2.7 bullet goes. |
| UX-14 | Widen `ProcedureIdentity.procedure_type` to `Union[Code, str]` | **keep** | XS; the annotation contradicts runtime and the loader. (The ROI keyword ordering is MODEL-15, out of scope.) | — |
| UX-15 | Decide unreached surface: landmarks, adapter internals, the visualization link | **superseded by D3/D7/D8** | Each part is decided elsewhere. | — |

### Decisions and the projection redesign

| ID | What it proposes | Verdict | Reason (evidence) | Dependency impact |
|---|---|---|---|---|
| D1 | `attach(patient, exam)` is a claim; `add_exam` routes through `attach`; `detach` removes the claim | **keep, reduced** | Maintainer-decided. Implement as CORE-3 (reduced). It affects only hand-built graphs (the loader uses `set_patient_claims`), so its three migration rows can be one "ownership verbs" row. | — |
| D4 | `record_key` as a fixed-length digest, shared by `unresolved`, `unresolved_values` and `issues.entity_key` | **keep** | Measured memory problem (TAB-10a). ELP joins `unresolved.record_key` with `issues.entity_key` (`pathology_events.py:107, 234`), so the "compute once, use in all three" constraint is load-bearing. Keep it exactly. | Add an ELP check to the verification recipe (§3). |
| D6 | `update()` with an unknown name warns in 0.4, then raises unless `allow_new=True` | **keep, reduced** | A real silent typo (UX-4d). Cur's `roi.update(source_frame_indices=…, frame_provenance=…, frame_derivation_method=…)` and `update(metadata=…)` all use declared fields (`rois.py:157-163`), so cur is safe. **Maintainer (2026-11-24): no warning stage; raise in 0.4.0**, consistent with the no-stub policy. The warn-then-raise wording came from the first-round synthesis, not from a maintainer choice. Implementation note: under Q4 the check must also reject **source column names**, because the store is loader-only (core-model-redesign §4.3); the message should point to `source_values`. | One Phase 3 commit. README §4 "the one staged change is D6" no longer holds. |
| CORE2-9 | Grain schemas generated from views + golden order test; the `source_values` long table; `source_columns=`; `to_dict(source=)`; `IMAGE_DICOM_KEYWORDS`/`dicom_attributes()` | **keep, reduced** | Generated schemas with a golden order test are the point: they replace TAB-5 and give UX-6's derived columns for free. Two cuts. First, **remove `IMAGE_DICOM_KEYWORDS`/`dicom_attributes()`**: Q-A6 dropped them, but §12.1 still lists them. Second, **ship one raw-projection path, not two.** The long `source_values` table (fixed schema, ~170 rows per image) and wide `source_columns=` (unstable schema) solve the same need, "see a column the library does not parse". Objects already expose `source_values` with provenance. Recommend `source_columns=` on grain tables, because researchers live in DataFrames and the wide form needs no pivot. Add the long table only if a consumer asks. `to_dict(source=)`: keep, since it is a flag on an existing path. | Shrinks CORE2-9 from M toward S. The §11 migration row for the `tables()` behavior goes if the long table is cut. Q1 in §4. |

### Roadmap steps (README §5) in scope

| Step | Verdict | Note |
|---|---|---|
| P0-5 rewire `tabular._date` to the shared parser | keep | Part of D2. After TAB-6 (reduced), projection only parses; it emits nothing. |
| P0-10 UX-2 | keep | — |
| P0-11 UX-8a | keep | — |
| P0-12 UX-8b | keep, reduced | Picklable `Issue` and index rebuild only (see UX-8). |
| P0-13 CORE-12 | keep | — |
| P0-14 UX-4a/b | keep | — |
| P1 UX-1 | keep, reduced | Reprs only. |
| P1 UX-5 + TAB-8 | keep, reduced | Valid-choice messages and `TableName`. The reversed-mapping check moves into CORE2-3. |
| P1 CORE-6 | keep, reduced | `Level` annotation plus `ValueError`. No `children`/`parents` overloads. |
| P1 TAB-1, TAB-11 | keep | — |
| P1 UX-9 add | keep | — |
| P1 MODEL-8/9 + UX-11 | keep, reduced | No `graph.require`. |
| P1 UX-14, UX-4c | keep | — |
| P1 UX-3 additive | keep, reduced | Missing-identity column name only. `unused_columns` → CORE2-6. |
| P1 D8 + REPO-3 (public-surface table and parity test) | keep | Cheap, and it prevents doc drift. Add a public home for `resolve_columns`, or record its removal (§3). |
| P1 UX-7, UX-8 docs | keep, reduced | One task index plus the channel map. |
| P3 D1/CORE-3 | keep, reduced | — |
| P3 CORE-4 | keep, reduced | Remove `claim_patient` and document the rest. Do not move the verbs. |
| P3 LOAD-6 UX-3c projection severities | drop | Moot after TAB-6 removes projection diagnostics. |
| P3 D4 | keep | — |
| P3 D6 | keep, reduced | Raise in 0.4.0 (maintainer, 2026-11-24). |
| P3 MODEL-11/UX-9 `y_max`/`x_max` removal | keep | Freeze-safe (cur does not use them). |
| P3 UX-10 | drop | — |

## 3. "Move" and coordination items (for the lead)

No numbered item in this scope is a workaround for curation, mammo-aligner or
the ROI regeneration. Three coordination points belong in other projects:

1. **ELP: issue-code and context consumers (blocker for CORE2-5, TAB-3,
   LOAD-6 and D4).**
   - ELP hard-codes `conflicting_clinical_values`.
   - It reads the `issues` table's `kind`, `field` and tagged-JSON
     `context.values`, and joins `record_key` to `issues.entity_key`
     (`steps/pathology_events.py:37, 107, 221-243`).
   - The renames are silent for ELP: its filter matches nothing, and
     severities stay null.
   - **Move:** ELP updates its constant and context parsing in lockstep with
     0.4.0. Add an ELP run to the CHANGELOG verification recipe.
2. **ELP and cur: private `sources.embed.columns.resolve_columns`.**
   - ELP imports it at 8 sites. Cur imports it in `loading.py:10` and
     `annotation/selection.py:12`.
   - CORE2-3 replaces the column maps.
   - **Either** expose a public resolver from the new column map, **or** both
     projects stop calling it. The lead should pick one; the maintainer
     question is Q4.
3. **Cur: `partition(...).get(True, DatasetGraph())` drops `source_scope`.**
   This is the CORE-12 pattern, in cur's own code (`persistence.py:176`,
   `translation/pipeline.py:52`). **Move → embed-roi-curation:** pass
   `DatasetGraph(source_scope=source_graph.source_scope)`. The library-side
   CORE-12 fix does not reach it.

Also kept outside this library:

- the resolved pathology→exam label join (ELP, `pathology_events.py:158-183`),
  unless Q3 says otherwise;
- stratified and ratio splitting (consumer recipes);
- history pivots (consumers pivot `values`).

## 4. Maintainer answers (2026-11-24)

1. **Raw EMBED columns in DataFrames (CORE2-9):** **(a) only.** Opt-in wide
   `src.<column>` columns on the grain tables. No long `source_values` table.
2. **A resolved pathology-to-exam table (UX-6):** **yes.** Add an
   `exam_pathology` table that matches `exam.pathology` (pathology →
   procedure → finding → exam), so ELP can drop its own join
   (`pathology_events.py:158-183`). The rest of UX-6 stays as above: derived
   image columns come from CORE2-9; history tables and structural parent
   columns are dropped.
3. **D6:** raise in 0.4.0, with no warning release.

**Settled by default (implementation detail; no maintainer input needed):**

- D1 stands as decided. It affects only hand-built graphs.
- `resolve_columns`: CORE2-3 provides a public resolver over the new column
  map, so ELP and curation switch imports instead of breaking.
- Projection-time `missing_date`/`invalid_date` are removed once dates parse
  at load; load-time `value_parse` covers bad dates (TAB-6 reduced, UX-3c
  dropped). ELP does not read these codes.
- ELP's issue-code and context dependency is tracked as README NQ-9.
