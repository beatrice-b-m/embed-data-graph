# Periphery review: repository organization outside the source package

Scope: `tests/`, `benchmarks/`, `tools/`, `examples/`, the document inventory,
`pyproject.toml`, CI, `dist/`, `.gitignore`, package `__init__` files and the
consistency of the public surface across code, docs and the typing check.
This is a read-only review of `main` at `0b2a84f`. Source-package internals are
covered by the sibling reviews.

## 1. Summary and verdict

The periphery is in good working order. 587 tests pass in **4.8 s**
(`uv run --frozen pytest -q`). The wheel journey accounts for about 4 s of that,
mostly the 2.8 s build fixture. The sdist ships only `src/`, `LICENSE`,
`README.md` and `pyproject.toml`. `dist/` and `__pycache__/` are ignored and
untracked. CI pins its actions by SHA and covers Python 3.9 to 3.13.
Nothing here needs a rewrite.

Most problems come from accumulation rather than design:

1. **Dead or consumer-specific artifacts in `benchmarks/`.** Both committed
   `experiments/*.patch` files are already applied to `main`, so they no
   longer apply forward. `profile_elp_inputs.py` and
   `label-pipeline-loading.md` are an investigation of a downstream package,
   `embed_label_pipeline`.
2. **A personal visualization kit in a library repo.** `tools/visualization/`
   holds about 1,700 lines of vendored Bea CSS and JS, an HTML template and a
   generator. Its test hard-codes counts and runs in every CI matrix job.
3. **Public-surface drift.** The user guide's "Public surface" import list,
   `docs/api.md` and `tests/typing/public_api.py` each cover a different
   subset of the 26 root exports, and no test enforces agreement.
4. **Topic duplication across documents.** Install and pinning, development
   commands and tabular semantics each live in three or four places. The
   CHANGELOG's `Unreleased` section is about 238 lines.
5. **Coupling between dev directories.** A test imports `benchmarks`. This
   works only because `pythonpath = ["."]` and `__init__.py` files make
   `benchmarks/`, `tools/` and `examples/` importable packages.

**Verdict:** keep the structure, but prune and consolidate. Delete the
applied patches. Move the ELP profiling and the Bea visualization out of the
library repo, or quarantine them. Give each documentation topic one home and
add one test that pins the public surface. Merge a handful of over-split test
files. None of this changes library behavior.

## 2. Inventory

| Area | Tracked files / lines | Purpose | Verdict |
|---|---|---|---|
| `src/embed_data_graph/` | 38 files | The package (reviewed elsewhere). Its `__init__` files are covered below. | keep |
| `tests/` | 46 files, 390 test functions, 587 collected | Organized by behavior: `model/`, `graph/`, `loading/`, `packaging/`, `tools/`, `typing/` | keep; merge a few files (REPO-8, REPO-9) |
| `tests/packaging/` | 3 files | Doctests, docs code blocks, wheel build, clean-venv install and mypy consumer check | keep; make docs examples report per block (REPO-6) |
| `tests/tools/` | 1 file | Checks the visualization generator | move with `tools/visualization` (REPO-2) |
| `benchmarks/*.py` | `graph_loading.py`, `tabular_projection.py`, `label_pipeline_loading.py` | Synthetic scale measurements | keep `graph_loading` and `tabular_projection`; move the fixture shared with tests (REPO-4) |
| `benchmarks/experiments/*.patch` | 2 files, 273 lines | Patches already merged in `d774ed3` and `49420b0` | **delete** (REPO-1) |
| `benchmarks/profile_elp_inputs.py`, `label-pipeline-loading.md`, `label_pipeline_loading.py` | 444 lines | Investigation of a downstream package's load time | **move** to the ELP repo, or to a dated record (REPO-1) |
| `tools/generate_embed_vocabulary.py` | 124 lines | Regenerates `sources/embed/vocabulary.py` from the catalog | keep (REPO-11) |
| `tools/visualization/` | 7 files, about 1,750 lines | Generator for a self-contained explainer page, with the Bea style kit vendored | **move** out of the library, or quarantine (REPO-2) |
| `examples/` | `researcher_journeys.py`, `tabular_views.py`, `__init__.py` | Runnable snippets | keep; `tabular_views.py` is never executed (REPO-6) |
| `docs/` | 7 files, about 2,520 lines | README index, contract, api, user guide, integration, tabular, coordinate system | keep; **merge** overlapping sections (REPO-5) |
| `README.md`, `CONTRIBUTING.md`, `AGENTS.md` | 163, 94, 56 lines | Entry point, contributor policy, agent policy | keep; CONTRIBUTING should own the policy AGENTS.md now holds (REPO-12) |
| `CHANGELOG.md` | 551 lines | Release notes | keep; restructure `Unreleased` (REPO-7) |
| `pyproject.toml` | 46 lines | Build, dev group, pytest, mypy and ruff configuration | keep; small fixes (REPO-10) |
| `.github/workflows/quality.yml` | 45 lines | Test matrix, ruff and mypy | keep |
| `dist/` | untracked, ignored | Local build output, stale (REPO-13) | delete locally |
| `.gitignore` | 13 lines | Covers caches, `build/`, `dist/` and egg-info | keep |
| `uv.lock` | tracked | Lock for the dev environment | keep |

