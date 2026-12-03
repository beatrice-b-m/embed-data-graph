# Projection workload: where loading time goes

This records measurements of graph construction and of projecting 17 tables to
DataFrames. That is the workload of a clinical label pipeline: one
`load_embed` call over MagView and registry rows, followed by one `table` call
per requested table. The fixtures are synthetic. The script is
[`projection_workload.py`](projection_workload.py).

The measurements were taken on revision `125b5c4`, before the two
optimizations later landed as commits `d774ed3` (reuse normalized rows during
graph construction) and `49420b0` (project only the requested rows and
diagnostics). Environment: macOS 26.6, Apple M5 with 24 GB RAM, Python
3.12.15, pandas 3.1.1 and PyArrow 26.0.1.

On 96,000 synthetic MagView rows and 1,600 registry rows, graph construction
took 12.60 s and the 17 DataFrames took 13.34 s. With both optimizations those
became 10.07 s and 5.49 s. Across repeated runs of the whole load and
projection, the median time fell from 26.35 s to 16.01 s and the median peak
RSS rose from 1,666 to 1,857 MiB (these figures were in the changelog until
0.4.0).

## Repeated projection and serialization

At 96,000 rows, `issues` took **5.05 s**, `unresolved` took **2.61 s** and
`unresolved_values` took **2.64 s**. Together they consumed **77% of all
projection time**. The run had 9,600 unresolved records, 91,200
unresolved-value rows and 19,200 projected issue rows.

Before `49420b0`, each of these three calls walked every unresolved record:

- it flattened the record's fields;
- it serialized the address and contents to make occurrence keys;
- it built both unresolved output tables;
- it serialized the records again to match diagnostic addresses.

Unresolved clinical records carry their full source-row payload. The `issues`
call also normalized and retained rows for every entity grain to discover date
diagnostics.

In a separate 6,000-row function profile:

- 17 calls to `project` used 2.94 s of the 2.99 s profiled projection;
- canonical key encoding consumed 1.49 s cumulatively;
- there were 900 calls to `UnresolvedClinicalRecord.to_dict` for 300
  unresolved pathology records;
- the final pandas conversion used 0.052 s.

`49420b0` builds only the requested rows, and serializes an unresolved payload
only when an issue at that address needs matching. It reduced projection time
by **59%** without changing keys, ordering, dtypes or issue associations.

## Building the graph from wide DataFrames

Before `d774ed3`, graph construction made several passes over the same rows.
It converted DataFrames to record dictionaries, made read-only row snapshots,
copied mappings again, and projected MagView into patient, exam and finding
groups. It then reconciled their fields and applied procedures, pathology,
registry links and patient claims.

| Operation in the 6,000-row graph profile | Cumulative seconds |
|---|---:|
| Entire profiled `load_embed` | 2.573 |
| Finding loading | 0.632 |
| Clinical adapter, including associations | 0.599 |
| Exam loading | 0.393 |
| Input materialization | 0.349 |
| Patient loading | 0.325 |

In the same profile:

- field reconciliation (`_combine_fields`) was called 11,700 times and used
  0.596 s;
- identifiers were normalized 171,501 times;
- DataFrame `to_dict` used 0.309 s;
- fresh entity registration took 0.082 s.

`d774ed3` reuses the normalized row mapping across adapters, and takes a few
other shortcuts. Together they reduced graph time by **21%** at 6,000 rows,
from 0.775 s to 0.608 s.

## Which properties of the data matter?

The default synthetic shape has:

- three exams per patient and two MagView rows per exam;
- sparse procedure and registry evidence;
- one unkeyed assessment and one incomplete pathology record every ten exams.

The wide CSV includes the default mapped clinical columns, with unpopulated
columns supplied as null, and pads to 152 physical columns. The narrow CSV
includes only the 23 generated fields.

| Workload | MagView rows | Unresolved records | Read (s) | Graph (s) | 17 tables (s) |
|---|---:|---:|---:|---:|---:|
| Wide, 250 patients | 1,500 | 150 | 0.007 | 0.187 | 0.233 |
| Wide, 1,000 patients | 6,000 | 600 | 0.023 | 0.771 | 0.848 |
| Wide, 4,000 patients | 24,000 | 2,400 | 0.090 | 3.132 | 3.377 |
| Narrow, 1,000 patients | 6,000 | 600 | 0.005 | 0.472 | 0.622 |
| Wide, complete identities | 6,000 | 0 | 0.023 | 0.752 | 0.353 |
| Wide, incomplete evidence every second exam | 6,000 | 3,000 | 0.024 | 0.809 | 2.850 |

These are three-process medians on revision `125b5c4`. At a fixed shape, graph
and table time grew roughly in proportion to cohort size. At a fixed row count,
changing completeness moved projection time by a factor of eight.

**Sentinel accessions can multiply memory use.** In the wide, fully keyed
6,000-row fixture, we set `acc_anon` to `"999"` on both rows of every twentieth
exam (300 rows). This produced 600 unresolved records and 26,100
`unresolved_values` rows.

- That one DataFrame occupied **128.2 MiB**.
- Its `record_key` column alone took **126.3 MiB**, and averaged **5,068
  characters per row**.
- The process peak was 543 MiB, against 211 MiB for the fully keyed control.

The 0.4.0 roadmap (D4) replaces this key with a fixed-length digest.

**Long patient histories expose a different bottleneck.** With 3,000 exams and
6,000 MagView rows held fixed, graph time was **0.74, 0.87, 1.50 and 2.34 s**
at 3, 30, 150 and 300 exams per patient. At 300 visits, 21,000 observation
insertions or replacements scanned the existing observations, and called the
context accessor **44.1 million times**. That accounted for 3.32 s of a 5.83 s
profile.

**Batching the 17 tables.** On revision `125b5c4`, projecting the 17 names in
one pass reduced table time:

- from 0.840 s to 0.374 s at 6,000 rows;
- from 13.22 s to 6.03 s at 96,000 rows.

On current code, warm runs show a 16–19% gain, because most of the original
gain landed with `49420b0`. Since 0.4.0 the batch is the public
`graph.tables(names)` call (TAB-1), which `--compare-views` and `--batch-only`
now measure.

## Reproduce

Run these from the repository in an editable installation with pandas
available:

```bash
python -m benchmarks.projection_workload --patients 1000 --compare-views
python -m benchmarks.projection_workload --patients 1000 --profile graph
python -m benchmarks.projection_workload --patients 1000 --profile views
python -m benchmarks.projection_workload --patients 1000 --incomplete-every 0
python -m benchmarks.projection_workload --patients 10 --visits 300 --incomplete-every 0
```

Notes on the options:

- **Fixture generation.** It runs before the stage timers, but by default
  resident memory includes it.
- **Isolating process peaks.** Pass prewritten CSVs with `--magview` and
  `--registry`.
- **Checking batched results.** `--compare-views` asserts that
  `graph.tables(VIEWS)` equals the per-table frames.
- **Timing or memory comparisons.** Use separate processes, with and without
  `--batch-only`.
