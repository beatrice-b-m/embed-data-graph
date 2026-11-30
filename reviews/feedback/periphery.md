# Periphery reviewer: feedback on the synthesis (`reviews/README.md`)

**Verdict: agree with corrections.**

One decision rests on a factual error. D7 deletes `benchmarks/label_pipeline_loading.py` as "ELP profiling", but the script is a library-side benchmark. The error started in my own report: `periphery.md` REPO-1 and the inventory row put it in the "move" group. I have left `periphery.md` unchanged, as the read-only instruction requires. This file is the correction.

## Numbered points

### 1. §4 D7 and §3 Phase 4 REPO-1: `label_pipeline_loading.py` is library-side, not ELP profiling
- **What's wrong:** D7 deletes `label_pipeline_loading.py` together with `profile_elp_inputs.py`. Only `profile_elp_inputs.py` depends on ELP.
- **Evidence:**
  - `benchmarks/label_pipeline_loading.py:17-20` imports only `pandas`, `embed_data_graph` and `DEFAULT_COLUMNS`. ELP appears only in a comment naming the 17-view list (`:22`).
  - The script writes synthetic wide and narrow fixtures and measures `load_embed` plus the 17 projections. It supports `--compare-views` (a batched-vs-per-table equality check), `--visits` (long histories), `--incomplete-every` and `--profile`.
  - Three roadmap items take their evidence or their guard from it:
    - **TAB-1:** the 13.22 → 6.03 s figure and `batch_views` (`tabular.md:101,110,323`).
    - **TAB-6:** "guard it with … the benchmark's `--compare-views` equality check" (`tabular.md:200`).
    - **TAB-10 / D4:** 5,068 characters per row and 126 MiB of `record_key` (`tabular.md:249`, measured with `--incomplete-every` and sentinel input).
  - `profile_elp_inputs.py:26-29` is the only file that imports `embed_label_pipeline` and `yaml`.
- **Correction:** rewrite D7's second sentence as:

  > Delete the ELP-specific artifacts outright: `benchmarks/profile_elp_inputs.py`, `benchmarks/experiments/`, and the ELP-specific sections of `label-pipeline-loading.md` (see point 2). Keep `label_pipeline_loading.py` as a library benchmark. Rename it to `benchmarks/projection_workload.py`, and replace its private `project` import with `tables(names)` once TAB-1 lands.

  This does not reopen D7. The maintainer's intent was to delete ELP profiling, and this script is not ELP profiling.

### 2. §4 D7: what moves, what is deleted, and which references change
- **Moves to `embed-graph-vis`:**
  - `tools/visualization/graph_assembly.py`, `graph_assembly.html`, `README.md` and `bea/`. The `bea/` folder holds `tokens.css`, `bea.css`, `bea.js` and `README.md`.
  - `tests/tools/test_graph_assembly.py`.
  - The target `/Users/beatrice/data/projects/embed/embed-graph-vis` exists but is empty and is **not a git repository**. Initialize it before moving anything.
- **Fixes the moved code needs:**
  - `graph_assembly.py:34` uses `REPO = HERE.parents[1]`, and `:38` writes into that repo's `build/`.
  - `git_commit()` at `:323-326` stamps the page with the **vis repo's** commit, not the library's. Stamp it with `importlib.metadata.version("embed-data-graph")` plus the pinned revision instead.
  - Pin the library to `0b2a84f` (or to `v0.3.1` if the page builds there). The test asserts loader output that Phase 0 and Phase 2 will change (`rows_outside_graph` context, D5 diversion, `Issue` shape).
  - The test imports `tools.visualization.graph_assembly`. Fix the import path in the new layout.
- **Delete here:**
  - `tools/visualization/` in full, including `__init__.py`.
  - `tests/tools/`, folder included.
  - `tools/__init__.py`. Without it, `python -m tools.generate_embed_vocabulary --help` still runs as a namespace package; I checked this with a scratch copy that had no `__init__.py`.
  - `benchmarks/profile_elp_inputs.py` and `benchmarks/experiments/`.
- **Repo-side references to change:**
  - `CONTRIBUTING.md:80-81`: delete the `tests/tools/` bullet.
  - `CONTRIBUTING.md:89-91`: rewrite the "Figures and pages … `tools/visualization/`" paragraph to point to the vis repo, or delete it.
  - `benchmarks/README.md:3-6`: keep the link, but describe the renamed document and script.
  - `CHANGELOG.md:9-11`: the link to `label-pipeline-loading.md` stays valid if the document is kept. The 26.35 → 16.01 s figures come from the ELP harness, so either keep them as historical numbers or cite the library-side table.
  - `docs/README.md`: no change for D7, since it links only `benchmarks/README.md`. Optionally add a link to the vis repo: `user-journeys.md:526` notes that the page teaches J4 but is not linked.
  - CI `quality.yml:43` (`ruff check … benchmarks tools`): no change. Both folders still contain Python files.
  - `pyproject.toml`: no change for D7. `pythonpath = ["."]` is still needed for `tests/loading/test_batch_loading.py:4` until REPO-4 lands.
  - `.gitignore` `build/`: keep it, because `python -m build` still uses that folder.
