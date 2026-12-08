# EMBED Data Graph loading measurements

For graph construction plus a 17-table DataFrame projection on wide MagView and
registry rows, see the [projection workload](projection-workload.md). It records
where loading and projection time go and which data properties matter.

Measured 2026-09-23 against `b180feb` on branch `refactor/catalog-alignment`.
Python 3.13.11, macOS-26.5.1-arm64-arm-64bit-Mach-O.

```bash
uv run --frozen python -m benchmarks.graph_loading --base 100 --repeats 3
```

Each patient contributes six input rows: four repeated finding/procedure MagView
rows, one image row containing two equal ROI slots, and one registry entry.
Expected objects per patient: one patient, one exam, two findings, two procedures,
two pathology bundles, one image, two ROIs, and one registry entry (12 total).
Edges count actual parent associations once, including exam/registry edges, plus
each reciprocal linked-exam pair once. The last exam has no linked successor.

| Patients | Rows | Objects | Edges | Full load (s) | Peak bytes | Retained bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 600 | 1200 | 1399 | 0.1417 | 2,911,270 | 1,799,046 |
| 200 | 1200 | 2400 | 2799 | 0.2830 | 5,671,470 | 3,368,498 |
| 400 | 2400 | 4800 | 5599 | 0.5725 | 11,298,958 | 6,506,690 |

| Patients | Fixed-patient update (µs) | One-patient subset (ms) | Batched load (s) | Late registry resolution (ms) |
|---:|---:|---:|---:|---:|
| 100 | 17.26 | 0.426 | 0.0283 | 0.502 |
| 200 | 17.29 | 0.439 | 0.0578 | 1.051 |
| 400 | 17.63 | 0.476 | 0.1175 | 2.021 |

All values are medians of three repetitions. Full loads use `tracemalloc`; input
fixture construction is excluded from both time and memory. Retained memory is
measured after loading; peak includes transient load allocations. Other operations
are timed without tracing, so their absolute timings are not directly comparable
to the traced full-load column. Fixed updates average 50 same-patient refreshes per
repetition; subset setup uses prebuilt slices. Deferred resolution excludes graph
construction and times only the later registry input.

Full-load time and memory grew linearly (doubling ratios 2.00× and 2.02×).
Fixed-patient update time stayed near 17 µs as unrelated data quadrupled, because
updates touch only the indexes of the changed entity. Compared with the 0.1.0
graph at `664b4e2`, full loads are about 20% faster and retain about 35% less
memory for the same objects and edges. Timing is diagnostic, not a CI threshold.

Batches contain 25 complete patient groups. A refresh invocation is one snapshot:
callers must assemble all rows for a repeated semantic grain before applying it.
Arbitrarily splitting one object across refresh calls changes the snapshot and is
not a streaming merge. Full and batched cardinalities are checked at every size.

These are synthetic scale results, not qualification on the full private EMBED
dataset, real pixels, or every source schema. Representative private-data testing
requires data supplied through an authorized path. Registry measurements cover
the default patient/registry-ID mapping; optional payload mappings were not measured.

## Tabular projection measurements

Measured 2026-11-09 on the #20/#21 implementation, Python 3.13, macOS arm64:

```bash
uv run --frozen python -m benchmarks.tabular_projection --sizes 100 200 400
```

| Patients | Input rows | Load (s) | Exam records (s) | All tables (s) | Output rows | Retained bytes | Peak bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 600 | 0.165 | 0.023 | 0.374 | 16,099 | 7,426,531 | 11,582,541 |
| 200 | 1,200 | 0.310 | 0.045 | 0.699 | 32,199 | 9,349,253 | 17,694,331 |
| 400 | 2,400 | 0.648 | 0.090 | 1.344 | 64,399 | 18,467,139 | 35,143,168 |

One diagnostic run per size, with tracemalloc enabled for all timed stages;
input construction and pandas import are excluded. Retained/peak bytes include
the graph, exam records and every output DataFrame. First-size initialization
allocations affect memory, so these are not per-row allocation estimates.
Supplementary scalar values account for most output rows. Exam-only requests
avoid constructing those tables. Projection time approximately doubled with each
size in this fixture; sorting is O(n log n), with linear traversal and storage.
This is synthetic evidence only, not a full private-data benchmark or a timing
threshold. No million-row performance claim follows from these measurements.

### Images table on wide rows (#53)

`--wide-images ROWS` also times `graph.table("images")` on `ROWS` image rows
padded to each of `--wide-columns` physical widths (default 10, 150 and 300).
The default fixture carries only a few image columns, which hid a per-row cost
that grew with the width: `alignment` read nine raw columns per image, and each
read merged every column of the row. Time per row should stay flat across
widths.

```bash
uv run --frozen python -m benchmarks.tabular_projection --sizes 100 --wide-images 20000
```

Measured 2026-12-08, Python 3.13, macOS arm64, 20,000 rows:

| Physical columns | Before (µs/row) | After (µs/row) |
|---:|---:|---:|
| 10 | 32 | 30 |
| 150 | 148 | 28 |
| 300 | 273 | 28 |

The `values` table and the projection peak memory from #53 are not covered by
this case: their per-row cost did not depend on width in this fixture, so they
need a profile on the full private load.

## Wide image rows (memory budget)

`--wide-images ROWS` adds one case. It loads `ROWS` image rows padded to
`--wide-columns` physical columns (default 150), as in full V1c metadata, and
reports load time and peak and retained memory per image. The 0.4.0
source-value store keeps every column, and its budget is about 4 GB per
million images.

```bash
uv run --frozen python -m benchmarks.graph_loading --base 100 --repeats 1 --wide-images 100000
```

Baseline before the store: 2,000 rows × 150 columns retained about 2.2 KB per
image, because unbound columns are dropped. Measured on Python 3.13, macOS,
arm64.
