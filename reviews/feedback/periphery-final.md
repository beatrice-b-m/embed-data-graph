CONFIRM

Periphery reviewer, final check of revision 2.1 of `reviews/README.md`:

1. **Phase 0 order is correct.** The steps run D7a (step 1), then REPO-7a (step 2), then D3 (step 3, ◆). §4:130 now says the skeleton is created "before the first ◆ commit".
2. **The D7 split is correct.**
   - §3 D7 splits the decision into D7a and D7b. D7a has no dependency on Q1.
   - The `CONTRIBUTING.md` references are now `:71-72` and `:79-81`, which match the file at `0b2a84f`.
   - D7b runs after Q1 is answered and before Phase S. It updates `benchmarks/README.md:3-6` and the `CHANGELOG.md` link. REPO-7a has already run by then, so that link lives in the new skeleton.
   - The fallback for a declined Q1 is spelled out: port `--wide` and `--visits` into `graph_loading.py` and `--compare-views` into `tabular_projection.py`, then delete the script.
   - D7b is the first bullet of Phase S.
   - Phase 2.7 (README.md lines 314–315) names the benchmark as "whichever module holds that flag after D7b".
3. **The other sign-off fixes in §7 do not conflict with the periphery area.** They are the D6 base-class step, D1's `ValueError`, the naive-UTC return in D2, Phase 2 step 4a, LOAD-3 landing before LOAD-1, the `to_dict` diff, and the TAB-1 timing correction.