## 3. Findings, ranked

### REPO-1: Applied patches and downstream-specific profiling in `benchmarks/`
- **Path:** `benchmarks/experiments/graph-build.patch`, `benchmarks/experiments/requested-views.patch`, `benchmarks/profile_elp_inputs.py`, `benchmarks/label_pipeline_loading.py`, `benchmarks/label-pipeline-loading.md`
- **Evidence:**
  - `git apply --check` fails on both patches. `git apply --check -R` succeeds on both, so the changes are already on `main`. They landed in `d774ed3` ("reuse normalized rows") and `49420b0` ("project only requested rows").
  - `label-pipeline-loading.md` still presents them as "experiments" and links to the `.patch` files.
  - `profile_elp_inputs.py` imports `embed_label_pipeline`, `yaml` and `elp.run.peak_memory_mb`, none of which are dependencies or in `uv.lock`. Ruff lints it in CI, but it cannot run in this repo's environment.
- **Category:** maintenance burden / organization
- **Severity:** high. The files are stale and misleading, and the patches will never apply again.
- **Proposed change:**
  - Delete `benchmarks/experiments/`. In `label-pipeline-loading.md`, link the two commits instead of the patches.
  - Move `profile_elp_inputs.py`, and the ELP-facing half of `label-pipeline-loading.md`, into the `embed-label-pipeline` repo, which owns `elp.run()`.
  - Keep only the library-side results in `benchmarks/README.md`. If the investigation should stay here as history, rename it to something like `benchmarks/records/2026-11-label-pipeline.md` and state that it is a dated record, not a runnable harness.
- **Impact:** removes 273 dead lines and a script that cannot run here. `benchmarks/` then measures only this library.
- **Effort:** S

### REPO-2: `tools/visualization/` vendors a personal style kit and adds a brittle CI test
- **Path:** `tools/visualization/` (`bea/tokens.css` 601 lines, `bea.css` 91, `bea.js` 100, `graph_assembly.html` 507, `graph_assembly.py` 407), `tests/tools/test_graph_assembly.py`
- **Evidence:**
  - The kit is an "unmodified copy of the Bea personal style system", with a manual `--vendor` refresh step.
  - The page's output goes to the gitignored `build/`, so no committed doc consumes it.
  - The test pins synthetic counts (`counts["exam"] == 9`, `"rows": 24`, unresolved lengths `[2, 3, 3, 1]`), checks CSS and JS markers in the rendered page (`--status-partial`, `window.Bea`), and checks for Google Fonts URLs. It fails on a palette change or a fixture tweak that has nothing to do with library behavior, and it runs in all five matrix jobs.
  - The docs say visualization belongs to consumers (`README.md:156`, `docs/contract.md:35`, `docs/user-guide.md:724`).
- **Category:** organization / maintenance burden
- **Severity:** medium
- **Proposed change:**
  - Preferred: move `tools/visualization/` and its test to a separate docs or figures repo that depends on a pinned `embed-data-graph`.
  - Alternative: keep it here, behind an opt-in pytest marker (`-m tools`) that is excluded by default and run in one CI job only. Rewrite the test's assertions in terms of library invariants: the subset stays fixed and tracked object ids are stable. Drop the exact counts and CSS markers.
- **Impact:** the library repo stops carrying a third-party front-end kit, and style churn cannot break library CI.
- **Effort:** S (move) / S (quarantine)