- **What to keep in `label-pipeline-loading.md`:** rename it `benchmarks/projection-workload.md` and keep the library-side material.
  - §"Repeated projection and serialization" (`:22-28`). This is the cost attribution to `issues`, `unresolved` and `unresolved_values`, and it backs TAB-6 and TAB-10. Drop the patch link at `:30`.
  - §"Building the graph from wide DataFrames" (`:32-45`). This is the loader profile behind LOAD-4 and LOAD-9. Replace the patch link at `:47` with commits `d774ed3` and `49420b0`.
  - §"Which properties of the data matter?" (`:49-66`). This holds the workload sensitivity results, the sentinel memory blow-up (D4 evidence) and the long-history bottleneck (point 9).
  - "What to change first" item 3 (`:85`), restated without ELP, as TAB-1's evidence.
  - The synthetic commands (`:99-107`), updated for the renamed module.
- **What to delete from it:**
  - The ELP framing in the title and `:3`, and the clinical run record (`:5`).
  - The `elp.load_inputs` comparison table and peaks (`:9-20`), or reduce them to one historical line.
  - Items 1–2 and the downstream cache paragraph (`:68-87`).
  - The clinical-machine profiler, the ELP reproduction script and the `a064e5a` patch replay (`:89-97`, `:109-144`).

### 3. §3 Phase 1: TAB-1's headline number is stale
- **What's wrong:** Phase 1 cites "13.2 s → 6.0 s in the benchmark" as the benefit of `tables(names)`. That figure was measured on the original graph revision, before the requested-views optimization, which is now on `main`.
- **Evidence:** `benchmarks/label-pipeline-loading.md:85` says "As a separate experiment on the original graph revision… With both patches already applied, batching took 0.281 s for the 6,000-row views." The comparable figure without batching is 0.348 s (`:16`), so the current gain is about 19%, not 55%.
- **Correction:** "TAB-1: `tables(names=None)` … the dominant real journey. On current `main`, batching 17 tables saves about 19% at 6k rows; most of the earlier 55% gain already landed with the requested-views change." TAB-1 is still worth doing for UX reasons; only the performance claim should change.

