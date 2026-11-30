# Necessity pass: process, periphery and release

Reviewer: fresh necessity pass (read-only), 2026-11-24, on `docs/library-review`
at `4f8f2c0`. Scope: REPO-1 to REPO-13, D7/Q1, the phase structure (0/1/S/2/3/4),
Phase S goldens and scaffolding, P2, the §4 CHANGELOG requirements, CORE2-1,
CORE2-11, CORE2-14, the docs-consolidation items (REPO-5, TAB-9, UX-7) and the
release step (REPO-7a/7b).

## Facts checked against the repo

These facts drive most of the verdicts below.

- **There is one code consumer.** `embed-roi-curation` depends on this library
  through `[tool.uv.sources]` pinned to a **commit SHA** (`f3c4e3f`), not to a
  tag. It is being refactored in parallel by the same maintainer. Its `src/`
  imports only root exports (`MammogramImage`, `RegionOfInterest`, `Box`,
  `DatasetGraph`, `load_embed`, `ImageModality`, `Laterality`,
  `ViewPosition`), plus `core.primitives` and
  `sources.embed.columns.resolve_columns`.
- **There is no other packaged consumer.** `embed-label-pipeline` has only a
  README on its main checkout; its source exists only in `.claude/worktrees/`.
  `embed-graph-vis` is an empty folder and not a git repository.
- **Packaging and CI.** The library is installed from git and is not on PyPI.
  The mammo-aligner direct reference (Q-A3) rules PyPI out for now.
  `pyproject.toml` declares `requires-python = ">=3.9"` and mypy
  `python_version = "3.9"`. CI (`quality.yml`) runs a five-version matrix,
  3.9–3.13.
- **Couplings that are still live.**
  - `tests/loading/test_batch_loading.py:4` imports `benchmarks.graph_loading`.
  - `tests/tools/test_graph_assembly.py` imports `tools.visualization`.
  - The patches in `benchmarks/experiments/`, `profile_elp_inputs.py` and the
    stale `dist/` 0.3.1 artifacts are all still present.
- **CHANGELOG.** `Unreleased` runs from line 3 to line 240 of a 551-line file.
  The last tag is v0.3.1 (2026-10-21).
- **Version strings.** `0.3.1` is hard-coded in `README.md:14,20,26,41`,
  `CONTRIBUTING.md:37` and `docs/downstream-integration.md:19`. The 3.9
  references are in `AGENTS.md:25` and `CONTRIBUTING.md:11`.
- **No golden or snapshot infrastructure exists.** The word "golden" appears
  in tests only as a phrase.
- **A plan row is stale.** `core-model-redesign.md` §11 and CORE2-10 still
  carry the `"dicom-pixel"` stamp as a silent ◆ migration row. README §6 shows
  Q-A4 as **withdrawn**, so that row, the matching silent-change entry and the
  curation "freeze-sensitive" note should all be removed.

## 1. Summary

The process scaffolding around this refactor was built for a multi-team
library with external consumers and staged deprecations. This library has one
maintainer, one SHA-pinned code consumer that the same maintainer is
refactoring, and a decided "no stubs, one migration table" policy. Most
periphery items are real but small. Most process items are larger than the
need.

**Verdict count (34 rows):**

| Verdict | Count |
|---|---|
| keep | 4 |
| keep, reduced | 21 |
| drop | 5 |
| superseded | 4 |
| needs maintainer | 0 |

The full breakdown:

- **keep (4):** CORE2-11, §4.6 rebuild sentence, §4 pickle policy, and the
  single 0.4.0 release (M1, decided by the maintainer on 2026-11-24).
- **keep, reduced (21):** REPO-1, REPO-2/D7a, REPO-3, REPO-4, REPO-5, REPO-6,
  REPO-7a, REPO-7b, REPO-10, REPO-11, REPO-13, D7b/Q1, phase structure, Phase S
  goldens, §4.1, §4.3, §4.4, §4.5, §4.7, §4.8, CORE2-1. Some of these are
  grouped in single rows.
- **drop (5):** P2, REPO-8, REPO-9, REPO-12, §4.2 schema and `to_dict` diffs.
- **superseded (4):** the Phase S wide-benchmark bullet (by Q1), TAB-9,
  UX-7 and CORE2-14, all three by the single docs pass (DOCS-1).
- **needs maintainer (0):** M1 (release split) was answered: a single 0.4.0.

**Biggest cuts:**