### REPO-3: Public surface drifts between `__all__`, docs and the typing check
- **Path:** `src/embed_data_graph/__init__.py`, `docs/user-guide.md:13-55`, `docs/api.md`, `tests/typing/public_api.py`
- **Evidence:** compared against the 26 names in `__all__`:
  - The user guide's "Public surface" import block omits `Code`, `DbtForm`, `UnkeyedRegistryEntry`, `UnresolvedClinicalRecord` and `ViewModification`.
  - `docs/api.md` never mentions `LoadReport`, `ValidationResult`, `ImageModality` or `ViewPosition`.
  - `public_api.py` never references `Box`, `BreastSide`, `Code`, `ImageModality`, `Issue`, `Procedure`, `ProcedureIdentity`, `SourceRef`, `ValidationResult` or `validate`.
  - `public_api.py` imports `embed_data_graph.core.selection.Selection`, but no document names `core.selection` as a supported specialist module. The documented ones are `clinical.attributes`, `clinical.findings`, `clinical.histories`, `clinical.incomplete`, `core.tabular`, `sources.embed.columns` and `sources.embed.vocabulary`.
  - `test_package.py::test_every_root_export_resolves` only checks that each name is non-`None`.
- **Category:** duplication / maintenance burden
- **Severity:** medium. This is the researcher's first view of the API, and AGENTS.md requires it to stay consistent.
- **Proposed change:**
  - Make one canonical table in `docs/api.md`: "Root exports" plus "Supported specialist modules", with one line per name. The user guide links to it instead of repeating the import list.
  - Add one packaging test asserting that `set(__all__)` equals the names in that table, and that every documented specialist module imports.
  - Either extend `public_api.py` to touch every root export, or state explicitly that it covers journeys, not the full surface.
  - Decide whether `core.selection` is supported. If it is, document it; otherwise drop it from the typing journey.
- **Impact:** a single source of truth, with drift caught in CI.
- **Effort:** S

### REPO-4: Tests depend on `benchmarks/`, and the repo root is imported as a package tree
- **Path:** `tests/loading/test_batch_loading.py:4`, `pyproject.toml` (`pythonpath = ["."]`), `benchmarks/__init__.py`, `tools/__init__.py`, `tools/visualization/__init__.py`, `examples/__init__.py`
- **Evidence:**
  - `from benchmarks.graph_loading import assert_cardinality, fixture`. The CI step is even named "scale regression".
  - `tests/tools/` imports `tools.visualization`.
  - These imports work only because pytest puts the repo root on `sys.path` and each dev directory has an `__init__.py`.
  - `tests/conftest.py` contains only a docstring, "tests import the installed `embed_data_graph`". That is true, but it does not mention that the root is also on `sys.path`.
- **Category:** organization
- **Severity:** medium. A benchmark refactor can silently break a correctness test.
- **Proposed change:**
  - Move the synthetic scale fixture and the cardinality assertion into a test-support module, such as `tests/support/synthetic.py` or `tests/loading/_scale.py`. Have `benchmarks/graph_loading.py` import from there, or duplicate the 20-line generator.
  - Once REPO-2 is done, drop `tools/visualization/__init__.py` and `tools/__init__.py` if nothing imports them. Keep `python -m` entry points only where documented.
  - Correct the `conftest.py` docstring, or delete the file, since it holds no fixtures.
- **Impact:** test code depends on nothing outside `tests/`.
- **Effort:** S

### REPO-5: The same topics are documented in three or four places
- **Path:** `README.md`, `CONTRIBUTING.md`, `docs/README.md`, `docs/user-guide.md`, `docs/contract.md`, `docs/api.md`, `docs/tabular.md`, `docs/downstream-integration.md`
- **Evidence:**
  - **Install and pinning:** `README.md` "Install from the checkout" (4 command blocks), `downstream-integration.md` "Install and pin the dependency" (the same `pip install -e` and `git+…@v0.3.1` commands), and the `CONTRIBUTING.md` paragraph on pinning.
  - **Dev commands:** the same 5-command block appears in `CONTRIBUTING.md` and `user-guide.md` "Development" (lines 706–727). The `README` repeats two of the commands.
  - **Tabular semantics:** `tabular.md` (601 lines, canonical), `contract.md` "Tabular projections" (dates, issues and partitions restated), `user-guide.md` "Flat tables for analysis", and `api.md:397`.
  - **Feature sections at the end of the user guide:** "Repeated finding numbers on different sides" and "Multiple tumors under one registry ID" (lines 806–878) are organized by change rather than by task. Their content belongs under "Clinical relationships".
  - **Index gaps:** `docs/README.md` lists neither `tabular.md` nor `user-guide.md` as entries (the user guide appears only in prose), but it does list `../benchmarks/README.md`.
