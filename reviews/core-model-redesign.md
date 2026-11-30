# Core loading-model redesign: every source column on its object (§5b)

This is the design that §5b of [README.md](README.md) asks for. It answers
maintainer decision Q4: every source column is loaded onto the object at its
level, with parsed typed views on top. It also folds in Q-A3 (alignment parsed
at load through mammo-aligner), Q7 (identity spaces, designed in
[identity-spaces.md](identity-spaces.md)) and the Q9 modality sequence.

It is design work only, against `main` at `0b2a84f` on branch
`docs/library-review`. No library code changed. Probes ran with
`uv run --frozen python` on synthetic rows. The scripts are in this session's
scratchpad, not committed:
`/private/tmp/claude-501/-Users-beatrice-data-projects-embed-embed-data-graph/d69d81e3-3a78-4d54-b104-bbf191543a41/scratchpad/`
(`probe_core.py`, `probe_store.py`).

Inputs read: README §0, §2, §3, §5, §5b and §6; `loading.md`, `graph-core.md`,
`domain-model.md`, `tabular.md`, `mammo-aligner-interop.md`,
`identity-spaces.md`; `reviews/audit/embed_coverage_audit.py`; the loader,
adapters, entities and projection code; the internal catalog entries for
`magview_all_cohorts_PACS_v2_anon` and `metadata_all_cohorts_v1c`; and
mammo-aligner 0.3.0 at `/Users/beatrice/data/projects/mg-aligner`.

Effort scale, as in the other reports: **S** is under a day, **M** is one to
three days, **L** is more than three days. **◆** marks an observable change
that gets a CHANGELOG migration row.

## 1. Summary and recommendation

**Problem.** The loader reads a fixed set of semantic fields per table
(`DEFAULT_COLUMNS`) and silently drops every other column. The default maps
read 18 V1c image-metadata columns, out of well over 150 that the internal
catalog inventories. They read 52 of the 152 MagView columns the catalog
lists, across the six maps that MagView rows go through. Each new EMBED
column needs new code in up to five places: the column map, an entity field,
a converter, a `to_dict` entry and a projection column.

**Recommendation.** Split what an object *holds* from what the library
*interprets*:

1. **A source-value store on every entity.** It holds the raw value of every
   source column assigned to the entity's level. Values are grouped in
   **segments**, one per contributing `(table, release)`. A segment records
   provenance once (table, release, and the identity space of each column),
   not once per value. Values are held in a layout tuple shared by every
   entity that has the same column set. A probe measured 23 bytes per value
   for this layout, against 93 for a per-value provenance dict (§4.2).
2. **Typed attributes are parsed views, materialized at load.** A
   declarative **parser registry** turns named source columns into typed
   values: dates (D2), codes, enums, numbers, orientation and FOV, spacing,
   ROI collections, alignment. The loader writes the parsed value onto the
   entity's existing attribute. Reads stay plain attribute reads, and
   consumer `update()` calls keep working. A parse failure leaves the typed
   value unknown, keeps the raw value in the store, and emits `value_parse`.
3. **A declarative column→level map**, versioned by release. Known columns
   carry a level, an identity space and an optional role. Unknown columns go
   to a level taken from **shipped audit evidence** (C0 constancy), or else to
   the table's grain level with a recorded `level_source="default"`. The
   loader never infers a level from the rows it happens to be loading.
4. **Today's reconcile semantics, applied twice.** Within one segment, rows
   that disagree on a column store a `Conflict` holding every candidate, and
   issue `conflicting_value`. Typed views follow today's refresh and merge
   rules unchanged. Raw segments from different tables are never collapsed
   into each other, so cross-table disagreement stays visible.
5. **Projection keeps the parsed schema stable and makes raw columns
   opt-in.** Grain tables keep their columns and order. New parsed columns are
   appended. Raw values come from a fixed-schema long table `source_values`,
   requested by name, or from `source_columns=` on a grain table, which
   appends `src.<column>` columns. `to_dict(source=True)` adds them to the
   dict export.
6. **Alignment at load.** `MammogramImage.alignment` holds mammo-aligner's
   `Alignment`, parsed from the image's raw store. `image.realign_pixels`,
   `image.frame(target)` and `roi.realigned(target)` delegate to the aligner
   and never run by default. Loaded ROIs carry the frame label
   `"dicom-pixel"`. This needs Q10, which is decided: **embed-data-graph
   and embed-roi-curation both move to Python 3.12** (§8.4).
7. **Identity spaces fit without conflict.** `space` is a field of each
   segment's column slot, `IDENTITY_COLUMNS` folds into the column map, and
   identity resolution runs before level routing (§9). This design adopts the
   identity design's O2 proposal: unrequested PHI-space columns are the one
   exception to "store every column".
8. **New tables and modalities need data, not code.** A generic
   `SourceTable` input carries a table name, a release and an optional
   column map. MR, ultrasound and other manufacturers' columns land in the
   store with no new code, and parsers are added only where a cleaner type
   helps. Series-based MR and Siemens one-file-per-frame DBT get one new
   entity, `ImageStack`: an ordered membership in source order, never a
   spatial volume. One frame-resolution API covers stacks and single-file
   multi-frame objects alike (§10, O-9 decided).

**What it replaces.** LOAD-4, LOAD-9, MODEL-5, TAB-5, C1, C2, C-MOD and the
interop report's "no dependency" contract are re-planned as CORE2 items.
LOAD-7, LOAD-11, TAB-6, UX-3, MODEL-10, MODEL-13, ALIGN-1 to ALIGN-10 and ID-3
change shape. Phase 0, Phase 1 and the Phase 3 decisions stand (§12).

## 2. Today's pipeline, with probes

### 2.1 Flow

```text
load_embed(**tables, columns=, source_keys=, mode=, parents=, into=)
│
├─ resolve_columns(columns)        DEFAULT_COLUMNS ∪ overrides → {table: {semantic: physical}}   ← BIND
├─ _materialize × 13               rows → _InputRow(table, mapping, source, ordinal)            (all columns still present)
├─ _retain_invalid_accessions      sentinel rows → InvalidAccessionRecord / unresolved
├─ _keep_existing_parents          parents="existing" filter
├─ _project_core_rows(magview)     MagView rows copied into patients / exams / findings row lists,
│                                  read through those tables' maps (LOAD-11)
├─ _load_patients                  _group_rows → _combine_fields(converters) → _updates_for_mode   ← COERCE + DROP
├─ _load_exams                     same engine; converters: text, _number, _decoder(vocab), identifier
├─ _load_findings                  same engine + split findings + anatomy (magview.py) + descriptors
├─ _load_body_measurements, _load_history × 3   per-row normalizers (histories.py)
├─ clinical.load_clinical          procedures, pathology, registry, associations: own _combine (raw compare)
│                                  unresolved rows keep deepcopy(row) as payload                    ← whole row kept
├─ imaging.load_imaging            _observation: fixed scalar_map + per-field coercion; _distinct   ← COERCE + DROP
│                                  ROI collections: _collection (ast.literal_eval, +1 stops)
├─ _apply_patient_claims, _report_history_anchors
└─ LoadReport(graph, issues)
                         │
graph.records/table/tables → core/tabular.project: _FIELDS strings, _CODES pairs, name-keyed
_DATES/_INTS/_NUMBERS/_BOOLS, _entity_row special cases → rows; `values` = _to_dict_data leaves
```

### 2.2 Where columns are bound, coerced and dropped

| Stage | Where | What happens to a column |
|---|---|---|
| Bind | `columns.py` `DEFAULT_COLUMNS`, `resolve_columns` | A column is read only if a semantic field names it. Everything else is never looked at again, except in the unresolved payload. |
| Route | `loader._project_core_rows`, each adapter | A table feeds only its own grain. MagView is the exception: it is projected into patients, exams and findings rows, and read by the procedure and pathology adapters. An exam column on a findings or images row is ignored (probe P5). |
| Coerce | `_combine_fields` converters (`loader.py:1404`); `clinical._combine` (raw, LOAD-2); `imaging._observation` inline branches | There are three converter sets. Converter exceptions become `None` silently (LOAD-3, probe P4). |
| Reconcile | `_combine_fields` → `_updates_for_mode` → `reconcile_merge`; `clinical._combine`/`_for_mode`; `imaging` `_distinct` | Conflict → unknown plus an issue. The codes differ per engine (`conflicting_exam_*`, `conflicting_clinical_values`, `conflicting_image_values`). |
| Drop | All of the above | Unbound columns vanish with no issue, no `metadata` entry and no table column (probe P1). |
| Keep | `clinical._Snapshot.keep_unresolved` | The **whole row** is deep-copied into the unresolved record payload (probe P7). This is the one place today that preserves every column, and it is the precedent for this design. |
| Project | `core/tabular.py` | Schemas are assembled from four mechanisms (TAB-5). `values` exports `_to_dict_data` leaves only, so it inherits the same loss. |

### 2.3 Probes (`probe_core.py`, `probe_store.py`)