1. **Drop P2, the six-reviewer re-check.** Its job was to check Phases 0, 1
   and 3 against CORE2 and ID. This necessity pass does exactly that. Further
   protection comes from goldens and tests during implementation, not from
   another round of sign-offs.
2. **Collapse six phases into four stages, and move goldens first.** Goldens
   should be captured on today's behavior *before* the Phase 0 ◆ fixes. Each ◆
   commit then shows its own golden diff, and that diff *is* the migration
   evidence. This makes the separate "schema and `to_dict` diff" artifact
   (§4.2) unnecessary.
3. **Shrink the CHANGELOG to one migration table with a "silent" flag column.**
   The table is compiled from ◆ commits at release. Drop:
   - the per-change "how to restore the old behavior" text;
   - the generated per-table and per-entity diffs;
   - the "skeleton before first ◆ commit" ordering gate.
4. **One docs pass at the end, not four docs items spread across phases.**
   REPO-5, TAB-9, UX-7 and CORE2-14 all edit documents that CORE2 rewrites, so
   the Phase 1 docs work (UX-7) would be done twice.
5. **D7a is just a delete.** Initializing a git repo in `embed-graph-vis`,
   re-pinning to `0b2a84f`, fixing `REPO`, stamping versions and porting the
   test are all work in another project, and no one consumes it today. Copy
   the files there as-is; git history keeps the rest.
6. **Drop the cosmetic test reorganisation (REPO-8, REPO-9) and REPO-12.** CORE2
   rewrites most loader tests anyway. AGENTS.md is this maintainer's actual
   operating policy; it only needs the 3.9 bullet amended (CORE2-11).

## 2. Item table

Legend for dependency impact: what changes in ordering or in other items if
the verdict is taken.