- **Category:** duplication
- **Severity:** medium
- **Proposed change:** give each topic one home.
  - Install and pinning go in `downstream-integration.md`. The README keeps one `pip install git+…@tag` line and a link.
  - Dev commands go in `CONTRIBUTING.md`. Delete the user guide's "Development" section.
  - Tabular types and diagnostics go in `tabular.md`. `contract.md` keeps only invariants, such as "projections never mutate the graph", and links to it.
  - Fold the two feature sections into the topical sections of the user guide.
  - Make `docs/README.md` list all seven documents.
- **Impact:** fewer places to update for each behavior change. AGENTS.md already requires docs to stay consistent, and each copy multiplies that cost.
- **Effort:** M

### REPO-6: The docs-example test is coarse, and one example never runs
- **Path:** `tests/packaging/test_docs_examples.py`, `examples/tabular_views.py`
- **Evidence:**
  - The test is parametrized per document, not per block. `user-guide.md` has 23 ```` ```python ```` blocks run in one test, so the first failure hides the rest and the test id names only the document.
  - The blocks are `exec`'d in the pytest process, so imports such as pandas leak into `sys.modules` for later tests.
  - The test selects only ```` ```python ```` fences. Any illustrative, non-runnable snippet therefore has to use a different fence tag, and that rule is not written down. `api.md`, `contract.md` and `tabular.md` have no Python blocks at all.
  - `examples/tabular_views.py` is mentioned in `user-guide.md:757` but is never run by pytest, the wheel test or CI. Only `researcher_journeys.py` is executed, in `test_wheel.py`.
- **Category:** maintenance burden
- **Severity:** medium-low
- **Proposed change:**
  - Parametrize per block, with ids like `docs/user-guide.md:412`.
  - Document the fence convention in CONTRIBUTING: `python` means executed, `pycon` or `text` means illustrative.
  - Run every `examples/*.py`: parametrize the wheel test over the directory, or add an in-checkout test.
  - Consider renaming `researcher_journeys.py`, which is a 10-line partition and validate demo, so that the README's "researcher journeys" framing matches.
- **Impact:** failures point at the exact block, and no example goes stale unnoticed.
- **Effort:** S

### REPO-7: The CHANGELOG's `Unreleased` section is about 238 lines with mixed structure
- **Path:** `CHANGELOG.md:3-240`
- **Evidence:**
  - Eleven per-PR narrative subsections ("Faster graph loading…", "Separate tumors within registry groups (#35)", …) are followed by separate `Added`, `Changed` and `Fixed` lists.
  - The section includes benchmark figures, such as "26.35 s to 16.01 s", which duplicate `benchmarks/`.
  - The last tag, `v0.3.1`, is from 2026-10-21. Since then, about 43% of the file has accumulated unreleased.
- **Category:** maintenance burden / duplication
- **Severity:** medium-low
- **Proposed change:** cut a release. Given the identity and registry changes, CONTRIBUTING's 0.x rule implies `0.4.0`. Collapse `Unreleased` into Keep-a-Changelog headings, with a "Migration" subsection for behavior changes. Replace inline performance numbers with a link to `benchmarks/`.
- **Impact:** consumers can find breaking changes, and the changelog stops serving as a second design document.
- **Effort:** S

### REPO-8: Near-duplicate row builders across `tests/loading/`
- **Path:** for example `test_embed_semantics.py:12` `magview_row`, `test_patient_measures.py:72` `magview_row`, `test_clinical_features.py:6` `row`, `test_duplicate_finding_numbers.py:11` `row`, `test_clinical_associations.py:27/91/259/366` (four builders), `test_imaging_semantics.py:6` `image_row`, `test_existing_parents.py:15` `image_row`, `test_roi_collections.py:19` `row`
- **Evidence:** about 15 helpers build the same base dictionary, `{"empi_anon": "P1", "acc_anon": "A1", "numfind": 1[, "side": "L"]}` or an `anon_dicom_path` image row, with slightly different defaults (`P` vs `P1`, `1` vs `"1"`). `conftest.py` provides nothing shared.
- **Category:** duplication
- **Severity:** low. The helpers are small and readable, but a column rename has to be made about 15 times.
- **Proposed change:** add `tests/loading/rows.py` with `magview_row()`, `image_row()` and `registry_row()` builders that use keyword overrides. Migrate a test only where its defaults coincide, and keep deliberate local variants.
- **Impact:** source-column changes touch one file.
- **Effort:** S