| # | Input | Result | Consequence for the design |
|---|---|---|---|
| P1 | V1c-shaped image row with `PixelSpacing`, `PatientOrientation`, FOV columns, `BodyPartThickness`, `ContentTime`, `ProtocolName` and an invented `BrandNewV3Column` | No issues. `metadata={}`. None of them appear on the image, in its 23-column `images` row or in `values`. | Confirms §0. Silent loss is total. |
| P2 | One wide MagView row with `loc`, `massshape`, `ETHNICITY_DESC` and `unknown_col` | One patient, exam, finding, procedure and pathology are built. `loc` and `unknown_col` are dropped. | The wide row already spans five levels; the router must too. |
| P3 | Two exam rows: `age_at_study_anon` 55 and `"55"`; `desc` `MG SCREEN` and `MG DIAG` | Age agrees after conversion. Description conflicts → `None` plus `conflicting_exam_exam_description`. The two candidate values survive only in the issue context. | Reconcile semantics to keep. The store should also keep the candidates. |
| P4 | Exam refreshed from `age_at_study_anon=55` to `"fifty"` | `patient_age=None`, **zero issues** | LOAD-3. The raw value should survive in the store. |
| P5 | Findings row carrying `studydate_anon` and `tissueden` | `exam.exam_date` and `exam.density` stay `None` | Routing is by table, not by column. Level routing fixes this, which is a ◆ behavior change. |
| P6 | `studydate_anon` as `"2020-01-02"`, `"20200102"`, `20200102` and `"01/02/2020"` | `exam_date` keeps four different texts. Projection parses all four to one datetime. | Raw store keeps the text. The D2 parser gives the typed view. |
| P7 | Pathology row without identity, plus a column `foo` | The unresolved payload keeps `foo` | Precedent for keeping whole rows. |
| P8 | 2,000 image rows × 138 columns | Loads in 0.08 s. The pickle is 1.3 MB, because 120 columns are dropped. | Today's speed comes partly from dropping. |
| S1 | 100,000 synthetic entities × 150 columns (90 low-cardinality text, 38 float, 22 near-unique text), memory measured by `tracemalloc` | Raw row dicts: 554 MB (37 B/value). Per-entity dict of `(value, provenance)`: **1,394 MB (93 B/value)**. Shared layout plus per-entity tuple, strings interned: **346 MB (23 B/value)**. Graph-owned columnar lists, interned: 341 MB. | Provenance must be per segment, not per value. A shared-layout tuple costs the same as columnar storage and keeps values on the object. |

## 3. Goals, invariants and non-goals

**Goals.**

- G1. Every source column of a loaded table is kept, on the object at its
  level (Q4), except PHI-space columns the caller did not request (§9, O2).
- G2. Loading more tables adds data to the same objects. A column that no
  loaded table supplies is absent, not an error.
- G3. Parsing is declared once per semantic value, not per table or column
  spelling. Adding a parser does not touch adapters.
- G4. Today's identity, reconcile and refresh/merge semantics are kept. Every
  existing typed attribute, table column and `to_dict` key is unchanged in
  value unless a ◆ row says otherwise.
- G5. Memory stays within about 1.5× of holding the source rows as dicts.
- G6. The design leaves room for releases, identity spaces and new
  modalities without new mechanisms.

**Invariants.**

- I1. The raw store holds source values as supplied, after only the missing
  rule (`_values.is_missing`) and NumPy/pandas scalar unboxing. Strings are
  not stripped. Numbers are not re-typed.
- I2. Every typed value is a pure function of raw store values plus declared
  parser rules, unless a caller overrode it (§4.6).
- I3. Provenance is never lost: each raw value can name its table, release,
  space and, through `source_keys`, its rows.
- I4. A level is chosen per `(table, column, release)` before any row is
  read. It never depends on which rows were loaded.

**Non-goals.** No inference of clinical meaning for unknown columns. No PHI
detection in unclassified columns (identity design §5.3). No derived
features (§0). No change to identity keys beyond LOAD-1.

## 4. The source-value store

### 4.1 Concepts

| Term | Meaning |
|---|---|
| **Source column** | A physical column name in one table, such as `ViewPosition` in `images`. |
| **Column slot** | A source column as stored: `(column, space, level_source)`. `space` is `"anon"`, `"orig"` or `None` (§9). `level_source` is `"declared"`, `"evidence"` or `"default"` (§5). |
| **Layout** | An interned tuple of column slots. Every entity whose segment has the same slots shares one layout object. |
| **Segment** | One `(table, release)` contribution to one entity: a provenance record, a layout and a values tuple aligned with it. |
| **Raw value** | A cell value after I1, or `Conflict(candidates)`, or the `ABSENT` sentinel for a slot that this segment's rows did not supply. |
| **Typed view** | A parsed attribute such as `exam.exam_date` or `image.pixel_spacing`, declared in the parser registry (§6). |

### 4.2 Physical layout and its trade-offs

| Option | Memory (S1) | Values on the object | Copy, partition, pickle | Verdict |
|---|---|---|---|---|
| (a) `metadata` passthrough dict (C2 option 1) | ~554 MB (row dicts) | Yes, untyped, no provenance | Free | Rejected: no provenance, no level routing, and it collides with consumer `metadata` |
| (b) Per-entity dict of `SourceValue(value, provenance)` | 1,394 MB | Yes | Free | Rejected on memory (2.5× the source rows) |
| (c) **Per-entity segments: shared layout + values tuple, interned strings** | **346 MB** | **Yes** | **Free (plain attributes)** | **Chosen** |
| (d) Graph-owned columnar store per kind; entity holds a row index | 341 MB | No: needs the graph | `partition`, `select` and `pop` must slice the store, and unregistered entities have nowhere to keep values | Rejected: same memory as (c), much more coupling (CORE-7 and TAB-4 already fight this) |
| (e) Keep source rows; entity holds row references and parses lazily | ~554 MB + references | Indirect | Rows must travel with partitions | Rejected: conflicts and refresh need per-entity state anyway |

Option (c) keeps G5: it uses less memory than the row dicts a caller already
holds. Interning is per load call (a dict of seen strings), and identical
layouts are interned per graph. A full V1c load of N million images × 170
columns costs about 4 GB per million images at 23 B/value, which the
maintainer accepted (O-11). The S1 mix is
pessimistic for EMBED, whose float columns are mostly low-cardinality, but the
real figure needs a server measurement (CORE2-1).

### 4.3 API sketch

Written for the Q10 floor (§8.4). The new public types live in `core/source_store.py`
and are root-exported as `SourceValues`, `SourceValue`, `Provenance` and
`Conflict`.

```python
@dataclass(frozen=True)
class Provenance:
    """Where one segment of an entity's source values came from.

    Attributes
    ----------
    table : str
        load_embed table name (``"images"``) or a SourceTable name (§10.5).
    release : str or None
        Caller-declared release label (``"v1c"``, ``"v2"``); None when not declared.
    source_scope : str
        The load's source_scope label.
    load : int
        Ordinal of the load_embed call within the graph; orders refreshes.
    """
    table: str
    release: Optional[str]
    source_scope: str
    load: int


@dataclass(frozen=True)
class Conflict:
    """Rows of one segment supplied different populated values for one column.

    ``candidates`` holds every distinct raw value in first-seen order. The
    store keeps them so no source value is lost; typed views read it as unknown.
    """
    candidates: Tuple[Any, ...]


@dataclass(frozen=True)
class SourceValue:
    """One column's raw value on one entity, with where it came from."""
    column: str
    value: Any                      # raw value (I1); None when the source cell was null
    space: Optional[str]            # identity space of the column, or None
    provenance: Tuple[Provenance, ...]   # one per segment that supplied it
    conflict: Optional[Conflict] = None  # set when any segment conflicts, or segments disagree


class SourceValues(Mapping[str, SourceValue]):
    """Read-only view of every source column an entity holds.

    Keys are source column names. Iteration order is by first load, then by the
    table's column order. A column no loaded table supplied is absent (KeyError
    and ``in`` is False); a supplied null is present with ``value=None``.
    """

    def raw(self, column: str, default: Any = None) -> Any:
        """The single raw value, ``default`` when absent; raises ``SourceConflictError``
        (a ValueError) when the column is in conflict. Use ``self[column]`` to inspect."""

    def by_segment(self) -> Tuple[Tuple[Provenance, Mapping[str, Any]], ...]:
        """Per-(table, release) raw values exactly as stored, conflicts included."""

    def where(self, *, table: Optional[str] = None, release: Optional[str] = None,
              space: Optional[str] = None) -> "SourceValues":
        """The subset from matching segments and column spaces."""

    def to_dict(self) -> Dict[str, Any]:
        """``{column: plain value}`` (JSON-safe per UX-8a); conflicts become
        ``{"conflict": [candidates...]}``."""
```

On `MutableEntity`:

```python
@property
def source_values(self) -> SourceValues:
    """Every source column loaded onto this entity, raw and with provenance.

    Empty for an entity the caller built and never loaded. Read-only: the
    loader is the only writer. Secondary identity spaces are included only
    when they were loaded (identity-spaces.md §4.5); use ``.where(space=...)``.
    """

def source_status(self, attribute: str) -> Literal["parsed", "unparsed", "conflict", "absent", "caller"]:
    """How a typed attribute relates to the source store (§4.6)."""
```

The obvious name, `source`, is taken: `Patient`, `Exam`, `Finding`,
`Pathology` and `CancerRegistryEntry` already have a `source` field, and
MODEL-13 plans `sources: Tuple[SourceRef, ...]` with a `source` convenience
property for row references. The store is therefore **`source_values`** (O-1).

```python
>>> image.source_values["PixelSpacing"].value
"['0.07', '0.07']"
>>> image.pixel_spacing                     # typed view (§6)
(0.07, 0.07)
>>> exam.source_values["studydate_anon"].provenance
(Provenance(table='magview', release='v2', ...), Provenance(table='images', release='v1c', ...))
>>> exam.source_values.where(table="images").keys()
dict_keys(['study_date_anon', 'acc_anon', 'empi_anon', 'PatientAge', ...])
```

### 4.4 How loading more tables fills the store

- Each `load_embed` call writes one segment per `(table, release)` to every
  entity its rows reach. A MagView row reaches up to five entities: patient,
  exam, finding, procedure and pathology. The router (§5) gives each its own
  columns.
- Loading `images` after `magview` adds an `images` segment to the same exam,
  holding the exam-level image-table columns `study_date_anon`, `PatientAge`
  and so on. The MagView segment is untouched.
- A column supplied by two tables appears once in `source_values`. Its
  `provenance` lists both segments. If they agree it is one value. If they
  differ, `conflict` holds the cross-table candidates (§4.5). The segments
  themselves keep both raw values (`by_segment()`).
- A finding loaded only from the narrow findings table has no `path1`. That is
  absence, not an error, and the typed view reports `"absent"`.