### 4. §3 Phase 4 REPO-7: split it, and do the CHANGELOG skeleton first, not last
- **What's wrong:** Phase 4 restructures the CHANGELOG only at release time. Under the new migration policy, an "explicit list of every change" would then have to be reconstructed after about 40 commits, which invites omissions. There is also an existing backlog: `Unreleased` already holds breaking changes from after 0.3.1 that are not roadmap items. One example is `CHANGELOG.md:50-52`: "the original number alone no longer resolves" for split findings.
- **Correction:** split REPO-7 in two.
  - **REPO-7a (Phase 0, first commit):** normalize `Unreleased` into Added / Changed / Fixed / Removed. Add a "Migration 0.3.x → 0.4.0" table with the columns *kind* (import, rename, behavior, identity, key, schema, removed), *old*, *new*, *action* and *item id*. Backfill it with the changes already unreleased (#20–#38, including the finding-number split and the registry tumor split). From then on, each roadmap commit that changes the surface adds its own row in the same commit.
  - **REPO-7b (end of Phase 4):** release only. Date the entry and tag `v0.4.0`.
  - Optionally, add a test that each `__all__` or documented-module change has a migration row. The REPO-3 parity test can diff against the 0.3.1 surface.

### 5. §3 roadmap: four Phase 4 items should move before Phase 2
- **What's wrong:** Phase 2 starts with golden and snapshot tests, but the scaffolding those tests need is scheduled for Phase 4.
- **Evidence:** loader issue codes per fixture and `to_dict` of a fixture graph both need shared fixtures, which is REPO-4/REPO-8 (`tests/support/`). Phases 1–3 also edit many documents and examples. The current docs test reports one result per document: `test_docs_examples.py:13-27` runs 23 user-guide blocks as one test.
- **Correction:** add a "Phase 0.5: test scaffolding" step before Phase 2, containing:
  - REPO-4 and REPO-8: `tests/support/` with the row builders and the scale fixture.
  - REPO-6: one docs test per code block, and every example executed.
  - REPO-9: test-file merges, so files do not move under active refactors.
  - REPO-13: set the version to `0.4.0.dev0`, so local builds stop claiming to be 0.3.1.

  The rest of Phase 4 stays in place.

### 6. §2 duplicates and §3: REPO-10 was only partly merged
- **What's wrong:** "TAB-11 = REPO-10" carries over only the pandas extra. Three parts of REPO-10 appear nowhere in the roadmap:
  - declaring `numpy` and `typing-extensions` in the dev group;
  - `[project.urls]` and classifiers;
  - removing `pythonpath = ["."]` after REPO-4.
- **Evidence:** `tests/loading/test_missing_values.py:3` imports numpy, and `tests/typing/public_api.py:4` imports typing_extensions. Both are transitive dependencies only (`pyproject.toml:13-22`).
- **Correction:** in Phase 4, write "REPO-10 (remainder): explicit dev dependencies, urls and classifiers; drop `pythonpath` after REPO-4."

### 7. §2 duplicates and Phase 4: REPO-5 + TAB-9 needs a direction rule and a dependency
- **What's wrong:** the two items move content in opposite directions:
  - TAB-9 moves *loading* semantics out of `tabular.md` into `contract.md` (`tabular.md:230`).
  - REPO-5 moves *projection* semantics out of `contract.md` (`:224-260`) into `tabular.md`.

  They are compatible, but the merged bullet gives no rule for which content goes where. TAB-9 also needs TAB-5's generated column reference, which is Phase 2 step 5.
- **Correction:** "REPO-5 + TAB-9 (after TAB-5): loading and ingestion rules live in `contract.md`; projection keys, dates, dtypes and diagnostics live in `tabular.md`; the user guide links to both and repeats neither. Install and pin instructions live in `downstream-integration.md`. Dev commands live in `CONTRIBUTING.md`."

### 8. §4 D8: no phase, and a test depends on a module that becomes private
- **What's wrong:**
  - D8's root export of `Selection` is not scheduled in any phase.
  - D8 makes the normalizer modules private, but `tests/loading/test_magview_location.py:3` imports `embed_data_graph.sources.embed.magview.normalize_magview_location`.
- **Correction:**
  - Land the `Selection` root export with UX-7/REPO-3 in Phase 1, so the public-surface table and parity test are written once. Also update the user guide's import list, `public_api.py` and the migration table (point 4).
  - Rewrite `test_magview_location.py` to test through `load_embed`, in the same commit as the D8 rename. CONTRIBUTING already says "Test observable behavior through the public API."

### 9. Missing from the roadmap: the long-history observation bottleneck
- **What's wrong:** no reviewer picked up the one measured graph-construction hotspot that remains after the optimizations.
- **Evidence:** `benchmarks/label-pipeline-loading.md:66`. With 3,000 exams fixed, graph time rises from 0.74 s to 2.34 s as exams per patient grow from 3 to 300. The insertions scan existing observations and call the context accessor 44.1 million times, which is 3.32 s of a 5.83 s profile. The document proposes a context-to-position index. `domain-model.md:184` notes the related `_unique` O(n²) scan at `patients.py:730`.
- **Correction:** add a Phase 2 item under Model, after the field specs: a context-to-position index for patient observations that preserves insertion and replacement order. Benchmark it with `projection_workload --visits 300` (point 1).

### 10. §4 D3: the coordinate-system document is not assigned
- **What's wrong:** D3 moves the landmark and localization geometry out of the repo. `docs/mammography-breast-coordinate-system.md` is that geometry's prose companion, and D3 says nothing about it.
- **Evidence:** the document's lines 5-6 say it is "for downstream consumers" and that the model "does not perform image localization". Lines 30-62 cover the PNL, depth thirds and the metadata needed to reconstruct a localization. `docs/README.md` indexes it. `domain-model.md:104` proposed putting the moved maths into this document.
- **Correction:** add to D3: "Copy `docs/mammography-breast-coordinate-system.md` into `mammo-landmark-pipeline` alongside the snippets. Keep it here only if anatomy fields such as `location` and `depth` reference it; otherwise remove it and its `docs/README.md` entry." Either way, record the decision in the migration table.

### 11. Inaccuracies outside my area
- **§2 "Unwired surface", Phase 1 UX-9, the Phase 2 MODEL-12 item, the Phase 3 heading, "graph aliases kept" in "Overlapping verbs", and D8 option (b)** all still say *deprecate*, *re-export* or *alias*. The policy paragraph at `README.md:227-235` overrides them by a reading rule. Implementers will work from the tables, so edit these lines to say "move/rename + migration row".
- **Phase 1 UX-9 / MODEL-11:** `docs/tabular.md:387-388` exposes `source_y_max` and `source_x_max` as ROI table columns. State whether these columns are renamed along with `y_max`. §5 calls table schemas a public contract, so a rename is a schema change that needs a migration row; keeping the names should be an explicit decision.
- **0.4.0 release step:** the version string is hard-coded in `README.md:14,20,26,41`, `CONTRIBUTING.md:37` and `docs/downstream-integration.md:19`. No test covers these, and `test_docs_examples` runs only `python` blocks. Add them to REPO-7b's checklist, or add a test comparing them to `pyproject.toml`.