### REPO-9: Over-split and misplaced test modules
- **Path:** `tests/model/`, `tests/graph/test_tabular.py`, `tests/loading/`
- **Evidence:** The behavior-based layout is documented in CONTRIBUTING and works overall. The exceptions:
  - `test_validation.py` (68 lines) and `test_validation_rules.py` (32).
  - `test_pathology_severity.py` (24) and `test_pathology_values.py` (18).
  - History is split three ways: `model/test_history_values.py`, `loading/test_history_loading.py` and `loading/test_cancer_history_loading.py`.
  - `graph/test_tabular.py` (350 lines, the largest graph test) tests `core/tabular.py` projections, not graph membership.
  - `loading/test_embed_semantics.py` is a grab-bag that overlaps with `test_imaging_semantics.py` and `test_clinical_features.py`.
- **Category:** organization
- **Severity:** low
- **Proposed change:**
  - Merge each of the two small pairs.
  - Merge the two history-loading files.
  - Move `test_tabular.py` to `tests/tabular/` (or `tests/projection/`), and add that directory to the CONTRIBUTING list.
  - Distribute the `test_embed_semantics.py` cases into the topical loading files.
- **Impact:** a contributor can find the test for a behavior from the directory name.
- **Effort:** S

### REPO-10: `pyproject.toml` gaps
- **Path:** `pyproject.toml`
- **Evidence:**
  - There is no `[project.optional-dependencies]`. `graph.table()` and `graph.tables()` need pandas, which `tabular.md` covers with "Install pandas separately".
  - The dev group relies on transitive packages that tests import directly: `numpy` in `tests/loading/test_missing_values.py:3`, and `typing_extensions` in `tests/typing/public_api.py`, through mypy.
  - There are no `[project.urls]` or classifiers, so PyPI and wheel metadata link nowhere.
  - `pythonpath = ["."]` exists only to support REPO-4.
- **Category:** maintenance burden
- **Severity:** low
- **Proposed change:**
  - Add the extra `pandas = ["pandas>=2.0"]` and document `pip install "embed-data-graph[pandas] @ git+…"`.
  - Declare `numpy` and `typing-extensions` in the dev group.
  - Add `urls` and Python-version classifiers.
  - Remove `pythonpath` after REPO-4.
- **Impact:** consumers can declare the DataFrame dependency, and the dev environment is explicit.
- **Effort:** S

### REPO-11: The vocabulary generator hard-codes a personal path and an external CLI
- **Path:** `tools/generate_embed_vocabulary.py:1-9`
- **Evidence:** The docstring example uses `--catalog ~/AgentFiles/projects/embed-mcp/catalog/internal-v2-catalog-set.json`, and the script shells out to the `embed-context` command from a separate project. CONTRIBUTING mentions the command but not where `embed-context` comes from.
- **Category:** maintenance burden
- **Severity:** low
- **Proposed change:** keep the tool here, since it is the library's own generator. Replace the personal path with `<catalog-set.json>` and add a "Requires" line in CONTRIBUTING naming the embed-mcp version or commit the vocabulary was generated from. Optionally record that version in the generated file's header.
- **Impact:** another maintainer can regenerate the vocabulary.
- **Effort:** S

### REPO-12: AGENTS.md holds the contributor policy, and CONTRIBUTING delegates to it
- **Path:** `AGENTS.md`, `CONTRIBUTING.md:66,88`
- **Evidence:** CONTRIBUTING says "Inline API documentation follows AGENTS.md" and "Follow AGENTS.md: each logical change requires…". So the human-facing guide depends on the agent file for docstring style and commit format, and both files restate the commit rules.
- **Category:** duplication / organization
- **Severity:** low
- **Proposed change:** move the docstring and commit conventions into CONTRIBUTING sections. Reduce AGENTS.md to agent-specific instructions plus "follow CONTRIBUTING.md".
- **Impact:** human contributors have one policy document.
- **Effort:** S