| ID | Description | Verdict | Reason | Dependency impact |
|---|---|---|---|---|
| **REPO-1** | Delete applied patches; move the ELP profiler and investigation out of `benchmarks/` | **keep, reduced** | Real: the patches can never apply, and `profile_elp_inputs.py` cannot run here. The plan suggests moving it into `embed-label-pipeline`, which has no source on main, so don't. Delete `experiments/` and `profile_elp_inputs.py` and cut the ELP sections (that is D7b). The commits `d774ed3`/`49420b0` remain the record. | Merges with D7b/Q1 into one commit. No phase gate. |
| **REPO-2 / D7a** | Move `tools/visualization` and its test to `embed-graph-vis` | **keep, reduced** | Real: its test pins loader output that Phase 0 changes, and it vendors 1,750 lines of CSS and JS. Not needed: initializing git in the target, fixing `REPO = HERE.parents[1]`, version stamping, pinning `0b2a84f`, or porting the test. That is a new project's setup for a tool with no consumer. **Smallest version:** copy the folder to `embed-graph-vis` untouched (or leave it in git history), then delete `tools/visualization/`, `tests/tools/` and `tools/__init__.py`, and fix `CONTRIBUTING.md:71-72,79-81`. | Must land before the first loader-output change. That is the only ordering constraint. |
| **REPO-3** | One public-surface table in `api.md` plus a parity test against `__all__` | **keep, reduced** | Real and cheap. It also replaces UX-7's "fix stale import lists", because a test enforces them from then on. Drop "extend `public_api.py` to touch every export". The typing journey covers journeys, so say so in one line. Write the test when D8 lands, and let CORE2's new exports update the table as they land. | Absorbs the stale-list part of UX-7. |
| **REPO-4** | Tests must not import `benchmarks/`; drop `pythonpath = ["."]` | **keep, reduced** | Real: a benchmark refactor can break a correctness test, and CORE2-1 is about to rewrite `graph_loading.py`. **Smallest version:** move `fixture` and `assert_cardinality` to `tests/support/scale.py`, have the benchmark import from there, and remove `pythonpath` once `tests/tools` is gone. Don't build a `tests/support/` framework. | Before CORE2-1 touches `graph_loading.py`. |
| **REPO-5** | Give each docs topic one home (install, dev commands, tabular semantics) | **keep, reduced → DOCS-1** | Real: AGENTS.md makes every duplicate a maintenance cost. But CORE2 rewrites contract, tabular and api content, so consolidating before CORE2 is wasted work. Fold it into **one end-of-roadmap docs pass (DOCS-1)** with TAB-9, UX-7 and CORE2-14. | Absorbs TAB-9, UX-7 and CORE2-14. Runs after CORE2-9, which generates the column reference. |
| **TAB-9** | Restructure `tabular.md`; generated column reference | **superseded by DOCS-1 / CORE2-9** | Its "generated column reference" now comes from CORE2-9's schemas, since TAB-5 is superseded. The prose move belongs in the single docs pass. | None beyond DOCS-1. |
| **UX-7** | Task index, diagnostics map, label recipe, stale lists | **superseded by DOCS-1 + REPO-3** | It is scheduled in Phase 1, before CORE2 rewrites the docs it edits, so the work would be done twice. The stale-list fixes become REPO-3's parity test. The task index and label recipe go into DOCS-1. | Removes docs work from Phase 1. |
| **CORE2-14** | Docs for the source-value store, generated level and parser reference, example | **superseded by DOCS-1 (reduced)** | Keep the `contract.md` "Source values" section, `examples/source_values.py` (executed by REPO-6), and docstrings on new members, which AGENTS.md already requires. Drop the separately *generated* level and parser reference: `COLUMN_MAP` and the parser registry are the reference. If a table is wanted, generate it once with the CORE2-3 generator rather than adding a second generator. | Docstrings land with each CORE2 commit; the rest goes in DOCS-1. |
| **REPO-6** | Per-block docs test; run every `examples/*.py`; document the fence rule | **keep, reduced** | Real: the docs will be rewritten (DOCS-1), and per-block ids make failures readable. `tabular_views.py` never runs. Do the per-block parametrization and the examples test, plus a one-line fence rule in CONTRIBUTING. Drop renaming `researcher_journeys.py`. | Land before DOCS-1 so the rewritten docs are tested. |
| **REPO-7a** | Normalize `Unreleased`, add the migration-table skeleton, backfill #20–#38, set version `0.4.0.dev0` before the first ◆ commit | **keep, reduced** | The version bump to `0.4.0.dev0` is real and costs nothing (it closes REPO-13). The "skeleton before first ◆" gate and normalizing the old text in Phase 0 are ceremony: there is one maintainer, ◆ commits are granular and tagged in their messages, and the table can be compiled at release from `git log`. **Smallest version now:** the version bump, plus a rule that each ◆ commit appends one line under an `Unreleased › Migration (draft)` heading. Normalization and backfill move to REPO-7b. | Removes the Phase 0 step-2 ordering gate. D3 and later can start immediately. |
| **REPO-7b** | Release: date, tag, version strings, verification recipe | **keep, reduced** | Real. Replace the six hard-coded `0.3.1` strings with no version (point to the tag list), or add one test that reads `pyproject.toml`. Pick one, not both. Run the reduced §4.7 recipe. Tag `v0.4.0`. Then bump curation's pinned SHA, which is the only real downstream step. | End of the roadmap. |
| **REPO-8** | Shared row builders across `tests/loading/` | **drop** | Cosmetic (severity low in the review), and CORE2-5 to CORE2-7 rewrite the loader and most of its tests. Add a shared builder only when a new CORE2 test wants one. | Removed from Phase S. |
| **REPO-9** | Merge over-split test files; create `tests/tabular/` | **drop** | Cosmetic. The suite runs in 5 s and the layout works. CORE2 reshapes the tests anyway. Moving `test_tabular.py` can happen opportunistically when CORE2-9 touches it. | Removed from Phase S. |
| **REPO-10** | `pyproject`: pandas extra, explicit dev deps, urls and classifiers, drop `pythonpath` | **keep, reduced** | Declare `numpy` and `typing-extensions` in the dev group (2 lines). Drop `pythonpath` with REPO-4. The pandas extra is TAB-11, another reviewer's item. **Drop urls and classifiers:** the package is git-only and cannot go to PyPI while it uses a direct reference, so the metadata has no reader. | Fold into the CORE2-11 `pyproject` commit. |
| **REPO-11** | Remove the personal catalog path; name `embed-context` provenance | **keep, reduced** | A real but tiny problem. Replace the path with `<catalog-set.json>` and add one CONTRIBUTING line. CORE2-3 adds `tools/generate_column_map.py` with the same catalog dependency (O-7), so document both generators in that one line. | Do it with CORE2-3. |
| **REPO-12** | Move the policy from AGENTS.md to CONTRIBUTING; slim AGENTS.md | **drop** | For a one-maintainer repo that is developed mostly with agents, AGENTS.md is the operative policy. Moving it only causes churn. The one required edit is the 3.9 bullet (`AGENTS.md:25`), which CORE2-11 already owns. Maintainer (2026-11-24): AGENTS.md stays the policy document. Other correctness edits to it are allowed, but each one needs the maintainer's approval before it is committed. | None. |
| **REPO-13** | Delete stale local `dist/`; `.dev` version after release | **keep, reduced** | Run `rm -rf dist/` locally, with no commit. The `.dev` version is part of REPO-7a. | None. |
| **D7b / Q1** | Rename `label_pipeline_loading.py` to `projection_workload.py`; cut ELP sections; update `benchmarks/README.md:3-6` | **keep, reduced** | Q1 is decided, so the "if Q1 is declined, port the flags" fallback is moot; delete it from the plan. The "after Q1, before Phase S" gate is moot too. One commit with REPO-1, any time. | No gating. Also moots the Phase S "wide-MagView benchmark" bullet (below). |
| **Phase S: wide-MagView benchmark bullet** | Add a `--wide` loading benchmark | **superseded by Q1** | `--wide` already exists in the kept `label_pipeline_loading.py`, which becomes `projection_workload.py`. | Remove the bullet. |
| **Phase structure (0/1/S/2/3/4)** | Six phases with a strict order: correctness → additive UX → goldens → internal consolidation → breaking → hygiene | **keep, reduced** | The phases exist to stage observable changes across releases and to keep Phase 2 "outputs unchanged". Everything ships in **one** 0.4.0 with no stubs, so staging between 2 and 3 buys nothing; only real dependencies matter. Goldens placed *after* Phase 0 and Phase 1 waste the best evidence: the ◆ fixes would land without a before-and-after snapshot. The Phase 1 docs work and C1 bindings are redone by CORE2. **Replace with four stages** (§3): **A** housekeeping and goldens → **B** correctness and decided behavior → **C** CORE2/ID core → **D** docs and release. Items keep their own dependency edges (D2 → LOAD-1, CORE2-2 → 7, and so on). | Goldens move to the front. Phase 3 items move to wherever their dependencies allow. Phase 4 hygiene mostly moves to A. |
| **Phase S: golden tests** | All 20 schemas; `records()` of every table for fixtures (a), (b) partition and (c) `Selection`; `to_dict` of the fixture, `pop` and partition graphs; `validate` codes; loader issue codes and addresses | **keep, reduced** | This is the one piece of process that protects a real risk: CORE2-5 to CORE2-7 are L-effort loader rewrites promised as "golden-equal". **Smallest version:** one synthetic fixture with the edge rows (unkeyed, invalid accession, ambiguous, unresolved pathology), and one JSON snapshot holding, per table, `records()` in column order (which already pins the schemas), plus `report.issues` (code, severity, address) and `validate` codes. Add an `--update-goldens` flag. Add CORE2-1's typed-attribute snapshot to the same file. Drop (c), the `Selection` equivalence; a plain test does that. Drop the partition and `pop` `to_dict` snapshots unless CORE-2's index rewrite survives the other necessity passes. | Must land **before** the first ◆ correctness fix (stage A), so each ◆ commit carries its golden diff. |
| **P2** | The six original reviewers re-check the whole plan after CORE2 and ID | **drop** | Its stated purpose, re-checking Phases 0, 1 and 3 against the new model, is what this necessity pass does. Six more sign-offs on a design the maintainer has already decided would mostly repeat what is known, and the history (§7: three rounds) shows diminishing returns. Remaining risk is implementation risk, which goldens, tests and the release verification run catch better. **Replacement:** the lead merges the necessity-pass outputs into one revised roadmap, and the maintainer reads it. At most one fresh reviewer does a consistency read of that single document, and only if the maintainer wants it. | Removes a blocking step before implementation. Implementation can start with stage A now. |
| **§4.1 Migration table** | Columns kind, old, new, action and item id; every documented import path; private names used downstream | **keep, reduced** | Real need, but small. Maintainer (2026-11-24): no one reads the CHANGELOG except to migrate downstream projects. So the migration table *is* the 0.4.0 entry, written for whoever migrates curation and the label pipeline, not as release prose. Columns: kind, old, new, action, **silent (y/n)**. Item ids may stay in a final column, but they mean nothing to users. Import rows: only names that actually moved, checked against curation's real imports (root exports, `core.primitives`, `sources.embed.columns.resolve_columns`). Don't enumerate every documented specialist path whether or not it changed. Compile it at release from the ◆ draft lines (REPO-7a). | Replaces §4.5's separate section. |
| **§4.2 Per-table schema diff and per-entity `to_dict` diff, generated from goldens** | Generated artifact at release | **drop** | CORE2 appends many columns and adds `source_values`, so a generated diff would be long and nobody would read it. Each ◆ commit's golden diff in git is the full record. The migration table gets one "schema" row per table that gains or loses columns. | Removes release-time tooling. |
| **§4.3 Key encodings with before/after examples** | `record_key` (D4), LOAD-1 `entity_key` | **keep, reduced** | One migration row each, with one example in the "new" cell. No separate section. | None. |
| **§4.4 Issue-code table, generated from the LOAD-6 registry and tested for coverage** | Old→new codes and severities | **keep, reduced** | A test that every emitted code is in the registry is real; it belongs to LOAD-6, not to the CHANGELOG. The old→new table is printed once at release from the registry. Don't add a test that checks the CHANGELOG. | The coverage test belongs to LOAD-6. |
| **§4.5 Silent-changes list with symptom, affected tables and how to restore** | A separate list of about 12 entries | **keep, reduced** | Flag them with the "silent" column in §4.1 instead of keeping a separate section. Drop "how to restore": with no stubs, the only restore is pinning 0.3.1. Prune what is moot: <ul><li>the D2 note "on 3.9 and 3.10 projection newly accepts `YYYYMMDD`" (moot under the 3.12 floor);</li><li>the D2 note about 3.11+ extended ISO forms (still true; keep one line);</li><li>the CORE2-10 `"dicom-pixel"` row (Q-A4 withdrawn).</li></ul> | Corrects `core-model-redesign.md` §11. |
| **§4.6 Rebuild instruction** | "Rebuild graphs from source; do not refresh old graphs; do not load 0.3.x pickles" | **keep** | One sentence that prevents a real silent failure (LOAD-1 duplicates on refresh). | None. |
| **§4 Pickle policy** | A pickle is valid only for the version that wrote it | **keep** | One documentation sentence (UX-8). | None. |
| **§4.7 Verification recipe** | Load one snapshot under 0.3.1 and 0.4.0; compare per-table row counts and natural-key sets against the expected shifts | **keep, reduced** | This is the only real-data check of the whole refactor. **Smallest version:** one script that the maintainer runs once on the server, on one release. For each version it reports per-table row counts, issue counts by code, peak memory and load time, so CORE2-1's server measurement and the O-11 budget check fold in. Compare natural keys only for procedures (LOAD-1) and images. Output is aggregate only, like the audit. | Merges with CORE2-1's server measurement, which saves one server session. |
| **§4.8 Backfill #20–#38** | Normalize the existing 238-line `Unreleased` into the migration table | **keep, reduced** | Do it at release (REPO-7b), not in Phase 0. Add migration rows only for the breaking items (finding-number split, registry tumor split, `unresolved` schema append). Move the benchmark figures to a link. Don't rewrite or normalize the narrative sections: no one reads them except to migrate, so they stay as they are under the 0.4.0 heading. | Moves from Phase 0 to release. |
| **CORE2-1** | Typed-attribute snapshot; 150-column × 100k memory and time benchmark; one server measurement | **keep, reduced** | The snapshot joins the single golden file (above). The synthetic benchmark is real because O-11 sets a budget (≈4 GB per million images), but add it as one case in `graph_loading.py` after REPO-4, not as a new harness. The server measurement folds into the §4.7 release run. A mid-way run is needed only if the synthetic number exceeds the budget. | Snapshot in stage A; benchmark before CORE2-2; server figure at release. |
| **CORE2-11** | Python 3.12 floor: `requires-python`, CI matrix, mypy `python_version`, AGENTS.md, docs, CHANGELOG row | **keep** | Decided and needed (mammo-aligner). Smallest version: `requires-python = ">=3.12"`, matrix `["3.12", "3.13"]`, mypy `python_version = "3.12"`, `AGENTS.md:25`, `CONTRIBUTING.md:11`, and one migration row. **Drop** the optional modernization pass. **Moots:** the D2 "identical on 3.9–3.13" requirement (keep the explicit grammar; test on 3.12 and 3.13 only); the tabular-feedback 3.9-vs-3.12 `_date` bug, as a bug class; the §4.5 3.9/3.10 note. The paired curation change is curation's item, so record it there rather than in this plan. | First in stage A. Unblocks CORE2-10 and PEP 695 in CORE2-4. |
| **Release split (M1)** | Whether the #20–#38 changes and the Phase 0 fixes should ship before CORE2 | **keep (decided: single 0.4.0)** | Maintainer answer, 2026-11-24: keep a single 0.4.0, with no interim release after stage B. Stage A's goldens and the per-commit draft migration lines keep the larger backfill and the verification diff manageable. | REPO-7b runs once, at the end of stage D. The verification run compares 0.3.1 with the final 0.4.0. |