- Columns with different names but one meaning, such as MagView
  `studydate_anon` and V1c `study_date_anon`, are kept under their own names
  (I1). The typed view `exam_date` declares both as inputs (§6.2), and a
  disagreement between them is a typed-view conflict. Raw names are never
  merged.
- The same name with different meanings at the same level, for example a
  `type` column in two tables that both reach procedures, is declared in the
  column map with a qualified key (`"procedures:type"`). The default assumes
  same name means same column.

### 4.5 Conflicts across rows: today's reconcile semantics

The rules reuse `_combine_fields`, `_updates_for_mode` and
`reconcile_merge`, and generalize them to raw columns. One engine replaces the
three (LOAD-4).

| Situation | Raw store | Typed view | Issue |
|---|---|---|---|
| Rows of one segment agree, or only one populated | That value | Parsed from it | — |
| Rows of one segment differ | `Conflict(candidates)` | Unknown (None, or the enum's UNKNOWN) | `conflicting_value` WARNING, `context={grain, identity, column, table}`. It carries the candidate count, not the values; the values sit in the store and are reachable through `subject`. |
| Equality test | Values are compared after the column's parser normalization when one is registered (LOAD-2: `1` equals `"1"` for a numeric column). Otherwise they are compared as `identifier()` text. | — | — |
| A row supplies an explicit null; others are populated | The populated value (null carries no fact) | Parsed | — |
| `mode="refresh"`, same `(table, release)` reloaded | Supplied columns are **replaced** in that segment, and a supplied null clears. Columns the new rows do not carry are untouched. | Recomputed from today's rule: last supplied wins | — |
| `mode="merge"`, same `(table, release)` | Gaps are filled. A populated value that differs from the stored one becomes `Conflict((old, new))`. | `reconcile_merge` rule: conflict → unknown | `conflicting_value` with `reason="merge"` |
| Two different segments disagree on one column | Each segment keeps its own value. The merged `SourceValue.conflict` lists the candidates by segment. | Follows today's mode rule across loads: in refresh the latest load wins; in merge it becomes unknown | `conflicting_value` with `reason="cross_table"`, INFO in refresh and WARNING in merge |
| Two releases disagree | As for two segments. Whether a newer release should win needs an ordering of releases (O-4). | | |

The typed-view rows reproduce today's behavior exactly, which keeps G4 and
lets the Phase S golden tests guard the rewrite. The raw store adds evidence
and changes no answer.

**Time-varying patient columns.** The catalog states that repeated patient
attributes in MagView "may vary over time and require an explicit as-of-time
choice". Age, menopause age, live births and similar columns therefore must
not be reconciled across exams. The map gives them the level
**`patient@exam`**. They are stored in a per-context segment keyed by
accession, and the existing `PatientAttributeObservation` machinery becomes
their typed view. Constancy evidence detects these columns: they are constant
at exam but not at patient level.

### 4.6 Typed views are materialized, not lazy

| | Lazy view (computed on every read) | **Materialized at load (chosen)** |
|---|---|---|
| Read cost | A parse per access; slow in loops over millions of images | A plain attribute read, as today |
| Consumer `update(laterality=...)` | Impossible, or needs an override layer | Works as today |
| Consistency with the store | Always | Recomputed whenever the loader writes a segment. `source_status()` reports `"caller"` after a caller override. |
| Pickles and copies | Store only | Store plus attributes, already the case |
| Constructor-built entities (tests, curation) | No values | Constructor values are typed values with `source_status="caller"` |

When a caller changes a typed value, the raw store is not modified (I1).
`source_status` then returns `"caller"`, so the disagreement is visible. A
later refresh load recomputes the typed value from the store, which matches
today's "a refresh replaces supplied fields" rule.

## 5. Assigning columns to levels

### 5.1 Levels

| Level | Entity or record | Key columns (anon space) |
|---|---|---|
| `patient` | `Patient` | `empi_anon` |
| `patient@exam` | `Patient`, context segment per accession (§4.5) | `empi_anon`, `acc_anon` |
| `exam` | `Exam` | `acc_anon` |
| `finding` | `Finding` | `acc_anon`, `numfind`, side (split findings) |
| `procedure` | `Procedure` | `ProcedureIdentity` (patient, date, type, side) |
| `pathology` | `Pathology` | procedure identity or `(patient, record)` |
| `registry` | `CancerRegistryEntry` | patient, registry ID, record |
| `image` | `MammogramImage` | SOP UID or path |
| `stack` | `ImageStack` (§10.3), only for tables that declare stacks | primary-space series UID (+ declared split) |
| `roi` | `RegionOfInterest` | image, collection position |
| `history` | the history observation records | per row (no durable key; catalog) |
| `measurement` | body-measurement observations | patient, date |
| `row` | not stored on an entity. Kept in the unresolved or invalid-accession record payload, as today (P7). | — |

`series` is a level only where stacks exist. For a table whose rows form
declared stacks (§10.3), series-level columns are stored on the `ImageStack`
(level `stack`). Everywhere else, such as V1c mammography by default,
series-constant columns are stored at `image` with the evidence recorded
(§5.3).

### 5.2 The declarative column map

A new module `sources/embed/column_map.py` (private) owns the map, and a
supported read-only view is exported as `embed_data_graph.sources.embed.COLUMN_MAP`.
It **replaces** `IDENTITY_COLUMNS` (identity design §4.2) and the routing half
of `DEFAULT_COLUMNS`. `DEFAULT_COLUMNS` stays as the semantic→physical binding
table for typed views, so `columns=` overrides keep their meaning (§11).

```python
Level = Literal["patient", "patient@exam", "exam", "finding", "procedure", "pathology",
                "registry", "stack", "image", "roi", "history", "measurement", "row"]


@dataclass(frozen=True)
class ColumnRule:
    """Where one source column is stored and how it is classified.

    Attributes
    ----------
    column : str
        Physical column name, exact match. ``pattern`` rules use a regex instead.
    level : Level
        Entity level that stores the raw value.
    tables : frozenset of str
        Tables this rule applies to; empty means every table.
    releases : frozenset of str
        Releases this rule applies to; empty means every release.
    space : str or None
        Identity space (identity-spaces.md §4.2); None for space-free columns.
    role : str or None
        Identity role (``"patient_id"``, ``"accession"``, ``"path"``,
        ``"exam_date"``, ...) for identity and space resolution; None otherwise.
    key : str or None
        Qualified store key when the physical name collides (§4.4); None keeps the name.
    note : str
        Why the level was chosen, e.g. ``"catalog: demographics.age_at_exam"``.
    """


@dataclass(frozen=True)
class TableSpec:
    """Per-table defaults: grain level, levels its rows can reach, ambiguous header columns."""
    name: str
    grain: Level
    reaches: Tuple[Level, ...]
    header_space_columns: FrozenSet[str] = frozenset()
```

**Where the rules come from.** They are checked in as Python and produced by
one tool, `tools/generate_column_map.py`, following the `vocabulary.py`
precedent:

1. **Hand rules** for identity, space and every column a typed view reads.
   These start from today's `DEFAULT_COLUMNS`, and a parity test requires a
   rule for every column `DEFAULT_COLUMNS` binds.
2. **Catalog rules.** A catalog column maps to a feature, and the feature to
   an object (`demographics.*` → patient or `patient@exam`, `exam.*` → exam,
   `mammography.*`/`imaging.*` → finding, `pathology.*` → procedure or
   pathology, `internal-v2.image.*` → image, `internal-v2.roi.*` → roi). The
   generator reads a catalog export file. The library never imports the
   catalog at runtime.
3. **Evidence rules** from the C0 audit output (§5.3).

Precedence: hand > catalog > evidence > default. Each rule records its source
in `note`, and the generated module is diffed in review like `vocabulary.py`.

### 5.3 Unknown columns and audit evidence

The rule for a column with no hand or catalog rule:

1. If the shipped evidence file (`sources/embed/_column_evidence.py`,
   generated from `coverage_audit.json`) has a `suggested_level` for this
   `(table, column)`, use it. `level_source="evidence"`.
2. Otherwise use `TableSpec.grain`: `images` → `image`, `magview` → see
   below, `exams` → `exam`, and so on. `level_source="default"`.
3. Emit one INFO `default_level_columns` per table, naming the columns (no
   values). This replaces UX-3's `unused_columns`, since nothing is unused
   any more.

**MagView's grain** is a finding-oriented row, but many rows carry no
finding. A default-level MagView column therefore goes to `finding` when the
row resolves a finding and to `exam` otherwise. It is never dropped: a row
that resolves neither keeps it in the unresolved payload (`row`).

**Why not infer levels at load time.** Constancy measured on the rows being
loaded depends on which rows those are. One patient's rows make every column
look patient-constant. The level, and so the object a value lands on and the
table it projects into, would change between a sample and a full load. I4
rules it out. Evidence comes from full-table audits, versioned with the
release.

**How the audit evidence maps** (`suggested_level` = coarsest level with
constancy ≥ 0.99):

| Audit result | Stored at | Note |
|---|---|---|
| `patient` | `patient` | Conflicts in the remaining <1% of patients become `Conflict` with INFO issues. EMBED treats these as data-quality errors. |
| `exam`, and the column also varies within patient | `patient@exam` if catalog or hand rules say it is a patient attribute, else `exam` | e.g. `age_at_study_anon` |
| `series` | `image` | No Series entity (§5.1) |
| `finding` | `finding` | |
| `image` | `image` | |
| none (varies at every level) | grain level | Row-level detail such as MagView procedure columns, where the audit has no procedure level yet |

**Audit gaps to close before the map is final (CORE2-0):**

- The audit has no `procedure`, `pathology` or `registry` level. MagView's
  42 pathology and specimen columns (`hgrade`, `tnmpt`, `est`, `ki67`,
  margins, node counts, ...) would land on `finding` by default, which is
  wrong. Add procedure keys `(empi_anon, procdate_anon, type, bside)` and a
  pathology key.
- Its finding level groups by `(acc, numfind, side)`. It should also report
  constancy by `(acc, numfind)` without side, so that split findings are
  visible.
- Add a "varies within patient but constant within exam" flag
  (`patient@exam`).
- Add per-column cross-table agreement for columns present in more than one
  table (`studydate_anon` against `study_date_anon`).
- Write `column_levels.json` in the format the generator reads.
- Record the release label of each input file.

### 5.4 Worked example: MagView

| Columns (catalog feature family) | Level | Source of rule |
|---|---|---|
| `empi_anon`, `acc_anon`, `numfind`, `side` | identity (patient, exam, finding) | hand |
| `GENDER_DESC`, `race`, `ethnicity`, `cohort_num`, `PATIENT_BIRTH_DT_anon` | `patient` | catalog + hand (today's patient attributes) |
| `age_at_study_anon`, `menopauseage_anon`, `menarcheage_anon`, `pregnancyage_anon`, `livebirths`, `patient_language`, `height`, `weight` | `patient@exam` | catalog caveat; today's attribute observations. MagView `height`/`weight` are kept raw but not parsed (the column docstring calls them unreliable). |
| `studydate_anon`, `tissueden`, `desc`, `vtype`, `modality_desc`, `mg_exam_type`, `total_L_find`, `total_R_find`, `proc_flag`, `biopsy_flag`, `extract_flag`, `version`, `linked_study_flag`, `addendum_flag`, `linkedaccession_anon` | `exam` | catalog `exam.*`, `imaging.*` flags |
| `asses`, `recc`, `location`, `depth`, `distance`, `size`, `massshape` … `implanfind`, `consistent`, `stable`, `new`, `changed` | `finding` | catalog `mammography.*`, `imaging.*` |
| MR finding columns (`mfocus` … `MBPE_SYM`) and US finding columns (`USFinding` … `surroundingtissue`) | `finding` | catalog `mri.*`, `ultrasound.*`. They are stored now and parsed when MR and US land (§10). |
| `procdate_anon`, `type`, `technique`, `biopsite`, `bcomp`, `bside`, `loc`, `bdepth`, `bdistance`, `surgery`, `lymphsurg`, `diag_out` | `procedure` | catalog. Binds `loc` (README §0) with no new code. |
| `path1`–`path10`, `pdate_anon`, `path_severity`, `concord`, `hgrade`, `tnm*`, `stage`, `focality`, `nfocal`, specimen sizes and margins, receptors (`est`, `estp`, `her2`, `fish`, `ki67`), node counts | `pathology` | catalog. The catalog also models `pathology_specimen`, which the library folds into `Pathology` today (O-8). |
| `cancer_outcome_registry_id` | exam → registry association | hand (today's `registry_assignment`) |
| `ethnic`, `modality`, `dt_final_anon`, `dt_rel_anon`, `specsize2`, `specsize3`, `dstatus`, `open_data_flag` (catalog-unmapped) | evidence, else default | §5.3 |

### 5.5 Worked example: V1c image metadata

| Columns | Level |
|---|---|
| `empi_anon`, `cohort_num`, `PatientSex` | `patient` |
| `PatientAge` | `patient@exam` |
| `acc_anon`, `study_date_anon`, `StudyDescription`, `StudyID`, `StudyTime` | `exam` |
| `anon_dicom_path`, every DICOM acquisition, dose, detector, collimator, geometry, windowing and icon column, `ViewPosition`, `PatientOrientation`, FOV, spacing, `ContentTime`, `ProtocolName`, `png_*`, `has_pix_array`, `category`, `FinalImageType`, `ImageLateralityFinal`, `spot_mag`, `num_ROI` | `image` |
| `SeriesNumber`, `SeriesDescription`, `SeriesTime` | `image` (series-constant, §5.1) |
| `ROI_coords`, `ROI_frames`, `ROI_depth_derived` | `image` raw. The ROI parser (§6.3) builds `roi` entities, as today. Each ROI's store holds its parsed slot, so a ROI keeps a pointer to its collection position, not a copy of the column. |
| `acquisition_group_id` | `image`, raw only, with a column-map `note` saying it is derived output of an earlier curation workflow and not EMBED identity (README C-CURATION). No typed view. |
| `SOPInstanceUID`, `SeriesInstanceUID`, `StudyInstanceUID`, `PatientID`, `AccessionNumber` (if present) | identity, space from `header_space=` (identity design rule 2) |

## 6. The parser registry

### 6.1 Shape

```python
T = TypeVar("T")

@dataclass(frozen=True)
class Parser(Generic[T]):
    """Turns one or more raw source values into a typed value.

    ``parse`` receives raw values (I1) in ``inputs`` order and returns the typed
    value, or raises ``ParseError`` (never returns a silent None for bad input).
    ``compare`` normalizes a raw value for the conflict test (§4.5); default
    ``identifier``. ``unknown`` is the typed value for absent/conflicting input
    (None, or an enum's UNKNOWN). ``columns`` describes how the typed value
    projects into tables (name -> logical type), so schemas derive from here.
    """
    name: str
    parse: Callable[..., T]
    compare: Callable[[Any], Hashable] = identifier
    unknown: Optional[T] = None
    columns: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True)
class View:
    """A typed attribute of one entity kind, parsed from named semantic inputs.

    ``inputs`` are semantic names resolved through the table's binding
    (DEFAULT_COLUMNS + ``columns=``), in priority order per input; e.g.
    ``exam_date`` reads ``("exam_date",)`` and that semantic name is bound to
    ``studydate_anon`` in magview/exams and to ``study_date_anon`` in images.
    """
    kind: str
    attribute: str
    parser: Parser[Any]
    inputs: Tuple[str, ...]
    space: Literal["primary", "each", "none"] = "none"
    depends: Tuple[str, ...] = ()      # other views it derives from (anatomy, alignment)
```

`VIEWS: Mapping[str, Tuple[View, ...]]` is declared per entity kind next to
each entity class. It replaces the field half of MODEL-5. The explicit
`__init__` signatures and annotated attributes stay, because AGENTS.md wants
statically discoverable signatures. A parity test checks that every
`View.attribute` is an annotated attribute of its class, and that every
annotated source-derived attribute has a view.

### 6.2 Resolution order

For each entity touched by a load, after the store segments are written:

1. Resolve each view's inputs from the merged `source_values`. Cross-table
   alternatives are compared through `parser.compare`.
2. Parse. On `ParseError`, the typed value becomes `parser.unknown`, and
   `value_parse` is emitted (WARNING; `context={grain, identity, column,
   parser, value}`; `subject` stamped per TAB-3). The raw value stays in the
   store.
3. Apply today's mode rule (§4.5) against the current typed value, and
   assign through `graph.update`, so indexes and keys stay coherent.
4. Run dependent views (`depends`) in declared topological order: anatomy
   after location, depth and clock; modality after `Modality` and
   `FinalImageType`; alignment after orientation, FOV, view, laterality and
   manufacturer.

**Issue volume.** At V1c scale a systematic parse failure would emit one
WARNING per image. Keep the per-entity issue (partition and `subject` need
it), and add to `LoadReport.counts` (LOAD-13) a per-`(table, column, parser)`
failure count, so the first look is one line. A cap on stored issues is O-6.

### 6.3 Parser catalogue (initial)

| Parser | Inputs (examples) | Typed output | Absorbs |
|---|---|---|---|
| `clinical_day`, `clinical_datetime` | `studydate_anon`, `study_date_anon`, `procdate_anon`, `pdate_anon`, `DATE_OF_DIAGNOSIS_ANON`, `collection_date_anon` | D2 `parse_clinical_day` → `date` for `*_day` views; the text views (`exam_date`) keep the reported text per D2 | MODEL-6, TAB-7, LOAD-1 (identity text from the same parser) |
| `vocab_code(table)` | `tissueden`, `asses`, `recc`, `massshape`, `path1..10`, `type`, `vtype` … | `Code` with meaning | `_decoder` in the loader, `_CODES` in tabular |
| `enum(E)` | `ImageLateralityFinal`, `ViewPosition`, `bside`, `side` | `Laterality`, `ViewPosition`, ... | `imaging._observation` branches |
| `number`, `whole_number`, `flag01`, `text`, `identifier` | `age_at_study_anon`, `Rows`, `spot_mag`, `desc`, `loc_num_anon` | `float`, `int`, `bool`, `str` | loader converters, LOAD-3 |
| `dicom_multi(n, float)` | `PixelSpacing`, `ImagerPixelSpacing`, `FieldOfViewOrigin` | `Tuple[float, float]`. Accepts backslash DS text and literal lists. | ALIGN-2, ALIGN-2b |
| `patient_orientation` | `PatientOrientation` | `PatientOrientation` with `row_code`/`column_code` (ALIGN-1 total parse) | ALIGN-1, D9 |
| `fov_rotation_degrees`, `fov_flip` | FOV columns | `float` (90 and 270 kept), `FovHorizontalFlip` | ALIGN-2, D9 |
| `dicom_time_text` | `ContentTime`, `AcquisitionTime`, `SeriesTime` | text, zero padding kept. Numeric input is flagged with `value_parse`, because padding is already lost. | C-CURATION `ContentTime` requirement |
| `source_text_upper` | `ImageLaterality`, `Laterality`, `ViewPosition` (source form) | upper-cased text | ALIGN-2c, `source_view_position` |
| `embed_path(space)` | `anon_dicom_path`, `orig_dicom_path` | SOP UID, and the patient, study and series of a cohort layout, all in the path's space | `_path_sop_uid`, `_parse_embed_path`; identity rule 1 |
| `roi_collection` | `ROI_coords`, `ROI_frames`, `ROI_depth_derived`, plus the ROI-table bindings | `Tuple[RegionOfInterest, ...]` (exclusive stops, `source_coordinates` inclusive, frame provenance) | `imaging._collection` unchanged in behavior |
| `magview_location` | `location`, `depth`, `distance` | `AnatomicalPosition` plus warnings as `Issue` | `magview.py`, MODEL-10 |
| `image_modality` | `Modality`, `FinalImageType` | `ImageModality`; `frame_count` is valid only for DBT | `imaging._observation` |
| `alignment` | `PatientOrientation`, `ImageLateralityFinal`/`ImageLaterality`/`Laterality`, `ViewPosition`, `Manufacturer`, FOV | `mammo_aligner.Alignment` (§8) | Q-A3 |

### 6.4 What this absorbs from the existing plan

| Plan item | Under this design |
|---|---|
| **MODEL-5** field specs | The field table becomes `VIEWS` (coercion and export) and the parsers. Explicit `__init__` stays. Write-five-times drops to two: annotation and `__init__`. |
| **LOAD-4** three reconcile engines | One engine over store segments (§4.5) plus the typed-view mode rule. `_values.reconcile_merge` survives as the typed rule. |
| **LOAD-7** adapter split | Adapters shrink to identity resolution, level keys and record building (findings splits, procedures, pathology, ROIs). Field reading moves to the generic router. The split into modules is still wanted, but it is smaller. |
| **LOAD-9** `FINDING_FIELDS` | It becomes finding views with `depends` for anatomy and interpretation. `_finding_field`, `dependencies`, `_effective_side` and `_anatomy_inputs` go. |
| **LOAD-2, LOAD-3** | Comparison through `parser.compare`. `value_parse` is the only parse-failure code. `image_numeric_parse`, `image_flag_parse` and `body_measurement_numeric_parse` map to it (LOAD-6 table). |
| **TAB-5** declarative schema | Grain-table column specs are generated from `VIEWS` (each `Parser.columns`) plus structural columns (`entity_key`, `incomplete`, keys). The name-keyed `_DATES`/`_INTS`/... sets go, because types come from parsers. |
| **TAB-6** builders | Unchanged in intent. The date-diagnostics pass reads parser output types instead of name sets. |
| **MODEL-10** warnings | Parser warnings are `Issue`s from the start (`magview_location`). |
| **MODEL-13** provenance | `sources: Tuple[SourceRef, ...]` remains the row-reference channel. `source_values` is the value channel. |
| **ALIGN-1 to ALIGN-3, 2b, 2c, C1** | Each binding is one parser plus one view plus appended projection columns, with no adapter code. |
| **ALIGN-5 / Q-A6** `dicom_attributes()` | Image store keys *are* DICOM keywords for V1c, so `image.dicom_attributes()` becomes `source_values.where(...)` filtered to DICOM keywords, with typed fallbacks for renamed columns. `IMAGE_DICOM_KEYWORDS` is generated from the view inputs. Q-A6 folds in here, as the lead proposed. |

## 7. Projection and serialization

### 7.1 Tables

| Output | Default | Schema stability | Notes |
|---|---|---|---|
| Grain tables (`patients` … `rois`), existing columns | On | **Stable.** Generated from `VIEWS`, in today's order, with a golden test. | Values unchanged except ◆ rows (P5 routing fills more exam fields) |
| Grain tables, new parsed columns (spacing, orientation, FOV, alignment, `loc`, ...) | On | Appended after existing columns, one migration row per batch | Each parser declares its columns |
| **`source_values`** long table | **By name only**: not in `tables()`'s default set | **Fixed:** `kind, entity_key, column, table, release, space, value (scalar), conflict (boolean)`; key `(kind, entity_key, column, table, release)` | One row per stored raw value per segment. It can be very large (V1c: about 170 rows per image), which is why `tables()` never builds it unasked. Secondary spaces are filtered as in identity design §4.7. |
| **`source_columns=`** on `records`/`table`/`tables` | Off | Varies with what was loaded. Documented as **not** schema-stable. | `table("images", source_columns=True)` or `=["PixelSpacing", "KVP"]` appends `src.<column>` cells after the parsed and space columns. A conflict projects as None, and the conflict shows in `source_values`. |
| `values` | As today | Unchanged | It still exports typed `_to_dict_data` leaves, not raw values |

**Why raw columns are opt-in.** Default wide raw columns would make
`table("images")` change shape with whichever tables were loaded and which
release they came from. That breaks the column-order contract downstream
pipelines rely on (ELP reads 17 tables) and doubles default projection cost.
The long table gives everything with a fixed schema. The wide option gives
DataFrame convenience to a caller who asks for it.

**Naming.** Raw columns use a `src.` prefix because EMBED names can collide
with parsed column names (`height`, `width`, `laterality`, `modality`).
Identity-space prefixes (`orig_…`) apply to parsed identity columns only.
Raw columns already carry their own names, such as `orig_dicom_path`.

### 7.2 `to_dict`, `values`, pickle and copies

- `entity.to_dict(*, source=False, spaces=None)`. With `source=True` it adds
  `"source_values": {column: value}`, plus a `"source_conflicts"` map when
  there are any. It is JSON-safe through UX-8a.
- `graph.to_dict` forwards the same flags.
- Pickle, `deepcopy`, `partition` and `select` carry the store as plain
  attributes. Layout interning is restored on unpickle (UX-8b
  `__setstate__`), because memory sharing would otherwise silently disappear
  after a round trip.
- `Selection` projections read live stores with no copy (CORE-7).

## 8. Alignment at load (Q-A3)

### 8.1 Where it lives

- **View:** `MammogramImage.alignment: Optional[Alignment]`. The type is
  `mammo_aligner.Alignment`, used directly. Wrapping it would recreate the
  duplicate-type problem in interop §4.1. `None` means that no orientation,
  FOV, view or laterality input was loaded. `Alignment.unknown()` means the
  inputs were loaded but the aligner could not decide.
- **Parsing:** `Alignment.from_metadata(view_inputs)`. The mapping is built
  from the image's **raw** store under DICOM keywords, so the aligner sees
  the source text, for example `"['A', 'R']"`, `180.0`, `"HOLOGIC, Inc."` and
  the uncollapsed `ViewPosition`. That avoids the silent-UNKNOWN cases in
  interop §4.2, which come from passing the library's enums. `Alignment` is
  a frozen, hashable dataclass, so there are about 16 distinct values and
  they are interned.
- **Issues:** INFO `alignment_unknown`, one per table with counts by
  `Manufacturer` and `FinalImageType`, in the spirit of the Q-A1 audit
  output. It is not per image, because unknown alignment is an expected
  state for some manufacturers.
- **Projection:** `images` gains `alignment_chest_wall` and
  `alignment_superior` (string: `left`/`right`/`top`/`bottom`/`unknown`, NA
  when `None`).
- **Identity spaces:** alignment is space-free (identity design coordination
  point iii).

### 8.2 Re-align APIs (never applied by default)

```python
class MammogramImage:
    def frame(self, target: Optional[Alignment] = None) -> "ImageFrame":
        """Describe this image's stored pixel frame realigned into ``target``.

        ``target`` defaults to the reference alignment (chest wall left,
        superior top). Returns the frame label, the aligned (height, width)
        (swapped by a quarter turn), and pixel spacing in that frame (also
        swapped). Pure description; no pixels are read.

        Raises
        ------
        AlignmentUnknownError
            ``alignment`` is None or not known (ValueError subclass).
        """

    def realign_pixels(self, pixels: Any, target: Optional[Alignment] = None) -> Any:
        """Return ``pixels`` (last two axes rows, columns; DBT (frames, rows, columns)
        allowed) as a view realigned into ``target``. Delegates to
        ``Alignment.realign_image``; does no copying, resampling or reading."""


@dataclass(frozen=True)
class ImageFrame:
    frame_id: str                           # "dicom-pixel" or "aligned:<chest>-<superior>"
    alignment: Alignment
    shape: Optional[Tuple[int, int]]        # (height, width) in this frame
    pixel_spacing: Optional[Tuple[float, float]]


class RegionOfInterest:
    def realigned(self, target: Optional[Alignment] = None) -> "RegionOfInterest":
        """Return an unregistered copy of this ROI in ``target``'s frame.

        Uses the inclusive form (``inclusive_coordinates``, ALIGN-6) and the
        image's stored (height, width) through ``Alignment.realign_box``. The
        copy's ``coordinate_frame_id`` is the target frame label and its
        lineage (I-10) names this ROI. Frame indices are unchanged.

        Raises
        ------
        AlignmentUnknownError
            The image has no known alignment.
        ValueError
            Fractional coordinates (no inclusive form) or out-of-bounds boxes;
            clipping stays with consumers (Q-A2).
        """
```

**Naming.** Q5 removes `RegionOfInterest.realign(offset, scale)` and
`resize`. The new verb is `realigned`, not `realign`, for two reasons. Old
call sites then fail loudly instead of reaching a method with a different
meaning. And the name says that it returns a copy and never mutates. The
migration row for the Q5 removal points to `realigned` for orientation and to
the consumer recipe for scale and crop.

**Not added:** batch realignment of a `Selection`, clipping, and resampling.
Those are processing and belong to consumers (interop §5.2).

### 8.3 Coordinate-frame labels (Q-A4)

| Label | Meaning | Set by |
|---|---|---|
| `"dicom-pixel"` | The image's stored DICOM pixel frame, the EMBED `ROI_coords` frame | The loader, on every loaded image and ROI ◆ (it is `None` today) |
| `"aligned:<chest>-<superior>"`, e.g. `"aligned:left-top"` | Realigned into that alignment; `"aligned:left-top"` is the reference | `realigned()` and `frame()` |
| Any other text | Consumer-defined | Consumers, as today |

Curation already prefers an explicit label (README C-CURATION). The label is
set at load, so `coordinate_frame_id is None` no longer means "stored frame".
That is a silent change (§11).

### 8.4 The Python floor (Q10)

**Decision (maintainer, 2026-11-24): embed-data-graph and embed-roi-curation
both move to Python 3.12.** Curation pins 3.11 today, so its floor and pin
change together with this library's (CORE2-11). The floor was chosen from the
options below; 3.10 was not a candidate, because it reached end-of-life in
October 2026, like 3.9 a year before it.

**Downstream evidence** (read from each repository's `pyproject.toml`,
`uv.lock` and `.python-version`):

| Project | Declared floor | Pinned interpreter |
|---|---|---|
| embed-roi-curation (depends on this library) | `>=3.11` | 3.11 |
| embed-mcp | `>=3.11,<3.14` | — |
| lunit-p2-eval | `>=3.12,<3.14` | 3.12 |
| mammo-aligner | `>=3.10` | 3.13 |
| embed-label-pipeline, mammo-landmark-pipeline | no Python project yet | — |

| Floor | For | Against | Verdict |
|---|---|---|---|
| 3.11 | Matches curation's declared floor and pinned interpreter, so no downstream change is needed. Faster interpreter than 3.9 and 3.10. Gives `typing.Self`, `tomllib`, exception groups and fine-grained tracebacks. Supported until October 2027. | Less than a year of upstream support left, so another bump follows in 2027. | Not chosen |
| **3.12** | Supported until October 2028. PEP 695 generics (`class Parser[T]`, `type` aliases) and `typing.override`, which suit the `Parser`/`View` registry (§6.1). | Breaks curation, which pins 3.11, unless curation moves in the same release. | **Chosen**, with curation moving too. Every project environment is managed by `uv`, which installs the interpreter it needs, so server interpreter availability is not a constraint. |
| 3.10 / keep 3.9 | — | Both are end-of-life | Rejected |

**Rejected ways to avoid the bump:** an optional import with `alignment`
`None` on old interpreters, because graph content would then depend on the
environment; and vendoring the aligner, because it would create two copies of
the orientation logic. The probe found that mammo-aligner 0.3.0 runs on 3.9.6
from source, but that no longer matters: the floor moves for its own sake.

**What moving the floor touches:** `requires-python`, the CI matrix,
`[tool.mypy] python_version`, AGENTS.md's "preserve Python 3.9
compatibility" bullet, and the version strings in the README and integration
guide. Code can then use `X | Y` unions in annotations, built-in generics
(`list[str]`) and `match`. A mechanical modernization pass is optional and
belongs in its own commit, not in feature commits.

**Dependency form.** Both libraries are installed from git, so
`dependencies = ["mammo-aligner @ git+https://github.com/<owner>/mammo-aligner@v0.3.0"]`
is consistent with how this library is installed today. A direct reference
blocks a future PyPI release of this library until the aligner is on PyPI
(interop A5). The aligner has no runtime dependencies, so it adds no
transitive weight.

**Reversed interop positions.** Q-A3 supersedes principles 1 and 3 ("plain
values, no shared types, no dependency") and rejections in interop §5.2. The
library's own `PatientOrientation`, `FovRotation` and `FovHorizontalFlip`
stay as representation types (curation imports them from `core.primitives`),
and the aligner types appear only in `alignment` and the realign APIs.
Whether to collapse the duplicates is O-5.

## 9. Fit with the identity-spaces design

The identity design (§6.1) listed six assumptions about this design. All
six hold, and I found no conflict that needed escalation through the lead.

| Identity design assumption | This design |
|---|---|
| 1. One store per entity, with provenance `(table, release, column, space)` | Yes. Table and release are per segment and space is per column slot (§4.1); this layout is what makes the memory budget work (S1). |
| 2. One column map with a `space` field; `IDENTITY_COLUMNS` folds in | Yes: `ColumnRule.space` and `role` (§5.2). `AMBIGUOUS_IDENTITY_COLUMNS` becomes `TableSpec.header_space_columns`. |
| 3. Typed views are parsed views; dates parsed by D2 per space; typed dates read the primary space | Yes: `View.space="primary"` for typed dates. `SpaceIds` is a view with `space="each"`. |
| 4. Raw-column projection honors `spaces=` | Yes. `source_values` and `source_columns=` filter by slot space (§7.1). |
| 5. Reconcile per `(column, space)` | Yes. A slot is `(column, space)`, so the same column name in two spaces is two slots. |
| 6. `header_space=` is a per-table load option like `release` | Yes: both are `SourceTable` fields (§10.5), and `load_embed` keeps `header_space=` as a mapping. |
| Point (ii), O2: unrequested PHI columns are not stored | **Agreed.** This is the one exception to G1. It is recorded as INFO `phi_columns_not_loaded` with names only, and `spaces=` restores full storage. |
| Point (iii): alignment is space-free | Yes (§8.1) |

**Pending revision.** The identity-spaces design is being revised for the
maintainer's naming rules. Re-check this section when that revision lands.
Space names and member names may change; the structural fit (space per
column slot, one column map, identity resolution before routing) should not.

**Ordering in the loader.** Identity and space resolution (identity §4.5
steps 1 to 4) runs **before** level routing. The router needs primary keys
to find the entities whose segments it writes, and rows that resolve no
primary identity become unresolved records whose payload keeps every column
(`row` level).

**One shared decision.** Path-parsed facts (patient, study, series and SOP
from `cohortN/...` paths) are a parser output, `embed_path(space)`. They are
typed views, not raw store entries, because no source column holds them
separately. That is what keeps the identity design's rule 1 (path facts stay
in the path's space) structural.

## 10. Room for later modalities

### 10.1 What the store already gives

- **Other manufacturers' mammograms.** Their columns are the same V1c DICOM
  keywords, so nothing new is needed for storage. Per-manufacturer parsing
  differences live in parsers: the aligner already handles Hologic and GE
  through FOV and needs orientation for others. The audit's per-manufacturer
  agreement table tells which parsers need work.
- **MR and ultrasound tables.** Their columns land in the store at `image` by
  default (`TableSpec(grain="image")`), with no new adapter. The values
  curation needs per MR slice, such as `ImagePositionPatient`,
  `ImageOrientationPatient`, `SliceThickness`, `FrameOfReferenceUID` and
  `TemporalPositionIdentifier`, are present raw from day one. Parsers for
  them (`dicom_multi(3, float)`, `dicom_multi(6, float)`) are additive.
- **MagView MR and US finding columns** are already stored on findings
  (§5.4).

### 10.2 The image model (replaces C-MOD)

```text
Image (modality-neutral: identity, aliases, spaces, store, exam/patient refs,
       height/width/frame_count, coordinate_frame_id, rois, stack_id)
├── MammogramImage   (laterality, view, DBT form, orientation/FOV, alignment)  — today's class
├── MRImage          (later: per-member geometry views, temporal position)
└── UltrasoundImage  (later: frame-time and cine views)

ImageStack (new kind "stack"; created only where declared, §10.3)
  stack_id, members in source order, series-level store, frame resolution
```

- `MammogramImage` keeps its class name and constructor (curation freeze).
  `Image` is a new base class. The `image` registry kind and the `images`
  table stay. Whether MR and US get their own tables or a `modality` column
  with appended per-modality columns is decided in CORE2-13's design step.
- **US cines** and other single-file multi-frame objects (Enhanced MR,
  Hologic and GE DBT) are one image with `frame_count`. They need no stack,
  but they use the same frame-resolution API (§10.4).

**Decision (maintainer, relayed 2026-11-24): `ImageStack` is in.** In the
maintainer's words: "since we're adding both series-based MRIs and DBTs I
can't see a way around handling these in some sense". Curation has withdrawn
I-4's "No Series/Volume entity is requested"; that sentence only kept the
request small. Curation will read stack membership from the graph. Volume
assembly, spatial sorting and geometry maths stay in curation, because they
are processing under §0.

### 10.3 `ImageStack`

**What a stack is, and is not.** A stack is the ordered set of image files
that one series supplies, in **source order**. It is not a spatial volume,
and it promises no spatial consistency (curation requirements a and b).

| Requirement (curation) | Design |
|---|---|
| **(a) A series is not a volume.** DCE series hold several temporal positions under one SeriesInstanceUID. | One stack per series. Each member carries a parsed `temporal_position` view (`TemporalPositionIdentifier`, raw kept). `stack.groups(by="temporal_position")` returns read-only ordered sub-sequences, which are views and not registered entities. A sub-stack therefore needs no identity of its own, and nothing calls a group a volume. |
| **(b) Source order is not spatial order.** | Members are ordered by the stack's declared `order_by`, `InstanceNumber` by default, documented as **source order**. Ties and missing values are not broken silently: the order becomes unknown, with WARNING `stack_order_ambiguous`. No sort by `ImagePositionPatient`, and no check for orientation or duplicate positions. Those stay in curation. |
| **(c) Siemens per-frame DBT.** Declare which ordering defines the frame index and its base, never infer it, and give each stack a stable `stack_id`. | A stack exists only where a `StackRule` declares it (below). The rule names `order_by` and `index_base`. There is no default rule for mammography tables, because Siemens is unvalidated, so V1c rows never form stacks unless the caller passes one. `stack_id` is the primary-space SeriesInstanceUID, plus the value of the rule's optional `split_by` column when one is declared. It is deterministic across loads and survives `partition` and pickling. `stack.key_in(space)` gives it in another identity space. |
| **(d) ROI attachment.** A GSPS that references a per-frame SOP UID must resolve to (stack, frame index). | `graph.locate_frame(sop_uid, *, space=None) -> Optional[FrameRef]` resolves any SOP UID to its image and, when the image is a stack member, its stack and frame index. **ROIs attach to the member image**, the file the annotation references, so ROI keys `(image_id, roi_key)` and the curation freeze are untouched. An ROI whose frame evidence spans several files of a stack carries `frame_index_space="stack"`, and its `source_frame_indices` are then stack frame indices. The default is `"file"`, which is today's meaning. No ROI is stored on the stack itself. |
| **(e) One frame-resolution API** for multi-file series and single-file multi-frame objects | §10.4 |
| **(f) Placement of attributes.** Series-level: SeriesDescription, ImageType, FrameOfReferenceUID, SeriesNumber, and the series UID in each space. Per-member geometry stays on members. | The column map gives these the level `stack` for stacking tables. Per-member geometry (`ImagePositionPatient`, `ImageOrientationPatient`, `PixelSpacing`, `SliceThickness`) stays at `image`, raw plus parsed (`dicom_multi`). When members disagree on a stack-level column, the stack stores `Conflict(candidates)`, and each member keeps its own raw value in its segment ("spill-down"). No member's value is lost, and nothing is duplicated when members agree. The series UID in each space is a `SpaceIds` view on the stack (identity-spaces.md §4.3). |

```python
@dataclass(frozen=True)
class StackRule:
    """Declares that rows of one table form ImageStacks, and how frames are ordered.

    Parameters
    ----------
    group_by : str
        Semantic name of the grouping column; ``"series_instance_uid"``
        (bound per table, resolved in the primary identity space).
    order_by : str
        Semantic name defining source order, e.g. ``"instance_number"``.
        Documented as source order, never spatial order.
    index_base : {0, 1}
        Base of the source's own frame numbering when ``order_by`` values are
        used as frame numbers. Public frame indices are always 0-based
        positions in source order; this field only records how to convert.
    split_by : str, optional
        Semantic name whose value further splits a series into stacks; None
        (default) keeps one stack per series. DCE temporal positions are
        exposed through ``groups``, not split, unless a rule says otherwise.
    """


class ImageStack(MutableEntity):
    kind = "stack"
    stack_id: str
    rule: StackRule

    @property
    def members(self) -> Tuple[Image, ...]:
        """Member images in source order; raises StackOrderError (ValueError)
        when the order is ambiguous (missing or duplicate ``order_by`` values)."""

    @property
    def frame_count(self) -> int: ...

    def groups(self, by: str) -> Mapping[Hashable, Tuple[Image, ...]]:
        """Members grouped by a parsed member view (e.g. ``"temporal_position"``),
        each group in source order. Read-only; groups are not entities."""
```

`ImageStack` stores its own `source_values` (series-level columns), takes
part in partition, select and pickle like every other kind, and projects to
a new `stacks` table plus a `stack_id` column appended to `images`.

### 10.4 One frame-resolution API

```python
@dataclass(frozen=True)
class FrameRef:
    """One frame located in the graph.

    image_id : str            the file (image) holding the frame
    frame_in_file : int       0-based frame within that file (0 for single-frame files)
    stack_id : str or None    the stack, when the image is a stack member
    stack_index : int or None 0-based position in the stack's source order
    """

def resolve_frame(owner: Union[Image, ImageStack], index: int) -> FrameRef:
    """0-based frame ``index`` of a single-file multi-frame image (Hologic DBT,
    Enhanced MR, US cine) or of a stack (Siemens per-frame DBT, MR series),
    as one call. Raises IndexError out of range and StackOrderError when the
    stack's order is ambiguous."""

graph.locate_frame(sop_uid: str, *, space: Optional[str] = None) -> Optional[FrameRef]
image.frames -> Tuple[FrameRef, ...]     # one per frame in the file
stack.frames -> Tuple[FrameRef, ...]     # flattened over members, source order
```

All public frame indices are 0-based positions. Source numbering, such as a
1-based `InstanceNumber`, is converted only through the declaring rule's
`index_base`. The library never infers it.

### 10.5 Generic table input and releases

```python
@dataclass(frozen=True)
class SourceTable:
    """One input table with its load-time declarations.

    Parameters
    ----------
    name : str
        A load_embed table name (``"images"``) or a new name declared in ``spec``.
    rows : TableInput
        Mapping rows or a DataFrame.
    release : str, optional
        Release label stored in every segment's provenance and used to select
        release-scoped column rules.
    header_space : str, optional
        Identity space of ambiguous DICOM header columns (identity-spaces.md).
    spec : TableSpec, optional
        Grain and reachable levels for a table the library does not know yet;
        unknown columns then follow §5.3 with this grain.
    stacks : StackRule, optional
        Declares that this table's rows form ImageStacks (§10.3). None (the
        default for every built-in mammography table) creates no stacks.
    """

load_embed(sources=[SourceTable("images", v1c_df, release="v1c"),
                    SourceTable("mr_images", mr_df, release="v2", spec=TableSpec("mr_images", grain="image", reaches=("patient", "exam", "image")))],
           into=graph)
```

The 13 keyword table parameters stay. Each one is shorthand for
`SourceTable(name, rows)`. A new EMBED table therefore needs a `TableSpec`,
which is data, and only needs code if it brings a new identity rule.

## 11. Migration

Every row below goes into the CHANGELOG migration table (README §4). There
are no stubs.

| Kind | Old | New | Action | Item |
|---|---|---|---|---|
| schema | Unbound columns dropped | Stored in `entity.source_values`; `source_values` table; `source_columns=` | None (additive) | CORE2-6, CORE2-9 |
| behavior | A table fills only its grain; an exam column on findings or images rows is ignored (P5) | Columns fill their level from any table | Check exam fields previously filled only by `exams`/`magview` | CORE2-6 ◆ silent |
| behavior | `columns={"findings": …}` also rebinds MagView finding columns (LOAD-11) | Kept for typed-view bindings. Level routing is by column map, so raw values are stored under their physical names whatever the binding. | None | CORE2-6 |
| behavior | Exam fields set by a later table override earlier ones silently (refresh) | Unchanged typed value; INFO `conflicting_value` (`reason="cross_table"`) when raw values differ | Filter by code | CORE2-5 ◆ |
| key | Conflict codes `conflicting_<grain>_<field>`, `conflicting_clinical_values`, `conflicting_image_values`, `conflicting_history_field` | `conflicting_value` with `grain`/`field`/`column` | Filter by context | CORE2-5 ◆ (LOAD-6 table) |
| key | `image_numeric_parse`, `image_flag_parse`, `body_measurement_numeric_parse` | `value_parse` | Filter by context | CORE2-7 ◆ |
| schema | UX-3 `unused_columns` (planned) | `default_level_columns` (INFO) | — | CORE2-6 |
| schema | `images` columns | `+ pixel_spacing_row/column, imager_pixel_spacing_row/column, patient_orientation_row/column, source_patient_orientation, fov_rotation_degrees, fov_horizontal_flip, fov_origin_row/column, source_image_laterality, source_series_laterality, alignment_chest_wall, alignment_superior, …` appended | None | CORE2-8, CORE2-10 |
| behavior | Loaded images and ROIs have `coordinate_frame_id=None` | `"dicom-pixel"` | Treat `"dicom-pixel"` as the stored frame | CORE2-10 ◆ silent |
| removed | `RegionOfInterest.realign`, `resize` (Q5) | `roi.realigned(target)` for orientation; recipe for scale and crop | Rewrite | Q5 + CORE2-10 |
| behavior | Python ≥3.9 | Python ≥3.12 | Upgrade the interpreter to 3.12 | CORE2-11 ◆ |
| import | — | Runtime dependency `mammo-aligner` (git) | Installed automatically | CORE2-10 |
| schema | `to_dict` keys | `+ source_values` and `source_conflicts` only with `source=True` | None | CORE2-9 |
| behavior | `tables()` builds every table | `source_values` is built only when named | Name it | CORE2-9 |

Pickles from 0.3.x are already invalid (README §4).

## 12. Roadmap items and their effect on the existing plan

### 12.1 CORE2 items

| ID | Phase | ◆ | Effort | Item |
|---|---|---|---|---|
| **CORE2-0** | C0 (now) | | S | Extend `embed_coverage_audit.py` (§5.3 gaps): procedure, pathology and registry levels; finding constancy with and without side; a `patient@exam` flag; cross-table agreement for columns that share a name or meaning; release labels; `column_levels.json` in the generator's format. Coordinate with ID-1, which extends the same script. |
| **CORE2-1** | S | | S | Golden scaffolding for the rewrite: snapshot every typed attribute of every entity (beyond `to_dict`) for the Phase S fixtures. Add a memory and time benchmark of `load_embed(images=…)` with 150 columns at 100k rows to `graph_loading.py`, to measure G5. Ask the maintainer for one server measurement on full V1c. |
| **CORE2-2** | 2 (before 4a) | | M | `core/source_store.py`: `Provenance`, `Conflict`, `SourceValue`, `SourceValues`, segment and layout interning, `MutableEntity.source_values` and `source_status`; deepcopy and pickle (with UX-8b). No loader use yet. Additive. |
| **CORE2-3** | 2 | | M | `sources/embed/column_map.py` (`Level`, `ColumnRule`, `TableSpec`, `COLUMN_MAP`), `tools/generate_column_map.py` (hand + catalog export + evidence), and the parity test against `DEFAULT_COLUMNS`. Folds in ID-3's `IDENTITY_COLUMNS` and the space field. |
| **CORE2-4** | 2 | | M | `core/parsers.py`: `Parser`, `View`, `ParseError`, and the scalar parsers (D2 dates from Phase 0 `core/dates.py`, codes, enums, numbers, flags, text, identifier). `value_parse` reuses Phase 0 step 6. |
| **CORE2-5** | 2 (replaces 5.2) | ◆ | L | `_reconcile.py` over segments (§4.5): row grouping by level key, per-slot combine with `parser.compare`, refresh and merge segment rules, `Conflict` storage, `conflicting_value` (registered with LOAD-6). Replaces LOAD-4. Issue codes change (◆); values stay golden-equal. |
| **CORE2-6** | 2 (replaces 5.7) | ◆ | L | Level router: every column of every table is written to its level's segment after identity resolution (ID-4 runs first). MagView projection is replaced by routing. Unknown columns follow §5.3, with `default_level_columns`. Unrequested PHI columns are skipped (O2). Fixes P5 (◆ silent). Adapters keep identity, splits, procedures/pathology and ROIs only (LOAD-7, reduced). |
| **CORE2-7** | 2 (replaces 4a MODEL-5 and 5.8 LOAD-9) | ◆ | L | `VIEWS` per entity kind, materialized after routing (§4.6, §6.2). The existing typed attributes come from views, with golden-equal output. Parity tests: views against annotations. `value_parse` replaces the per-adapter parse codes (◆). |
| **CORE2-8** | 2 (after CORE2-7; was C1/ALIGN) | ◆ | M | New parsers and views: orientation (ALIGN-1 total parse; `coerce` keeps raising while the curation freeze holds), FOV, spacing, source laterality, `ContentTime`/`ProtocolName` lossless, MagView `loc`, bits stored, photometric interpretation, presentation intent, series and instance number, detector and device, implant present, body-part thickness, compression force. Appended columns per batch. |
| **CORE2-9** | 2.6 (replaces TAB-5; before TAB-6) | ◆ | M | Grain schemas generated from views plus structural columns, with a golden order test; the `source_values` table; `source_columns=`; `to_dict(source=)`; `IMAGE_DICOM_KEYWORDS` and `dicom_attributes()` from view inputs (ALIGN-5, Q-A6). The generated column reference follows (TAB-9). |
| **CORE2-10** | 2 (after CORE2-8 and CORE2-11) | ◆ | M | mammo-aligner dependency; the `alignment` view; `alignment_*` columns; `ImageFrame`, `frame()`, `realign_pixels()`, `realigned()` (needs ALIGN-6 and I-10 lineage); `"dicom-pixel"` labels (Q-A4); `AlignmentUnknownError`. ALIGN-10's interop test becomes an ordinary test. |
| **CORE2-11** | 0 (decided: Q10) | ◆ | S | Python floor 3.12: `requires-python`, the CI matrix, `[tool.mypy] python_version`, AGENTS.md, the README and integration guide, and a CHANGELOG row. It lands early in Phase 0 so later code can use 3.12 syntax, such as PEP 695 generics in the parser registry. The paired change in embed-roi-curation (`requires-python = ">=3.12"`, `.python-version`, lock) lands in that repository at the same time. |
| **CORE2-12** | 2 | | M | `SourceTable`, `TableSpec`, `release=` and `load_embed(sources=…)`; release-scoped column rules. Additive. |
| **CORE2-13** | After 0.4.0 (Q9 order) | ◆ | S design, then L per modality | Replaces C-MOD. (1) A short design step: the `Image` base class, the MR/US table shape, and confirmation of the ROI attachment rule with curation. (2) `ImageStack`, `StackRule`, the `stack` level and spill-down, `FrameRef`, `resolve_frame` and `graph.locate_frame` (§10.3–10.4), the `stacks` table and `images.stack_id`. Tests use synthetic DCE (two temporal positions under one series), Siemens-shaped per-frame DBT with an explicit rule, and an ambiguous-order case. (3) Other manufacturers, including Siemens per-frame DBT. (4) MR. (5) US single-frame and cine. |
| **CORE2-14** | 4 | | S | Docs: a "Source values" section in `contract.md` (levels, conflicts, provenance, the opt-in raw projection); generated level and parser reference; a user-guide recipe ("find a column the library does not parse"); a runnable `examples/source_values.py`. NumPy docstrings on every new public member. |

**Order.** CORE2-0 runs now, alongside C0. CORE2-1 runs in Phase S. Then
CORE2-2 → 3 → 4 → 5 → 6 → 7 in Phase 2, in place of steps 4a, 5.2, 5.7 and
5.8. CORE2-8, 9 and 10 follow. CORE2-11 is decided before CORE2-10. ID-4 to
ID-6 interleave after CORE2-3 and before CORE2-6, because routing needs space
resolution.

### 12.2 Existing items: superseded, changed, unchanged

| Status | Items |
|---|---|
| **Superseded** (do not implement as written) | LOAD-4 → CORE2-5. LOAD-9 → CORE2-7. MODEL-5 → CORE2-2 + CORE2-7. TAB-5 → CORE2-9. C1 → CORE2-8 (choose parsers, not bindings). C2 → resolved by CORE2-6. C-MOD → CORE2-13. ALIGN-5 → CORE2-9. ALIGN-9 → becomes a short recipe for `realigned()` plus the consumer scale/crop recipe. ALIGN-10 → CORE2-10 test. Interop §5.1 principles 1 and 3, and the "no `[aligner]` extra" rejection → superseded by Q-A3 (§8.4). |
| **Changed** | LOAD-7 (smaller: identity, splits and records only). LOAD-11 (inheritance kept for typed bindings only; raw routing is by column map). LOAD-2 and LOAD-3 (land in Phase 0 as planned; CORE2-5 and CORE2-7 then generalize them). LOAD-6 (registry gains `conflicting_value`, `default_level_columns`, `alignment_unknown`, `phi_columns_not_loaded`). LOAD-10 registry pathology slots (the payload is the raw store, so the slots can go instead of being renamed). LOAD-13 (`LoadReport.counts` gains parse-failure counts). UX-3 (`unused_columns` → `default_level_columns`). TAB-6 (builders read parser types). MODEL-10 (warnings are issues from the parser). MODEL-13 (`sources` is the row channel, `source_values` the value channel). MODEL-16 (custom-binding-only pathology fields are views over named columns). D9 and ALIGN-1 to ALIGN-3, 2b, 2c (as parsers in CORE2-8). ALIGN-8 frame convention (`"dicom-pixel"` stamped, Q-A4). ID-3 (folded into CORE2-3). ID-7 (`spaces=` applies to `source_values` and `source_columns=`). |
| **Unchanged** | All of Phase 0, including D2, which CORE2-4 reuses, and I-7. All of Phase 1. D1, D3–D8 and the Phase 3 decisions (CORE-3/4, MODEL-14/15, LOAD-6 severities, D4–D6). CORE-1/2/5–13. TAB-1/2/3/4/7/8/10/11. UX-1/2/4–15. MODEL-1–4/6–9/11/12. ALIGN-6. Q5 removals. REPO-*. Each is still re-checked in P2. |
| **Freeze-sensitive** (curation) | CORE2-7 keeps `MammogramImage` and `RegionOfInterest` constructors and attributes. CORE2-8 keeps `PatientOrientation.coerce` raising. CORE2-10's `"dicom-pixel"` label is a silent change for curation's frame checks. Run the §7.3 smoke test from the interop report. |

## 13. Trade-offs considered

| Decision | Chosen | Alternatives and why not |
|---|---|---|
| Where raw values live | Per-entity segments with shared layouts (§4.2) | A metadata dict (no provenance or routing). A per-value dict (2.5× memory). Graph-owned columnar (needs the graph for every read; partition and select must slice it). |
| Provenance granularity | Per segment (table, release) and per slot (space) | Per value: 4× memory (S1) with no extra information, because values in one segment share their table and release |
| Typed attributes | Materialized views (§4.6) | Lazy: slow reads, and caller overrides impossible |
| Store key | Physical column name, qualified only on declared collisions | Canonical semantic names: would merge `studydate_anon` and `study_date_anon` and hide which table said what (breaks I1) |
| Level for unknown columns | Shipped evidence, else grain | Runtime constancy inference (breaks I4). Always grain (MagView pathology columns would land on findings). |
| Cross-table conflicts | Keep both raw; typed view follows today's mode rule | Collapse raw by mode (loses the earlier table's value). Always unknown (changes today's refresh behavior). |
| Raw projection | Long table by name + opt-in wide | Wide by default: unstable schema, doubled cost |
| Alignment type | The aligner's `Alignment` used directly | A wrapper type, which recreates the duplicate-type hazard |
| Python floor | Raise to 3.12, with curation moving too (decided) | 3.11 (matches curation today, but upstream support ends October 2027); 3.10 (end-of-life); optional import (environment-dependent graphs) |
| Unrequested PHI columns | Not stored (O2) | Store hidden: faithful to G1, but puts PHI in default pickles |

## 14. Open questions for the maintainer

- **O-1. Store name.** `entity.source_values` (recommended), because
  MODEL-13 reserves `source`/`sources` for row references. Is that right?
- **O-2. Raw projection naming.** Is the `src.<column>` prefix acceptable,
  or would you prefer bare EMBED names, which collide with parsed columns
  such as `height`, `width`, `laterality` and `modality`?
- **O-3. Cross-table conflicts in refresh.** Is INFO right for "the image
  table's `study_date_anon` disagrees with MagView's `studydate_anon`", or
  is a disagreement on an identity-adjacent column a WARNING?
- **O-4. Releases.** Should a newer release override an older one for the
  same column on the same entity, which needs a declared release order? Or
  should disagreement stay a conflict (the default here)?
- **O-5. Duplicate orientation types.** With mammo-aligner a hard dependency,
  should the library's `FovRotation`, `FovHorizontalFlip` and
  `PatientOrientation` become the aligner's types after the curation freeze
  lifts? Or should they stay as representation types (this design)?
- **O-6. Issue volume.** Should per-entity `value_parse` issues be capped per
  `(table, column)` once a count is in `LoadReport.counts`? At V1c scale a
  systematic failure is millions of issues.
- **O-7. Catalog export.** May `tools/generate_column_map.py` read an export
  of the internal catalog (feature → object), or should the map be built
  from hand rules and audit evidence only?
- **O-8. Pathology specimen.** The catalog models `pathology_specimen`
  separately from pathology observations. This design stores specimen
  columns on `Pathology`. Do you want a specimen level later?
- **O-9. Decided:** `ImageStack` is in (§10.2–10.4), shaped by curation's
  requirements (a)–(f). One point remains for curation to confirm in
  CORE2-13's design step: ROIs attach to member images, with
  `frame_index_space="stack"` for ROIs that span files.
- **O-10. Decided:** both libraries move to Python 3.12. Environments are
  managed by `uv`, so nothing remains open.
- **O-11. Decided:** about 4 GB per million images is acceptable, and lower
  is better. CORE2-1 measures the real figure. The `keep_source=` fallback is
  not planned. Interning and shared layouts stay the levers.