### REPO-13: The local `dist/` holds misleading 0.3.1 artifacts
- **Path:** `dist/` (untracked; ignored by `.gitignore:12`)
- **Evidence:** `embed_data_graph-0.3.1-py3-none-any.whl` and `.tar.gz` were built 2026-11-11. The `v0.3.1` tag is from 2026-10-21, so these artifacts are labelled 0.3.1 but contain unreleased code. There is no repository risk, but a local consumer installing from `dist/` gets something other than 0.3.1.
- **Category:** maintenance burden
- **Severity:** low (local only)
- **Proposed change:** delete `dist/` locally. When releasing, bump the version before building. A `.dev` version on `main` after each release would make this impossible, for example `0.4.0.dev0` once 0.3.1 is tagged.
- **Effort:** XS

**Checked and not a finding:**
- `__pycache__/` exists in `tests/`, `tools/`, `examples/` and `benchmarks/`, but none of it is tracked and it is all ignored.
- The subpackage `__init__.py` files are one-line docstrings. That is fine.
- `sources/embed/__init__.py` is a 5-line facade re-exporting `load_embed` and `LoadReport`. That is acceptable. Whether a `sources/` namespace with a single source is worth having is left to the source-layout reviewers.
- The sdist contents are correct.
- CI runs on both `push` and `pull_request`, so PR branches run twice. With a 5 s suite, this is not worth changing.

## 4. Proposed target layout

```text
embed-data-graph/
├── src/embed_data_graph/            # unchanged here; see source reviews
├── tests/
│   ├── support/                     # NEW: shared row builders + synthetic scale fixture (REPO-4, REPO-8)
│   ├── model/                       # merged validation/pathology pairs (REPO-9)
│   ├── graph/                       # membership, partition, rekey, relationships, views
│   ├── tabular/                     # NEW: test_tabular.py moved from graph/ (REPO-9)
│   ├── loading/                     # history files merged; embed_semantics redistributed
│   ├── packaging/                   # per-block docs test, all examples, public-surface test (REPO-3, REPO-6)
│   └── typing/public_api.py
├── benchmarks/
│   ├── README.md                    # library-only measurements
│   ├── graph_loading.py             # imports fixture from tests/support
│   └── tabular_projection.py
│   # experiments/ deleted; ELP profiler + investigation moved to embed-label-pipeline (REPO-1)
├── tools/
│   └── generate_embed_vocabulary.py # no __init__ needed if run as a script path
│   # visualization/ moved out, or kept behind an opt-in marker (REPO-2)
├── examples/                        # every file executed by a test
├── docs/
│   ├── README.md                    # indexes all seven docs
│   ├── user-guide.md                # task-oriented; no Development or feature-appendix sections
│   ├── api.md                       # canonical root-export + specialist-module table
│   ├── contract.md                  # invariants only; links to tabular.md
│   ├── tabular.md
│   ├── downstream-integration.md    # sole home for install/pin
│   └── mammography-breast-coordinate-system.md
├── README.md  CONTRIBUTING.md  AGENTS.md (thin)  CHANGELOG.md (released, normalized)
└── pyproject.toml                   # pandas extra, explicit dev deps, urls; no pythonpath hack
```

## 5. Cross-area notes

- **For the tabular reviewer:** tabular projection semantics are described in four documents (REPO-5), and `graph/test_tabular.py` is the largest graph test. Any API simplification there should come with consolidating `tabular.md` as the single reference.
- **For the loading reviewer:** the label-pipeline investigation (REPO-1) is the only recorded rationale for the row-reuse and selective-projection changes. If it moves out, keep a short design note, or the commit links, next to the loader.
- **For the domain-model and graph-core reviewers:** whether `core.selection.Selection` and other types are part of the supported surface is undecided (REPO-3). Settle it together with any renaming or module moves, so that the public-surface table and test land once.
- **For the user-journey report:** the user guide's "Public surface" block is the first thing a researcher copies, and it is missing five exports. The two feature appendices at the end of the guide (REPO-5) are probably what a journey review will flag as hard to find.
- **AGENTS.md doc-consistency rule:** every duplicated topic in REPO-5 multiplies the cost of AGENTS.md's "keep docstrings consistent with docs/api.md, docs/contract.md, user-guide and examples" requirement. Consolidation directly lowers that cost.
- **Test runtime:** about 85% of the 4.8 s suite is the wheel build and clean-venv journey. There is no reason to split it out, since the whole suite is fast.