## 3. Recommended sequence to 0.4.0

Prerequisite: the lead folds the necessity-pass outputs into one revised
roadmap. P2 does not run.

**Stage A: housekeeping and goldens.** No observable behavior changes. Start
now; this stage does not need the audit.

1. CORE2-11 (3.12 floor) together with REPO-10's dev dependencies, and
   `0.4.0.dev0` (REPO-7a/13).
2. D7a: delete `tools/visualization`, `tests/tools`, `tools/__init__.py`;
   fix CONTRIBUTING.
3. D7b + REPO-1 + Q1: delete `experiments/` and `profile_elp_inputs.py`; rename
   to `projection_workload.py`; cut the ELP text.
4. REPO-4: move the scale fixture to `tests/support/`; drop `pythonpath`.
5. Goldens: one fixture, one JSON snapshot covering records, issues, validate
   and typed attributes, with `--update-goldens`.
6. REPO-6: per-block docs test and run all examples.

**In parallel: the audit.** CORE2-0 and ID-1 land their audit extensions. The
maintainer then runs `embed_coverage_audit.py` once. Its output is needed only
before CORE2-3 (column map) and CORE2-8 (which parsers to add).

**Stage B: correctness and decided behavior.** Each ◆ commit carries its golden
diff and one draft migration line.

