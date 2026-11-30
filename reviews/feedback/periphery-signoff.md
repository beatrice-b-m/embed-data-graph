OBJECT

Periphery reviewer, sign-off on revision 2 of `reviews/README.md`.

The following are applied correctly, and I accept them:
- Q1's framing and its keep/delete lists.
- REPO-7a/7b.
- Phase S, which comes after Phase 1 but before Phase 2; that is acceptable.
- The REPO-10 remainder.
- The REPO-5 + TAB-9 direction rule.
- The D8 `Selection` export landing with REPO-3 in Phase 1.
- The long-history index.
- The coordinate-system document moving with D3; `docs/README.md:14` is its only inbound link.
- The version-string checklist.
- The restated TAB-1 gain.

I also accept the §7 resolutions for periphery #1 (raised as Q1) and #11 (`source_y_max`/`source_x_max` keep their names).

I object on two ordering conflicts that revision 2 introduced. Both fixes are mechanical.

## Blocking points

1. **§5 Phase 0, steps 2–3: D3 lands before the migration table exists.**
   - **Problem:** step 2 (D3, ◆) comes before step 3 (REPO-7a). §4 says "each surface-changing commit adds its own row in that same commit". D3 cannot do that, because the migration table is created one commit later. D3 is the largest removal in the release: `imaging/landmarks.py`, `MammogramImage.landmarks`, `add_landmark`, `breast_geometry`, `ContinuousAnatomicalPosition` and a document.
   - **Fix:** reorder Phase 0 as follows:
     1. D7 (the vis part; see point 2).
     2. REPO-7a.
     3. D3.

     Steps 4 onward stay as they are. In §4, change "The skeleton is created first (REPO-7a, Phase 0)" to "The skeleton is created before the first ◆ commit (REPO-7a, Phase 0 step 2)".

2. **§3 D7 and §5 Phase 0 step 1: the first step depends on an open question, and two later items have no fallback if Q1 is declined.**
   - **Problem:**
     - Step 1 runs "D7 move and delete" first. Whether D7 deletes `benchmarks/label_pipeline_loading.py`, and how `label-pipeline-loading.md` is cut and renamed, are still open under Q1. So step 1 cannot be finished as specified.
     - Only the vis move actually has to run first; the vis test pins loader output.
     - Phase 2.7's long-history index says "benchmark with `--visits 300`", and Q1 cites TAB-6's guard as `--compare-views`. Both flags exist only in `label_pipeline_loading.py`.
     - Phase S already gives `--wide` a fallback ("either in `projection_workload.py` (Q1) or ported into `graph_loading.py`"), but these two flags have none.
   - **Probe:** `grep -n add_argument benchmarks/label_pipeline_loading.py` shows `--visits` (:155) and `--compare-views` (:163). Neither `graph_loading.py` nor `tabular_projection.py` has either flag.
   - **Fix:** split D7 in §3 and in Phase 0.
     - **D7a, Phase 0 step 1 (no Q1 dependency):**
       - Move `tools/visualization/` and `tests/tools/test_graph_assembly.py` to `embed-graph-vis`, with the fixes already listed in §3.
       - Delete `tools/visualization/`, `tests/tools/` and `tools/__init__.py`.
       - Update `CONTRIBUTING.md:71-72` (the `tests/tools/` bullet) and `CONTRIBUTING.md:79-81` (the "Figures and pages … `tools/visualization/`" paragraph). The line numbers currently in §3 (`80-81,89-91`) are wrong. They came from my revision-1 feedback, and my error there.
     - **D7b, after Q1 is answered and before Phase S:**
       - Delete `benchmarks/profile_elp_inputs.py` and `benchmarks/experiments/`.
       - Cut the ELP sections of `label-pipeline-loading.md`, which also removes its links to those two paths.
       - Update `benchmarks/README.md:3-6`, and `CHANGELOG.md:11` (the link to the document) inside the REPO-7a skeleton.
       - If Q1 is **kept**: rename the script and document as Q1 states.
       - If Q1 is **declined**: first port `--wide` and `--visits` into `benchmarks/graph_loading.py`, and the batched-vs-per-table `--compare-views` equality check into `benchmarks/tabular_projection.py`. Then delete the script. Change Phase 2.7's "`--visits 300`" to name whichever module holds the flag.

SIGN OFF is conditional only on these two reorders. No other blocking issues.
