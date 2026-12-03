# Tabular projection

Flat tables of the graph for analysis. Every table's columns, types and key
are in the generated [column reference](columns.md); this page says which
table answers which question and the rules all tables share. Runnable
examples are in the [user guide](user-guide.md#flat-tables-for-analysis).

## Quick start

- `graph.records(name)` returns flat dictionaries and needs no pandas.
- `graph.table(name)` returns one pandas DataFrame (install the `pandas`
  extra).
- `graph.tables()` returns all 21 tables from one snapshot;
  `graph.tables(names)` returns only those, faster than one `table` call per
  name.
- `graph.select(...)` returns a selection with the same methods.
- `graph.table_schema(name)` returns an immutable `TableSchema(name, columns,
  key)` that does not depend on the data present.

`embed_data_graph.core.tabular.TABLE_NAMES` lists every name in `tables()`
order, and `TableName` is the matching `Literal`. An unknown name raises
`ValueError` listing them. `records`, `table` and `tables` also take
`source_columns=` and `spaces=` (see [Raw source columns](#raw-source-columns)).

## Which table answers my question

| Family | Tables | One row per | Use it for |
|---|---|---|---|
| Grain | `patients`, `exams`, `findings`, `procedures`, `pathology`, `registry`, `images`, `rois` | registered entity | typed facts about each entity |
| Supplied links | `exam_registry`, `exam_links`, `exam_patients`, `procedure_findings`, `procedure_exams`, `pathology_procedures`, `pathology_findings`, `pathology_exams` | supplied relationship | many-valued relationships, as the source gave them |
| Resolved link | `exam_pathology` | exam and pathology result | an exam's pathology without a manual join |
| Values | `values` | scalar leaf of a nested field | collections and records the grain columns leave out |
| Unresolved | `unresolved`, `unresolved_values` | source record without a complete identity | rows the graph could not key (see the [contract](contract.md#incomplete-contacts-and-contested-ownership)) |
| Issues | `issues` | load diagnostic | what went wrong while loading |

**Grain tables** hold one row per registered entity, including ancestor
context in partitions. `incomplete` marks a missing resolved parent or owner,
or pathology without a procedure date or side in its identity; it does not
certify clinical completeness. `exams.patient_id` is ownership; a source claim
is never promoted to ownership by projection. `findings.source_finding_number`
is set only when repeated source numbers were split by side, and
`finding_number` is then the opaque graph number. `registry` holds keyed
tumor records; `registry_id` is the nullable group ID MagView points at. In
`images`, `alignment_chest_wall` and `alignment_superior` are the stored-frame
edges from `image.alignment`; `unknown` is an expected value, and MR images
are null.

**Supplied link tables** contain only relationships the source supplied,
unique on `(source_key, target_key)`. Target keys use the target grain's
`entity_key` encoding and stay present when that entity is absent.
`exam_links` keeps the supplied direction, unlike the symmetric
`exam.linked_exams`. `exam_patients` holds claims, including contested ones.
`exam_registry` lists exact entry references and expands each group pointer
into one row per registered tumor of the group; a group with no known entries
keeps its unresolved pair. Clinical links to a split finding number keep the
ambiguous original target.

**Pathology links.** `pathology_findings` lists each bundle's explicit
`finding_references` and, for MagView pathology keyed by procedure and
finding, the finding its row reported (`Pathology.finding_key`). Such a
bundle also has its `pathology_procedures` row, but `procedure_findings`
lists every finding of the procedure, so a pathology → procedure → finding
join attaches each finding's result to its sibling findings too. To get a
finding's pathology (`finding.pathology`) from tables, take the
`pathology_findings` rows whose `target_key` is the finding's `entity_key`,
plus the bundles of its procedures (`procedure_findings`, then
`pathology_procedures`) that have no `pathology_findings` row: those were
reported for the whole procedure. This reproduces `finding.pathology` for
MagView pathology. A hand-built or custom-bound bundle with both finding
references and a procedure is reached only through its referenced findings
by this rule, while `finding.pathology` also reaches it from the procedure's
other findings.

**`exam_pathology`** has one row per exam and pathology result that
`exam.pathology` returns: attached to the exam, to one of its procedures or
to one of its findings. Unlike the supplied links, it lists only pairs whose
exam and pathology are both registered (and, in a selection, both members).
It does not say when a result was available relative to the exam; use the
pathology dates for that.

**`values`** has one scalar leaf per `(kind, entity_key, field)`: source
anatomy codes, pathology descriptors, history and attribute observations,
registry payload, image paths and ROI frame indices. `field` is a JSON Pointer
(`/` and `~` escaped; sequence positions zero-based; sets sorted by canonical
value). Codes have companion `_meaning` paths. Empty collections contribute
no leaves.

**`unresolved`** combines unkeyed findings, incomplete procedure and
pathology records, invalid-accession rows and unkeyed registry entries, so
each row fills only the columns of its kind. Reported `accession_number` and
`finding_number` are explicit columns, so no address parsing is needed.
Unkeyed findings carry the same typed descriptors as `findings` plus
`reported_laterality`; pathology rows carry `raw_severity` and descriptor
slots; unkeyed registry rows carry every typed registry fact. Only the date
columns that apply to a kind are filled. `record_key` is a fixed-length
digest of the record's address and contents plus `:` and an occurrence
number for identical rows; it identifies a snapshot occurrence, never a
clinical identity or a cross-load match. `unresolved_values` holds the
remaining semantic leaves under the same `record_key`.

**`issues`** holds the deduplicated `graph.load_issues`, one row each;
projection adds none. `kind` and `entity_key` join an issue to its entity
(including `conflicting_value` on the record whose value it nulled); an issue
about an unresolved record uses its `record_key`; unaddressed batch issues
have null keys. `context` is canonical JSON text. A later correction does
not erase load history. Subsets keep the issues
addressed to included entities. The [user guide](user-guide.md#diagnostics)
maps the issues to the other diagnostic channels.

## Shared contracts

**Keys.** `entity_key` is canonical JSON of the semantic graph key with type
tags: text `A` becomes `["str","A"]`, and compound keys nest. Code identities
use their token sets, dataclasses their type name and ordered fields, enums
their type and value. Use it to join, not to parse. Natural keys and scalar
parent keys are also columns; procedure-linked pathology carries the
procedure's identity fields, explicitly keyed reports `patient_id` and
`record_id`. Rows are sorted by schema key. Input indexes and physical column
names never define identity or order. Custom keys must be serializable
scalars, dates, codes, enums, dataclasses or nested sequences and maps;
anything else raises `TypeError`.

**Cells.** Strings, integers, floats, booleans, naive UTC datetimes or null.
No dictionaries, lists, `Code` objects or enums appear in grain cells.
Consumer attributes, metadata and physical source references are excluded.
Coded fields become their code text plus a `<field>_meaning` column; absent
codes and unknown meanings are null, and multi-code text is sorted unique
tokens joined by commas. Enums become their values, including the numeric
pathology severity. ROI `y_min`, `x_min`, `y_stop`, `x_stop` have exclusive
stops, like `Box`; read `source_coordinate_convention` before using the
source coordinates.

**Dates.** One clinical date grammar is used everywhere; it and the
load-time `value_parse` rule are in the [contract](contract.md#tabular-projections).
Projection normalizes to naive UTC within 1678-01-01 (inclusive) to
2262-01-01 (exclusive), so records and nanosecond DataFrames agree. Missing,
unreadable and out-of-range dates are null, and projection reports nothing.

**Types.** All non-key columns are nullable. Logical string, integer,
number and boolean map to pandas `StringDtype`, `Int64`, `Float64` and
`boolean`; `datetime` is `datetime64[ns]`, including in empty tables;
`scalar` uses object dtype. Records use native Python values and None.

**Ownership.** Returned data is detached: editing a record or frame never
changes the graph. Selections project the current values of their members,
descendants and ancestor context without copying consumer state; partitions
project their own copies.

**Cost.** Traversal and storage are linear in entities, links and leaves,
then O(n log n) for key sorting. There is no row limit. A single-table call
builds only that table; `tables()` builds all of them once. `values` and
`unresolved_values` can dominate memory, so request grain tables when you
can. Synthetic measurements are in the [benchmarks](../benchmarks/README.md).
No projection selects a cohort, reduces BI-RADS or chooses an outcome.

## Raw source columns

Every column a table supplied stays on its entity (`entity.source_values`;
see the [source values contract](contract.md#source-values)). Pass
`source_columns=` to `records`, `table` or `tables` to project them: `True`
appends one `src.<column>` column per source column the projected entities
hold, in first-loaded order; a list such as `["PixelSpacing", "KVP"]`
appends exactly those, in that order, null where an entity has none. They
follow the typed columns and keep the physical name after `src.`, so
`src.Rows` never collides with `height`. They have logical type `scalar` and
hold raw values: unparsed text or numbers as read, dates as ISO text, other
non-scalar values as JSON text. A column the sources disagree on is the JSON
text `{"conflict": [candidate, ...]}`. `spaces=` chooses whose identifier
columns appear (default: the primary space plus `anon`).

They are not part of `table_schema`, because they change with the tables and
releases loaded. Only grain tables take them: `records` and `table` raise
`ValueError` for other tables, and `tables` leaves those unchanged.
`entity.to_dict(source=True)` exports the same values per entity.

## Column reference

[`columns.md`](columns.md) is generated from the table schemas, in
`TABLE_NAMES` order, with each table's key. Grain-table columns come from the
typed views (`sources.embed.views.VIEWS`) plus declared structural,
view-derived and adapter-typed columns, so a column's type is its parser's
type and a typed attribute and its column cannot disagree; a golden test pins
the order. Columns appear in that order even in empty tables. Regenerate it
with `uv run --frozen python -m tools.generate_column_reference`; never edit
it by hand.