- The Phase 0 items: D3, D2 dates, LOAD-3/1/2, LOAD-6 part, UX-2, UX-8a/b,
  CORE-12, UX-4a/b, I-7.
- The Phase 3 decisions whose dependencies are already met: D1, D4, D5, D6.
- Whatever survives the other necessity passes from Phase 1.

**Stage C: the CORE2/ID core.**

1. The CORE2-1 synthetic memory case.
2. CORE2-2 → 3 (+ REPO-11) → 4 → ID-4..6 → 5 → 6 → 7, then 8, 9 and 10.
3. The remaining Phase 2 and 3 items, in their own dependency order.
4. REPO-3 parity test once D8 lands. New exports update the `api.md` table as
   they land.

**Stage D: docs and release.**

1. DOCS-1, the single docs pass covering REPO-5, TAB-9's prose, UX-7's task
   index and label recipe, and CORE2-14's contract section and example.
2. REPO-7b:
   - compile the migration table from the draft lines, including the
     #20–#38 backfill and the issue-code table printed from the registry;
   - fix the version strings;
   - run the server verification script once, on 0.3.1 and 0.4.0, with
     memory;
   - tag `v0.4.0`;
   - bump curation's pinned SHA.

**Afterwards:** CORE2-13 and modalities, in the Q9 order.

**Is P2 still worth doing?** No. Its scope is covered by the necessity passes,
and its remaining value is lower than its cost: six sessions and a blocking
round. Implementation risk is better caught by the stage-A goldens and the
release verification run. If the maintainer wants a second opinion, have one
fresh reviewer read the single merged roadmap for internal consistency only.

## 4. Maintainer questions (all answered 2026-11-24)

1. **M1. Release split.** Keep a single 0.4.0.
2. **Who reads the CHANGELOG?** No one else. Its only job is to inform
   downstream projects about migration. So the 0.4.0 entry is the migration
   table (§4.1) plus the rebuild and pickle sentences. The old narrative text
   stays as it is, and no release prose is added.
3. **D7a.** Approved. Delete `tools/visualization` here and copy it to
   `embed-graph-vis` as-is, with no git init, re-pinning or test port.
4. **Server time.** Approved. One release-time server run covers both the
   0.3.1-vs-0.4.0 verification and the CORE2-1 memory measurement.
5. **CI matrix.** `3.12` + `3.13`.
6. **REPO-12.** AGENTS.md stays the policy document. The 3.9 bullet is
   amended in CORE2-11. Other correctness edits to AGENTS.md are allowed, but
   each one goes to the maintainer for approval first.

---

Short version: drop P2 and the cosmetic test and policy moves. Capture goldens
first, so each ◆ commit documents itself. Merge four docs items into one end
pass. Compile one migration table with a "silent" flag at release, and fold
the real-data check and the memory measurement into one server run.
