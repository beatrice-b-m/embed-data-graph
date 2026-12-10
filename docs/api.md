# EMBED Data Graph API reference

This reference specifies the behavior defined by the [contract](contract.md).
See the [user guide](user-guide.md) for runnable examples.

Public classes, properties and entry points carry inline usage contracts for
editor hovers and `help()`. For example, inspect `help(load_embed)`,
`help(DatasetGraph.partition)`, or `help(RegionOfInterest.from_embed_coordinates)`
after importing them from the package root. Field descriptions appear in class
help and alongside annotated fields. The distribution includes `py.typed`;
there is no separate stub package.

Graph lookups return a typed entity or `None`; collection properties contain
live entities. Selection overloads use the eight supported literal level names
to retain the type of iterated objects and callback parameters. Dynamic level
variables should be annotated with the corresponding `Literal` choices.
Mutation `**fields` intentionally remains open for consumer attributes; consult
the entity constructor for ordinary fields and their types. ROI factory overloads
expose base constructor options and preserve arbitrary subclass forwarding.
These annotations do not introduce runtime validation or new root exports.

## Public surface

This table is the supported surface; `tests/packaging/test_public_surface.py`
checks it against `embed_data_graph.__all__`. Import these names from
`embed_data_graph`:

| Name | Kind | Purpose |
|---|---|---|
| `load_embed` | function | Load EMBED tables into a graph |
| `LoadReport` | class | Result of `load_embed`: graph, issues, counts |
| `TableCounts` | class | Rows read and skipped for one loaded table |
| `TableInput` | type | What `load_embed` accepts per table: row mappings or a DataFrame |
| `DatasetGraph` | class | Owns entities, lookups, projections and partitions |
| `Selection` | class | Live entities chosen by `DatasetGraph.select` |
| `Patient` | entity | Patient keyed by `patient_id` |
| `Exam` | entity | Exam keyed by accession |
| `BreastSide` | value | Per-side view of an exam's findings, images, procedures and pathology, with what may concern either side |
| `Finding` | entity | Finding keyed by accession and finding number |
| `Procedure` | entity | Performed procedure keyed by `ProcedureIdentity` |
| `ProcedureIdentity` | value | Patient, date, type and side of a procedure |
| `Pathology` | entity | Pathology bundle |
| `CancerRegistryEntry` | entity | Registry tumor record |
| `UnkeyedRegistryEntry` | value | Registry row without a tumor record ID |
| `UnresolvedClinicalRecord` | value | Procedure or pathology row with incomplete identity |
| `MammogramImage` | entity | Image metadata keyed by `image_id` |
| `RegionOfInterest` | entity | ROI keyed by image and ROI key |
| `Box` | value | Half-open ROI box |
| `embed_box` | function | Convert a box to EMBED inclusive pixels |
| `RealignedImage` | value | `image.realigned()`: pixels, ROIs, shape and spacing in a target alignment |
| `AmbiguousLookupError` | exception | A one-result lookup matched several entities; `candidates` holds them all |
| `AlignmentUnknownError` | exception | `realigned()` on an image whose alignment is unknown; names the missing inputs |
| `Code` | value | Source code with its meaning |
| `Laterality` | enum | Breast side |
| `ViewPosition` | enum | Mammography view |
| `ImageModality` | enum | Image modality |
| `DbtForm` | enum | DBT image form |
| `ViewModification` | enum | View modifier |
| `Issue` | value | One loading or validation diagnostic |
| `IssueSeverity` | enum | Issue severity |
| `SourceRef` | value | Physical source row reference |
| `SourceValues` | mapping | `entity.source_values`: every raw source column on an entity |
| `SourceValue` | value | One raw column value with its provenance |
| `Provenance` | value | Table, release, scope and load of one segment |
| `Conflict` | value | Disagreeing raw values kept for one column |
| `validate` | function | Read-only quality inspection |
| `ValidationResult` | value | Result of `validate` |

Supported specialist modules hold types that entities return or that need a
module of their own:

| Module | Contents |
|---|---|
| `embed_data_graph.clinical.attributes` | Patient attribute observations and resolution |
| `embed_data_graph.clinical.findings` | Finding record types |
| `embed_data_graph.clinical.histories` | Reported medication, procedure and cancer history |
| `embed_data_graph.clinical.incomplete` | Records kept without a complete identity |
| `embed_data_graph.core.anatomy` | Anatomical position, quadrant and clock values |
| `embed_data_graph.core.identity` | `SpaceIds` (what `entity.ids` holds), the `Space` type and `SPACES` |
| `embed_data_graph.core.parsers` | `Parser`, `ParseError`, scalar parsers and plausibility ranges |
| `embed_data_graph.core.source_store` | `SourceConflictError`, `raw_values_agree` and the segment types behind `source_values` |
| `embed_data_graph.sources.embed.issue_codes` | `ISSUE_SEVERITY` and the `IssueCode` type |
| `embed_data_graph.core.tabular` | `TableSchema`, `TableName`, `TABLE_NAMES`, `Scalar`, `SourceColumns`, `SOURCE_PREFIX` |
| `embed_data_graph.sources.embed.columns` | `DEFAULT_COLUMNS`, the `resolve_columns` resolver and `ResolvedTable` |
| `embed_data_graph.sources.embed.spaces` | `classify_columns`, `TableSpaces`, `PHI_EXCEPTIONS`, `TableVersion` and the original-only name sets |
| `embed_data_graph.sources.embed.specs` | `TableSpec`, `ColumnRule`, `TABLE_SPECS` and the level, role and space types |
| `embed_data_graph.sources.embed.views` | `View` and `VIEWS`: the parser that types each exam and image attribute from its source field |
| `embed_data_graph.sources.embed.vocabulary` | EMBED code vocabularies |

Other modules, and every underscored name, are internal and may change
without a migration note.

## Identity, relationships, and mutation

The graph holds eight entity kinds, each keyed by its source identity:
patient (`patient_id`), exam (`accession_number`), finding
(`(accession_number, finding_number)`), procedure (`ProcedureIdentity`),
pathology (`identity`), registry entry (`(patient_id, record_id)`), image
(`image_id`) and ROI (`(image_id, roi_key)`).

Every entity reaches its parents through typed read-only properties, so
`graph.parents` is needed only for generic code:

| Entity | Upward properties |
|---|---|
| Exam | `patient` |
| Finding | `exam`, `patient` |
| Procedure | `exams` (attached directly), `findings`, `patient` (named by its identity) |
| Pathology | `procedures`, `findings`, `exams` (attached directly), `patient` |
| CancerRegistryEntry | `exams`, `patient` |
| MammogramImage | `exam`, `patient` |
| RegionOfInterest | `image`, `exam`, `patient` |

Each returns None or `()` when the entity is not in a graph or the parent is not
registered. Findings do not link to images or ROIs.

For repeated EMBED numbers with different populated sides, `load_embed` assigns
opaque distinct `finding_number` values and sets
`Finding.source_finding_number: Optional[str]` to the original number. The field
is None on ordinary findings; it is serialized and copied but is not a key field.
Use `exam.findings` or `exam.breast_sides` to retrieve the split objects;
`graph.finding(accession, original_number)` returns None. Partial loads retain
split keys. Generated keys avoid source-number collisions; if a later source
number collides, the generated key is rekeyed and its explicit links follow it.
See the [identity contract](contract.md#semantic-identity-and-ownership) for
missing sides, first-split ownership, and unresolved clinical links.

Entities store the *keys* of related entities, never object pointers: a
finding stores its exam's accession, an ROI its image's ID, a procedure the
keys of its findings and exams (`finding_references`, `exam_references`),
pathology the keys of its procedures, findings and exams, and an exam its
owner (`patient_id`), linked accessions and registry assignments. The graph
resolves these keys through indexes, so entities can be registered in any order
and a relationship appears once both ends are present. `unresolved_references`
lists stored keys whose target is absent. Collections such as `exam.findings`,
`finding.procedures` or `patient.exams` are resolved on access; an entity
without a graph has none. Adding a child to an entity without a graph first
registers it in a new graph.

One accession has one `Exam`; its `asserted_patient_ids` retains all source
claims, kept per source table and `release=`. Conflicting claims leave
`patient_id` unset until `graph.assign_patient(exam, patient_id)` chooses
ownership explicitly; an exam is never moved to a later claim. That
choice persists on reload; source identities are unchanged. A load that leaves
an exam claimed by several patients reports `exam_patient_conflict` (subject
the exam, context `{accession_number, patient_ids, owner, owner_explicit}`),
and one whose images put one `series_instance_uid` under several patients
reports `series_patient_conflict` (no subject; context lists the series,
patients and image IDs).

Each entity has `graph` (zero or one owner), `update(**fields)`, and
`rekey(**key_fields)`. `update` rejects a name the entity does not have, so a
typo raises `ValueError` instead of adding an attribute; pass
`update(allow_new=True, ...)` to add a consumer attribute. Changing a key, reference or source-alias field of a
registered entity, by `update`, `rekey` or plain assignment, goes through the
graph. A key change is propagated: every entity that stored the old key stores
the new one, and entities whose own key includes it (findings of a rekeyed exam,
ROIs of a rekeyed image) are rekeyed too. The whole change is checked for key
and source-SOP collisions before anything is modified. A patient rekey keeps its
exams (their owner becomes explicit) and leaves source claims, image patient
claims and procedure or registry identities unchanged.

Graph methods: `register(entity)`, `attach(parent, child)`, `detach(parent,
child)`, `update(entity, **fields)`, `rekey(entity, **fields)`, `pop(entity)`,
`remove(entity)` and `replace_rois(image, rois)`. `detach` removes an optional or
many-valued containment and refuses one that is part of the child's key.
`children`, `parents`, `descendants` and `ancestors` expose the structure.

Lookups return the entity, or None when nothing matches; when several entities
match, the space-qualified lookups and `registry_entry` raise
`AmbiguousLookupError` (a `LookupError`) whose `candidates` holds every match,
rather than choosing one or answering None: `patient(id)`, `exam(accession)`,
`finding(accession, number)`, `procedure(identity)`, `registry_entry(patient_id, record_id)`, `registry_group(patient_id,
registry_id)` (a tuple), `image(image_id)`, `roi(image_id, roi_key)`,
`source_image(sop_uid)` and `image_at_path(path)` (original images by source
SOP UID or path alias), `roi_at_source(path, position)`, and the generic
`get(kind, key)`, which takes the exact key without normalizing it (use it
for a pathology bundle: `get("pathology", bundle.identity)`). A path is a
location alias, not an identity, so several images may record one:
`image_at_path` and `roi_at_source` raise `AmbiguousLookupError` for such a
path in every space, the primary one included. The
collections `patients`, `exams`, `findings`, `procedures`, `pathology`,
`registry_entries`, `images` and `rois` list every registered entity. The
graph also has `select`, `partition`, `partition_by_validation`, `empty_like`,
`is_context`, `without_space`, the projections below, `to_dict` and the
diagnostic collections `load_issues`, `unresolved_records` and
`unresolved_references`.

Exam relationship methods: `set_patient_claims(exam, patient_ids)` replaces an
exam's source patient claims and reconciles its owner; `assign_patient(exam,
patient_id)` chooses an owner explicitly; `set_linked_accessions(exam,
accessions, merge=False)` and `set_registry_assignments(exam, groups, merge=False)`
replace, or with `merge=True` extend, an exam's links and registry group pointers.

`pop(entity)` moves the entity and everything it contains into a new graph and
returns it (`entity.graph` is the new graph). Contained entities keep their Python
identity. A contained entity that something staying behind also contains, such
as a procedure attached to findings of two exams, stays and is deep-copied into
the new graph. `register` moves an entity from another graph the same way, after
checking every key first. Keys pointing across the boundary remain unresolved
references until their targets are registered in the same graph.

Linked exams are associations, never containment, and read symmetrically:
`exam.linked_exams` includes exams this one lists and exams that list it.

`select(level=..., predicate=...)` returns a non-owning view. `partition(level=...,
key=...)` returns independent graphs holding deep copies of the grouped entities,
everything they contain, and their ancestors, for which `graph.is_context(entity)`
is True. A grouped patient also brings the registry entries, procedures and
pathology that name it. Copies keep the keys they stored, so relationships to
entities outside a group stay unresolved; a link recorded only on an exam outside
the group is added to the copied exam's `linked_accessions` for the same reason.
The context mark is fixed when the partition is made and ends when the entity is
removed or moved. Copy failures raise an informative error; consumer
`__deepcopy__` hooks are supported.

`empty_like()` returns a new empty graph with this graph's configuration:
`source_scope`, `primary_space`, the PHI label and the per-space column names.
Use it as the fallback when `partition` returns `{}`, or as the graph to
`register` copied entities in; listing constructor keywords by hand misses
configuration added later, and an `anon`-primary graph refuses an image copied
from an `orig`-primary one.

### Identity spaces

The rules are in the [identity-spaces contract](contract.md#identity-spaces);
this section gives the API.

EMBED identifiers come in two spaces: anonymized (`anon`, the `*_anon`
columns) and original (`orig`, PHI, present only on approved servers). A graph
keys every entity in one primary space, `DatasetGraph(primary_space="anon")`
by default; `"orig"` keys by original identifiers. Every typed field and
default lookup is in the primary space. Identifiers in the other space are
stored on the entity, as `entity.ids["orig"]` (a `core.identity.SpaceIds`),
and indexed separately per space:

```python
from embed_data_graph import load_embed

rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1", "numfind": 1}]
graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
exam = graph.exam("A1")
assert exam.ids["orig"].accession == "X1"
assert graph.exam("X1", space="orig") is exam
assert graph.finding("X1", 1, space="orig") is graph.finding("A1", 1)
assert graph.exam("X1") is None and graph.contains_phi
```

`patient`, `exam`, `finding`, `source_image` and `image_at_path` take
`space=`. A value equal in both spaces finds each space's own entity. A
secondary identifier several entities hold (one original image accession
paired with several `acc_anon`) is kept on each, and a lookup by it returns
None rather than choosing. An image also keeps the accession its own rows name
in the other space (`image.ids["anon"].accession` is that row's `acc_anon`), even
when its exam's pair is ambiguous; rows of one image that name different
accessions leave it None with `conflicting_value` (`field="ids.<space>.accession"`). `contains_phi` is True for an `orig`-primary graph,
while any entity holds original identifiers, and once a load read original
columns into the graph or the graph it was copied from; pickle, partitions and
selections keep it and `primary_space`.

`load_embed` reads original columns only on request (`spaces=("anon",
"orig")`); otherwise they are left out of every row, and a `phi` table (original
identifiers only) raises `ValueError`. `sources.embed.spaces.classify_columns`
shows how a table is read: declared spaces from the specs, then pairing (per-load
`phi_pairs=`, then `PHI_EXCEPTIONS`, then stripping `_anon`, case-insensitively),
then the table version for DICOM tag and date names and the other original-only
names. Versions are declared with `table_versions=` or detected from anonymized
columns and non-DICOM original partners; DICOM names are never evidence, so
declare the version of image metadata tables. The site MRNs `cmrn`, `ejcmrn`
and `euhmrn` are original-space attributes, never keys or pairing partners.

A pair is learned only from a row where both values are populated (the
anonymizer writes a placeholder where the original is null). A row whose
identifier exists only in the other space resolves through pairs learned in the
same call or earlier loads; with no partner its identifier is left out with
`missing_primary_identity`, with several partners with `ambiguous_phi_pair`.
Dates and ages never translate between spaces, because anonymized dates are
patient-shifted and the library never shifts dates. An explicit `columns=`
binding is trusted as the primary-space column and pairs nothing.

`repr(graph)` ends with `primary_space=...` and `contains_phi=...`. Raw
projection is filtered by space: `entity.source_values.to_dict(spaces=None)`
includes identifier columns of the primary space plus `anon` (the spaces a
default load reads), and `spaces=("anon", "orig")` adds original ones; columns
that are not identifiers are always included, and typed fields and tables are
unchanged. `graph.without_space("orig")` returns a deep copy to share with
people who may not see PHI. The copy has no `ids["orig"]`, no `orig` indexes,
no `orig` source values, no original columns in the row snapshots of
unresolved records and issue contexts, and no issues about original
identifiers. Its `contains_phi` is False unless its keys came from original
columns (an `orig`-primary graph or an explicit `columns=` binding). The
primary space cannot be removed. These are conveniences on approved servers,
not a security boundary: unclassified columns and free text are not inspected,
and outputs still go through the usual anonymization.

```python
from embed_data_graph import load_embed

rows = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1"}]
graph = load_embed(magview=rows, spaces=("anon", "orig")).graph
exam = graph.exam("A1")
shared = graph.without_space("orig")
assert not shared.contains_phi and shared.exam("X1", space="orig") is None
assert repr(shared).endswith("primary_space='anon', contains_phi=False)")
assert exam.source_values.to_dict() == {"acc_anon": "A1"}
assert exam.source_values.to_dict(spaces=("anon", "orig"))["accession"] == "X1"
```

## Semantic loading

`load_embed(..., into=None, mode="refresh", columns=None)` returns a compact
report containing the graph and issues. Inputs are optional. One invocation is
one complete grouped snapshot; callers must assemble complete groups across
streaming chunks before invoking refresh. Separate calls are separate snapshots.

Refresh replaces bound adapter-managed scalar fields whose columns are supplied,
including explicit nulls, and applies the combined snapshot. Columns absent from
every row leave their fields unchanged. Unbound fields, consumer metadata/attributes,
subclass types, Python references, and unspecified descendant grains survive.
Merge applies supplied non-null fields. Complementary rows combine; a value that
conflicts with another supplied value or with a populated value already in the
graph becomes unknown with a diagnostic. Wide and narrow projections
share one grouping stage. Child rows ensure parents without refreshing them.

MagView rows are read with the narrow tables' `columns=` maps (`patients`,
`exams`, `findings`, `procedures`, `pathology`); `columns["magview"]` binds
only its identity and association columns. Rename a column in a custom MagView
extract by overriding the narrow table, which also applies to that table's own
input in the same call.

### Column bindings, table specs and the resolver

Two declarations describe each input table. `DEFAULT_COLUMNS` binds the
semantic fields that typed attributes read to physical columns; `columns=`
overrides it. `TABLE_SPECS` (module `sources.embed.specs`) gives each table a
`TableSpec`: its default level, a column-to-level map (exact names, or
`re.fullmatch` patterns such as MagView `path\d+`), the key columns of every
level its rows reach, and the role (`patient_id`, `accession`, `date`, `age`,
…) and identity space (`anon`, `orig`) of key, date and age columns. The
loader keys entities through `DEFAULT_COLUMNS`; after identity is resolved,
the level router stores every column raw on the entity of its spec level, read
through `entity.source_values` (see "Source values" below). A spec never
changes identity. The MagView pathology key is the procedure and the
registry key `(empi_anon, TUMOR_RECORD_NUMBER)`.

`resolve_columns(columns=None, *, levels=None)` is the supported resolver. It
applies the same validation as `load_embed(columns=...)` and returns one
read-only `ResolvedTable` per table: a `{field: column}` mapping with `.spec`
and `.level_of(column)`. `levels={table: {column: level}}` moves exact columns
for that call only. An unknown table, field or level lists the valid choices,
a level the table cannot reach names the key roles it lacks, key columns cannot
move, and a map written the wrong way round raises a `ValueError` that says so.

```python
from embed_data_graph.sources.embed.columns import resolve_columns
from embed_data_graph.sources.embed.specs import TABLE_SPECS

resolved = resolve_columns(
    {"findings": {"laterality": "breast"}},
    levels={"magview": {"loc": "procedure"}},
)
assert resolved["findings"]["laterality"] == "breast"
assert resolved["findings"]["finding_number"] == "numfind"
assert resolved["magview"].level_of("loc") == "procedure"
assert TABLE_SPECS["magview"].level_of("loc") == "pathology"
assert TABLE_SPECS["registry"].keys["registry"] == ("empi_anon", "TUMOR_RECORD_NUMBER")

try:
    resolve_columns({"patients": {"empi_anon": "patient_id"}})
except ValueError as error:
    assert "reversed" in str(error)
```

### Source values and the level router

The rules are in the [source values contract](contract.md#source-values);
[`examples/source_values.py`](../examples/source_values.py) runs them.

Every source column of every loaded row is stored raw on the entity of its
spec level and read through `entity.source_values` (`SourceValues`). The value
is the cell as read, before identifiers are rewritten to the primary space,
with its identity space and one `Provenance(table, release, source_scope, load)`
per contributing `(table, release)`; a null scalar (NaN) is stored as None.
`source_values.to_dict(spaces=)` is the JSON-ready projection; it leaves out
original-space columns unless asked (see "Identity spaces").
`load_embed(release=)` is a label only, and `load_embed(levels=)` moves exact
columns for one load (forwarded to `resolve_columns(levels=)`).

- `patient@exam` columns go on the exam the row names, else the patient.
- Rows of one table that reach one entity combine per column: equal values
  merge, a null yields to a populated value, and different populated values
  are kept as a `Conflict` with every candidate (`raw()` raises
  `SourceConflictError`). Typed attributes still report `conflicting_value`.
  Spellings of one value are equal here and across releases
  (`core.source_store.raw_values_agree`): `2153`, `2153.0` and `"2153.0"`; list
  text and tuples (`"[[1, 2, 3, 4]]"`, `((1, 2, 3, 4),)`); `ContentTime` with
  and without fractional seconds. Leading zeros and case still count.
- Refresh replaces the entity's values for `(table, release)`; merge combines
  with them. Values from another table or release are kept alongside.
- A row that names no entity at a column's level stores the column on the
  nearest entity it does name: the table's default level, then its fallback
  (MagView: the exam), then image, finding, exam and patient. MagView
  procedure and pathology columns of a row without a procedure stay on its
  finding; finding columns of a row without a finding number go on the exam.
- History and body-measurement columns stay on their typed observations and
  are not stored as source values.
- An unlisted MagView column is stored at the default level (finding) and
  reported once per load as INFO `default_level_columns` with context
  `{table, level, columns}`.

```python
from embed_data_graph import load_embed

row = {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "tissueden": 3, "asses": "B"}
graph = load_embed(magview=[row], release="v1c").graph
value = graph.exam("A").source_values["tissueden"]
assert value.value == 3 and value.provenance[0].release == "v1c"
assert graph.finding("A", 1).source_values.raw("asses") == "B"
```

`parents="existing"` (default `"create"`) requires `into` and loads a row only
when every patient and exam it addresses is already in the graph when the call
starts. A whole table loaded into a partition or popped graph then attaches to
that subset without adding patients or exams; existing exams still gain new
findings, images, procedures and pathology. Patient, history and registry rows
are checked by patient only. Image rows use the patient named by the EMBED path
when the patient column is absent. ROI rows attach only to images already
present or loaded by admitted image rows. A row that addresses no patient or
exam is not loaded. Skipped rows are counted in one INFO issue per table with
code `rows_outside_graph` and context `{"table": ..., "rows": ...}`.

Body measures load from `body_measurements` (EMBED `magview_bmi_anon`), which
has no accession: each supplied `height_inches`, `weight_pounds` and `bmi`
(kg/m²) value is a `PatientAttributeObservation` of that name with no accession,
dated by `collection_date_anon`. Refresh replaces an addressed patient's series
for each supplied measure; merge adds dates and turns a value that disagrees
with the stored one into None with `conflicting_body_measurement`, as it does
for same-day disagreement. Non-numeric values are dropped with
`value_parse` (`grain="body_measurement"`, `field` the measure). `Patient.replace_attribute_history` replaces
one attribute's observations directly. MagView height and weight are not bound.

Managed fields by grain (bound mapped fields only): patient sex/birth_year, recorded
per exam context as attribute observations (a row without the date column
addresses its accession's one dated context), plus menarche_age, menopause_age,
pregnancy_age (0 is not reported and reads as None) and live_births (0 is a
real count) as attribute observations without a patient scalar;
exam exam_date/description/location_id (an opaque identifier); finding laterality/finding_type/interpretation/anatomy,
source anatomy codes/descriptors/record_type; image laterality/view/modality,
source modality/derived type, dimensions/frame_count, study/series IDs and coordinate
frame; procedure non-key adapter payload; pathology diagnosis/result_category,
malignant/severity/raw_severity/report_documented_date/biopsy_location and ordered descriptors;
registry explicitly mapped payload fields. Source aliases and source identity,
source patient claims, keys, children and assignment sets have separate rules.
History snapshots replace each addressed patient's supplied history kind when no
explicit event ID is bound; merge of unkeyed history collections requires explicit
record IDs rather than guessing event equality.

### Issue codes

`embed_data_graph.sources.embed.issue_codes.ISSUE_SEVERITY` is the registry of
every code `load_embed` emits; each code has one severity. `error` means a row
or fact was set aside or lost, `warning` that a value became unknown or was
read with a caveat, and `info` expected handling worth counting. Every load
issue also carries `Issue.subject`, the `(kind, key)` of the entity it
concerns, or None for table- and row-level issues; the `issues` table's `kind`
and `entity_key` are read from it. A conflict between rows, or between a merge
and the stored value, is always `conflicting_value`, with `grain`, `field`,
`identity` and `values` in its context (and `reason="merge"` for merges).
A merge that contradicts an entity's stored identifier in the other identity
space gets it too, with `field="ids.<space>.<role>"` and `reason="merge"`.
`ambiguous_phi_pair` covers every pairing that meets several partners, and none
is chosen: a column with several original partner columns (`table`, `column`,
`candidates`); an entity whose rows pair it with several identifiers in the
other space (subject the entity; `grain`, `identity`, `field`, `candidates`);
and a row identifier that pairs with several entities (`table`, `ordinal`,
`column`, `grain`, `candidates`). The last two name both spaces: `space` holds
the identifier being paired, `partner_space` the candidates.
`unexpected_finding_number` flags a finding loaded from MagView `numfind` 0,
which is probably not a valid finding number; the finding loads like any
other, and the issue (subject the finding; `field`, `value`) lets you filter it.

| Code | Severity | Group |
|---|---|---|
| `unsupported_table` | error | rows and tables |
| `row_not_mapping` | error | rows and tables |
| `invalid_dataframe_records` | error | rows and tables |
| `invalid_dataframe_index` | error | rows and tables |
| `missing_source_key` | warning | rows and tables |
| `source_key_callback_failed` | warning | rows and tables |
| `unusable_source_key` | warning | rows and tables |
| `duplicate_source_key` | warning | rows and tables |
| `rows_outside_graph` | info | rows and tables |
| `invalid_accession` | error | rows and tables |
| `invalid_accession_context` | info | rows and tables |
| `repeated_header_rows` | info | rows and tables |
| `default_level_columns` | info | rows and tables |
| `missing_patient_identity` | error | identity |
| `missing_exam_identity` | error | identity |
| `missing_finding_identity` | error | identity |
| `missing_body_measurement_identity` | error | identity |
| `missing_medication_history_identity` | error | identity |
| `missing_reported_procedure_history_identity` | error | identity |
| `missing_cancer_history_identity` | error | identity |
| `duplicate_finding_number` | error | identity |
| `unexpected_finding_number` | warning | identity |
| `exam_patient_conflict` | error | identity |
| `series_patient_conflict` | error | identity |
| `unkeyed_merge_requires_identity` | error | identity |
| `incomplete_procedure_identity` | error | identity |
| `unknown_procedure_laterality` | info | identity |
| `possible_duplicate_procedure` | warning | identity |
| `incomplete_pathology_identity` | error | identity |
| `ambiguous_finding_reference` | error | identity |
| `incomplete_registry_identity` | error | identity |
| `incomplete_registry_assignment` | error | identity |
| `unkeyed_registry_entries` | info | identity |
| `registry_merge_requires_record_id` | warning | identity |
| `ambiguous_registry_identity` | warning | identity |
| `incomplete_medication_history_identity` | error | identity |
| `incomplete_procedure_history_identity` | error | identity |
| `history_merge_requires_record_id` | error | identity |
| `undetermined_table_version` | warning | identity spaces |
| `table_version_mismatch` | warning | identity spaces |
| `ambiguous_phi_pair` | warning | identity spaces |
| `missing_primary_identity` | error | identity spaces |
| `value_parse` | warning | values |
| `conflicting_value` | warning | values |
| `conflicting_history_field` | error | values |
| `conflicting_body_measurement` | warning | values |
| `history_known_on_unresolved` | warning | values |
| `unknown_medication_history_category` | warning | values |
| `unknown_procedure_history_category` | warning | values |
| `unknown_medication_history_code` | warning | values |
| `unknown_procedure_history_code` | warning | values |
| `unknown_procedure_history_result` | warning | values |
| `unknown_cancer_history_subject` | warning | values |
| `exceptional_finding_distance` | warning | values |
| `unknown_frame_count` | info | values |
| `unsupported_laterality` | warning | MagView location |
| `unknown_location_code` | warning | MagView location |
| `unknown_depth_code` | warning | MagView location |
| `conflicting_depth_code` | warning | MagView location |
| `conflicting_clock_code` | warning | MagView location |
| `conflicting_clock_quadrant` | warning | MagView location |
| `conflicting_location_category` | warning | MagView location |
| `conflicting_ml` | warning | MagView location |
| `conflicting_si` | warning | MagView location |
| `conflicting_depth` | warning | MagView location |
| `image_registration_failed` | error | images and ROIs |
| `missing_image_identity_columns` | warning | images and ROIs |
| `incomplete_image_identity` | warning | images and ROIs |
| `image_identity_upgraded` | info | images and ROIs |
| `conflicting_image_identity` | warning | images and ROIs |
| `ambiguous_image_locator` | warning | images and ROIs |
| `invalid_roi_collection` | error | images and ROIs |
| `conflicting_roi_collections` | error | images and ROIs |
| `unresolved_roi_identity` | error | images and ROIs |
| `roi_image_collision` | error | images and ROIs |

## Coded values

Coded source fields hold `Code(code, meaning, tokens, unknown)` values. `code` is
the trimmed source code (alphabetic codes uppercased, exam types kept as
supplied); `meaning` comes from the EMBED vocabulary tables in
`sources.embed.vocabulary`, or is None for a code without a documented meaning.
Codes compare and hash by code (by token set for comma-separated codes) and
never equal plain strings; `code.matches("S", "M")` tests against source codes
(case-insensitive, token sets for comma-separated text). Constructors accept text for these fields and store a
`Code` without meaning.

Patient-history codes are scoped by category: a hormone-history `code` is
decoded in the hormone, therapy or contraceptive table its `type` selects, and
a procedure-history `pcode` in the breast or gynecological table. An unknown
category or code keeps its source code without a meaning and adds a warning. A
procedure-history result of `NONE` means no result was reported; it is not a
negative result.

## Pathology and reported facts

A pathology bundle is keyed by a supplied patient-scoped record ID,
`(patient_id, record_id)`, or, for MagView procedure rows without one, by the
procedure alone, `("procedure", ProcedureIdentity)`. MagView reports pathology
per procedure (`path1`–`path10` and `path_severity` repeat on every finding row
the procedure covers), so one procedure has one bundle. Read the parts with
`bundle.patient_id`, `bundle.record_id` and `bundle.procedure_identity` instead
of unpacking the tuple. Procedures and findings are many-to-many:
`finding.pathology` holds the bundles of every procedure linked to the finding
(a biopsy and a later resection both appear), `exam.pathology` those of the
exam's procedures and findings, and `patient.pathology` those of the patient's
exams, each bundle once. `finding.most_severe_pathology_severity` is the usual
per-finding summary: the lowest `PathologySeverity` among `finding.pathology`
(inverse scale), None when no linked bundle has one, never a negative result.
The
provisional report date (`pdate_anon`) is an attribute, never part of the key,
and is not a diagnosis or event date. Descriptor slots belong to the bundle;
duplicate values and order are preserved. Pathology without a complete
procedure or record ID is kept as an unresolved record with its payload and the
attachment the adapter could establish, never keyed by a row position. When rows
with one key disagree on a descriptor slot or on the supplied severity, that
typed value becomes unknown and a `conflicting_value` issue names the bundle;
every disagreeing raw value stays readable as
`bundle.source_values[column].conflict.candidates`, and the bundle itself still
resolves. Within an addressed attachment's
refresh, unresolved snapshots replace earlier ones; no replay ledger accumulates.
A pathology row also addresses its own exam or finding, so a corrected row that
now resolves clears what an earlier incomplete row left there.

Each unresolved entry carries a typed `record`, an `UnresolvedClinicalRecord`
with the reported patient, procedure date, type and side, and for pathology the
severity, raw severity, report date and descriptor slots. Missing parts stay
missing: an unreported procedure side is `Laterality.UNKNOWN` and is never taken
from the finding side. A row without an accession is kept under
`("patient", patient_id)` rather than unattached. `patient.unresolved_clinical_records`
lists the records whose rows name the patient, so a cancer result on a
procedure without a date or type is reachable from the patient, with its
`incomplete_procedure_identity` or `incomplete_pathology_identity` issue naming
the patient. A procedure without a side is not unresolved: it is a procedure
whose `identity.laterality` is UNKNOWN, reached like any other and listed as
possible on both breast sides (`BreastSide.possible_procedures`). `patient.procedures` and `patient.pathology` likewise include
resolved procedures and bundles that name the patient but no exam reaches.

`path_severity` loads as `PathologySeverity`, an inverse scale on which 0 is
invasive breast cancer and 5 non-breast cancer; code 6 is invalid and kept only
as `raw_severity`. A missing severity means no pathology is attached, not a
benign result.

History observations with an explicit record ID are updated in place on reload.
Without one they are snapshots of reported facts: never performed procedures and
never inferred distinct events. Patient attribute observations record one value
per exam context; choose among them with `Patient.attribute_as_of`, or with
`Patient.attribute_resolution`, which returns an `AttributeResolution` whose
`status` (`AttributeStatus` in `embed_data_graph.clinical.attributes`) tells a
value that was never reported (`NOT_REPORTED`) from one whose latest qualifying
reports disagree (`CONFLICT`), with that date and its `candidates`. Neither falls
back to an earlier agreeing value; reduce `attribute_history` for that.

`cancer_history` rows load as `CancerHistoryObservation` values
(`embed_data_graph.clinical.histories`) with the same snapshot, record-ID and
merge rules as the other history tables, read through `patient.cancer_history`
or the history kind `"cancer"`. The subject flag decodes to `about_relative`
(1 is the patient, 0 a relative; another value is None with an
`unknown_cancer_history_subject` warning). Relationship, category and cancer
codes are uppercased source codes without meanings; side, bilateral,
premenopausal, age, month, year, BRCA and comment fields are raw text and are
never decoded as results.

Reported history is captured at the intake of its context exam, so
`Patient.history_known_on(observation)` is the context exam's date, looked up
on each call so exams may load before or after the history.
`Patient.history_as_of(date, kind=None)` returns the facts known on or before
the date and leaves out those without a resolvable date: no context accession,
a context exam that is not loaded, owned or claimed by another patient, or
without a date in the clinical grammar (ISO, `YYYYMMDD` or `MM/DD/YYYY`). A load reports the first, third and fourth cases once per
call as the WARNING `history_known_on_unresolved` with counts by reason; an
exam not yet loaded is not reported because a later load can resolve it. The
known-on date is not when the reported event happened.

The eight graph entities are Patient, Exam, Finding, Procedure, Pathology,
CancerRegistryEntry, MammogramImage and RegionOfInterest. Interpretations and
history observations and unkeyed registry entries are mutable values stored on
their entity. BreastSide,
ProcedureIdentity, PatientAttributeObservation, PathologyObservation,
Box, anatomy values, enums, SourceRef and Issue are frozen values.

`exam.imaged_laterality` is the `Laterality` of the breasts an exam imaged:
LEFT, RIGHT, BILATERAL or UNKNOWN, with `.expand()` giving the sides. No EMBED
column records it. The exam description is searched case-insensitively for the
leading token `bi` (after optional whitespace) or substring `bil` (BILATERAL),
else `left` (LEFT), else `right` (RIGHT), else it
is UNKNOWN; the order settles descriptions that name several sides. Finding
sides and image laterality are never used: findings list breasts with a finding,
and image metadata may cover only part of an exam. UNKNOWN never defaults to a
side. It is computed on each access.

## Imaging and supplied association collections

`image_id` is model identity; `source_sop_instance_uid` is original identity;
`source_paths` stores location aliases. `image.identity_basis`
(`embed_data_graph.imaging.images.ImageIdentityBasis`) says which evidence
formed `image_id`: `"explicit"` (a caller ID), `"sop"` (the SOP UID),
`"locator"` (an opaque hash of one whole recorded path) or `"row"` (an opaque
hash of the source row's provenance). The last two are provisional; the images
table carries it as the `identity_basis` column. Every identifier comes from a column:
the SOP UID from `source_sop_instance_uid` (default `SOPInstanceUID_anon`,
paired with `SOPInstanceUID` in the original space), study and series UIDs from
`StudyInstanceUID_anon` and `SeriesInstanceUID_anon` (and their original
partners), and the patient from `patient_id`. A file path is recorded as a
location alias and never parsed: its filename and directories are not evidence
of any identifier, whatever layout they follow.

Every image row loads. A row that names no registered image is keyed by its
strongest evidence: an explicit image ID; else (for an original) its SOP UID;
else `"loc-"` plus an opaque hash of its whole path, so the same path string
gives the same image in any table, release or load; else `"row-"` plus an
opaque hash of its source row (table and caller `source_keys` value, or table,
release and row position). A `"row"` ID names that source row only: a
reordered file moves it, so do not persist it or attach consumer data to it.
A later row that carries an image ID or SOP UID and names a `"locator"` image
by its path rekeys that image (`DatasetGraph.update` moves its ROIs and other
referrers) instead of adding a second one, so the final key does not depend on
load order; `image_identity_upgraded` (info, once per load) maps each old ID to
its new one. An `"explicit"` or `"sop"` image is never rekeyed or downgraded,
and an image keyed by another SOP at the same path stays a separate image.
Missing identifier columns are reported once per table, never per row:
`missing_image_identity_columns` names each SOP, study or series field whose
column is unbound (`reasons` `"unbound"`) or that no row carries (`"absent"`),
and `incomplete_image_identity` gives, per field, the number of rows with a
null value and the first ten row positions. The SOP field's report carries
`keyed_by`, the number of images this load keyed provisionally by basis.

Every reader of an image row (the image adapter, `rois=` rows, the level
router and the series check) names its image in one order: the explicit image
ID, then the SOP UID column, then (only for a row with neither) a recorded
path. When the row's
identifiers find different images, the row's facts all go to the image the
strongest one names, the weaker identifier is not attached to it, and a
`conflicting_image_identity` warning lists the other images by identifier
role. A row's facts are never split across images. A path several images
record names none of them (`ambiguous_image_locator`, once per path); a row
naming only that path is keyed by its source row.

ROI coordinates on an image row belong to that row's own image. A separate
`rois=` row names its image in the same order: explicit image ID, SOP UID
column, or a source path already recorded on a registered image (an exact alias
match, not a parse); it registers a new image only from an image ID or SOP UID, never
from a path, and otherwise reports `unresolved_roi_identity`. In a two-space
load an image takes its other-space SOP, path, study and series UIDs,
patient and accession from the partner columns of the rows placed on it, so
an image keyed by path or source row pairs like one keyed by SOP. Source
reload follows the image by its SOP UID even after model rekey. An update or
rekey that would give two images the same source SOP raises ValueError before
changing fields or source indexes.

Image rows also load `manufacturer` (`Manufacturer`), `series_description`
(`SeriesDescription`), `dicom_image_type` (`ImageType` as DICOM backslash text, `ORIGINAL\PRIMARY`, whether it arrives as text, a list, a tuple or an array; `image_type_values` gives the values as a tuple),
`view_modifier` (the first view-modifier code meaning) and `spot_magnification`
(`spot_mag`: 1 is True and 0 False; anything else is None with a
`value_parse` issue; None is not a negative determination). They also load
the DICOM fields `pixel_spacing` (`PixelSpacing`) and `imager_pixel_spacing`
(`ImagerPixelSpacing`), each a `(row, column)` pair of floats in mm in the
stored frame, read from tuple or list text with any quoting (v1 writes
`("0.07", "0.07")`, V2 `('0.07', '0.07')`), DICOM backslash text or a real
sequence; `breast_implant_present` (`BreastImplantPresent` `YES`/`NO`; a
missing value is None, never False); `bits_stored`, `series_number` and
`instance_number` as whole numbers (`12.0` reads as 12; `SeriesNumber`
sentinels such as -1 and 999999999 are kept as recorded);
`body_part_thickness` (mm), `compression_force` (N), `slice_thickness` and
`spacing_between_slices` (mm) as numbers; and `images_in_acquisition`. An
absent column leaves its attribute None (v1 Hologic DBT has no spacing; GE 2D
has only `ImagerPixelSpacing`), and a populated value the parser cannot read is
None with `value_parse`. `frame_count` is DICOM `NumberOfFrames` when populated,
otherwise a DBT image's `ImagesInAcquisition`, the V1c frame count. It stays
None, with an INFO `unknown_frame_count`, on a DBT row whose
`ImagesInAcquisition` is 1 (GE DBT) or whose manufacturer is Siemens (one file
per slice, so the value counts the stack). `images_in_acquisition` keeps the
recorded value for every image. `core.parsers` exposes the readers as `DICOM_MULTI_VALUE` (`dicom_multi_value`), `PIXEL_SPACING`
(`pixel_spacing`) and `YES_NO`. The supplied
view text is kept, trimmed and uppercased, as `source_view_position`; a view
code outside `ViewPosition` (`XCCM`, `AT`, `SPECIMEN` ...) reads as UNKNOWN
without an issue, `FinalImageType` codes such as `ROI_SSC` or `other` stay in
`derived_image_type`, and a null or `U` `ImageLateralityFinal` loads as UNKNOWN. Three properties are derived on access:

- `dbt_form` is `DbtForm.PROJECTION` or `RECONSTRUCTION` for a DBT image when
  the series-description words or ImageType tokens name exactly one form (for
  example `Tomosynthesis Projection` or `TOMO_PROJ`); naming both is
  `UNKNOWN`. Hologic projections always say so in their series description, so
  a Hologic DBT image whose series description names no form is a
  `RECONSTRUCTION`. Other manufacturers' images that name no form, and images
  without a series description, are `UNKNOWN`. It is None for images that are
  not DBT.
- `view_modification` is `ViewModification.MODIFIED` when the spot flag is True,
  a view modifier is represented, or the view text has words besides the base
  view and side (`SPOT CC`); otherwise `STANDARD` for a known view and
  `UNKNOWN` for an unknown one. A modified view never counts as standard CC or
  MLO coverage.
- `recovered_laterality` and `recovered_view_position` return the tag value,
  or, when no tag value was supplied, the single side or view named by the
  series description. A populated tag is never overridden and a parse failure
  stays UNKNOWN; `laterality` and `view_position` themselves are unchanged.

`alignment` is a mammo-aligner `Alignment`: the stored-frame edges holding the
chest wall and the superior side (lateral for CC-type views), inferred on each
read by `Alignment.from_metadata` from Patient Orientation, then Field of View
rotation and flip, then Image Orientation (Patient) cosines. Its inputs are the
typed `patient_orientation`, `laterality`, `source_view_position` and
`manufacturer`, then the raw `source_values` columns `PatientOrientation`
(tuple text such as `"('P', 'L')"`), `ImageLateralityFinal`,
`ImageLaterality`, `Laterality`, `ViewPosition`, `Manufacturer`,
`FieldOfViewRotation`, `FieldOfViewHorizontalFlip` and
`ImageOrientationPatient`; a conflicted column counts as missing. Unknown
(`alignment.is_known` False) is an expected outcome, not a load error. Images
whose `source_modality` is `MR` have `alignment` None.

`image.realigned(pixels=None, target=None, *, out_of_bounds="clip")` returns a
`RealignedImage` in the target frame (default `Alignment.reference()`, chest
wall left and superior top): `pixels` (a view of the array passed, or None),
`rois` (detached ROI copies), `shape` and `pixel_spacing` (swapped on a
transpose; spacing is `image.pixel_spacing`, else `image.imager_pixel_spacing`,
else None), `alignment`, `transform`
(`(transpose, flip_x, flip_y)`), `coordinate_frame_id` and `clipped_rois`.
`roi.realigned(target=None, *, out_of_bounds="clip")` returns one ROI copy.
Copies carry `coordinate_frame_id = "alignment:<chest_wall>,<superior>"`;
`source_coordinates` stay in the stored frame. Boxes go through
`realign_box(..., half_open=True, size=(height, width))`.

Out-of-bounds ROI boxes are common in EMBED. With `out_of_bounds="clip"` (the
default) the copy's box is clamped to `[0, height] x [0, width]` in the stored
frame before it is realigned, and its `roi_key` is listed in
`RealignedImage.clipped_rois`; for a single ROI, `roi.in_bounds` (False, or
None without an image shape) says whether its copy was clipped. A box wholly
outside the image clamps to a zero-area box on the nearest edge. With
`out_of_bounds="raise"` such a box raises `ValueError` naming the ROI. The ROI
itself and its stored and source coordinates are never changed.

An inverted box (a minimum above its stop), ROIs without an image shape,
pixels whose shape differs from `height`/`width`, an unknown target, an
`out_of_bounds` other than `"clip"`/`"raise"` or an ROI labeled with another
frame raise `ValueError`. An unknown or MR alignment raises
`AlignmentUnknownError` (a `ValueError`) with `image_id`, `missing` and `conflicting` input keywords.

Image metadata automatically projects ROI collections. Missing/null ROI input
preserves; explicit `[]` clears; malformed/conflicting input preserves with an issue.
Explicit `rois` input overrides automatic projection for addressed images. Both
refresh and merge replace the complete addressed image collection, including manual
ROIs. Save/pop manual annotations before replacement to retain them. Ordinals start
at zero, including singletons; equal boxes remain separate. Individual `roi.update`
preserves its reference, while collection replacement need not. Supplied depth flags
may be scalar or position-aligned lists; malformed/misaligned flags preserve the
previous collection with an issue. Derivative ROIs cannot replace the original
source collection or its source-address lookups.

Registry assignments group by accession, source patient and registry ID, independent
of findings. They remain confirmed when endpoints are missing. Refresh replaces
supplied assignment/link sets; explicit null clears; absent/unbound columns preserve;
merge unions. Refresh must contain all desired assignments for an addressed exam.
Targets are never deleted by clearing associations.

Registry identity maps `patient_id` to `empi_anon` and the required `record_id`
to `TUMOR_RECORD_NUMBER`; an entry's key is `(patient_id, record_id)`. The
optional `registry_id` binds `cancer_outcome_registry_id`, the column MagView's
pointer names, and is a nullable attribute. A row with no tumor record ID
is an unkeyed patient record. `graph.registry_entry(patient_id, record_id)` finds
the patient's entry with that record ID and raises `AmbiguousLookupError` when a
tumor number collides across registry groups (`ambiguous_registry_identity`;
`graph.registry_record_entries` lists them); `graph.registry_group(patient_id, registry_id)` lists the entries a
MagView pointer reaches. `Exam.registry_group_references` holds those
`(patient_id, registry_id)` pointers, each reaching every registered tumor of
the group, including later additions; `Exam.registry_references` holds exact
`(patient_id, record_id)` keys. `CancerRegistryEntry.registry_id` participates
in copying and serialization, and changing it moves the entry between groups.

The connected catalog describes registry groups but does not document the
physical tumor-number columns. The default follows the supplied registry example;
use `columns={"registry": {"record_id": "SEQUENCE_NUMBER"}}` only when that column
is documented as the per-tumor key in the input. No automatic alias or date-based
identity fallback is used.
The payload binds the registry file's `DATE_OF_DIAGNOSIS_ANON`, `LATERALITY`,
`HISTOLOGY_ICDO3`, `BEHAVIOR_ICDO3`, `PRIMARY_SITE`, `T_Stage`, `N_Stage`,
`M_Stage`, `STAGE_GRP`, `ESTROGEN_RECEPTOR`, `PROGESTERONE_RECEPTOR`, `HER2` and
`VITAL_STATUS` by default; the generic pathology-style payload fields stay
unbound. Values are kept as reported in `payload`, with its refresh, merge and
conflict rules, and both `CancerRegistryEntry` and `UnkeyedRegistryEntry` read
them through typed properties: `diagnosis_date` (ISO text; it may be the
surgery date rather than the biopsy date, so keep its registry source),
`laterality` (1 right, 2 left, 4 bilateral; 0, 3, 5, 9 and missing are UNKNOWN,
never dropped) with `source_laterality`, `histology`, `behavior`, `icdo3`
(`histology/behavior`), `primary_site`, `t_stage`, `n_stage`, `m_stage`,
`stage_group`, `vital_status`, and `estrogen_receptor`,
`progesterone_receptor` and `her2` as source codes without meanings. The
catalog states ER and PR codes as 0 negative, 1 positive, 7 test ordered with
the result unavailable and 9 undocumented; HER2 uses them except that 0 means
negative or equivocal. Code 30, in all three, is the collaborative-stage
"030 borderline" code passed through without mapping. Receptors describe the
registry tumor record and are outcome annotations, not index-time inputs.
Caller-supplied registry inputs do not require a physical table name.

Every registry row with a patient is a registry record of that patient.
`patient.registry_entries` lists the keyed entries that name the patient,
whether or not an exam is assigned to them, followed by entries of other
patients assigned to the patient's exams. A row without a registry ID becomes an
`UnkeyedRegistryEntry` in `patient.unkeyed_registry_entries`, reported once per
call by the INFO issue `unkeyed_registry_entries` with the row count. Unkeyed
records are values on the patient, not graph entities: no exam is assigned to
them and none is matched to a keyed entry. Refresh replaces the unkeyed records
of every patient the rows address, so they clear once all of a patient's rows
carry IDs; merge preserves them and reports a `registry_merge_requires_record_id`
warning. A row without a patient remains `incomplete_registry_identity`.

## Validation

Numeric parsing, coordinate arity, and key/relationship representation checks are
part of construction. Bounds, ordered geometry, clinical age/date,
severity, and modality/frame plausibility are checked by explicit validation.
Warnings do not invalidate by default; error issues do. Missing optional tables
alone are valid. Validation is read-only and never called implicitly by loading.

## Current limitations

Inputs are materialized in memory,
loading is synchronous, and arbitrary multi-field updates are not transactions.

For direct `Pathology` construction, use an explicit hashable `identity` or
`patient_id` plus `record_id`; anything else raises `TypeError`.

ROIs present one box each: coordinates, `height`, `width`, `area` and
`centroid`. Scaling, cropping and comparing ROIs (overlap, containment,
distance) are downstream processing; flips and transposes into another
alignment are `roi.realigned()`, which delegates to mammo-aligner. ROI `to_dict()` copies metadata without recursively encoding arbitrary consumer objects, so
its output is JSON-ready only when those metadata values already are.

MagView normalization recognizes its source codes, such as `W` for upper outer,
`OU` for outer and `IN` for inner. Location, depth
and laterality warnings are load issues whose subject is the finding, with the
source `field` and raw `value` in their context; digits 1–9 in `depth` are the
catalog's grid codes and set no depth third.

Incomplete source rows are available through `Exam.unkeyed_findings` and
`Patient.invalid_accession_records`; their typed records are documented in
`embed_data_graph.clinical.incomplete`. Use `Patient.claimed_exams` to include
contested contacts and `Exam.contested` to identify them. See the incomplete
contacts contract for snapshot, partition and invalid-accession behavior.
Each snapshot has one replace method, the one the loader uses:
`Exam.replace_unkeyed_findings(table, records)`,
`Patient.replace_invalid_accession_records(table, records)` and
`Patient.replace_unresolved_clinical_records(address, records)`. Each replaces
one table's (or address's) records on that entity only and an empty iterable
clears them; `graph.unresolved_records` is kept in step by `load_embed`, not by
these methods. Every `graph.unresolved_records` entry has the keys `record`,
`reason` and `kind`; clinical entries add `payload` and `attachment`.

## Tabular projection

`DatasetGraph` and `Selection` expose `records(name)`, `table(name)`, `tables()`
and `table_schema(name)`. `TableSchema` and the scalar cell alias `Scalar` live in
`embed_data_graph.core.tabular`. See [tabular schemas](tabular.md) for datetime
rules, supplementary tables and key encoding, and the generated
[column reference](columns.md) for every table's columns. Grain-table schemas
are generated from the typed views (`sources.embed.views.VIEWS`) plus declared
structural, view-derived and adapter-typed columns, so a typed attribute and
its column cannot disagree.

Raw source columns are opt-in. `records`, `table` and `tables` take
keyword-only `source_columns=` (`SourceColumns`): `True` appends one
`src.<column>` column per source column the projected entities hold, in
first-loaded order, and a collection of names appends exactly those, in that
order (null where absent). Cells are the raw values as
`entity.source_values.to_dict(spaces=)` gives them; a column in conflict is the
JSON text `{"conflict": [candidate, ...]}`, and any other non-scalar value its
JSON text. `spaces=` filters identifier columns exactly as on
`SourceValues.to_dict`. The columns depend on what was loaded, so they are not
in `table_schema`. They apply to entity grain tables: `records`/`table` raise
`ValueError` for any other table, and `tables` adds them to its grain tables
only. There is no long source-values table. `entity.to_dict(source=True)` and
`graph.to_dict(source=True)` add each entity's `"source_values"` the same way.

`exam_pathology` is the one resolved link table: each exam with each
pathology result `exam.pathology` returns (attached to the exam, its
procedures or its findings), so researchers need no pathology → procedure →
finding → exam join.

```python
import json

from embed_data_graph import load_embed

rows = [{"empi_anon": "P", "acc_anon": "A", "numfind": "1", "desc": "MG Left", "side": "L",
         "studydate_anon": "2020-01-02", "type": "B", "procdate_anon": "2020-01-09", "bside": "L",
         "path1": "IDC"},
        {"empi_anon": "P", "acc_anon": "A", "numfind": "2", "desc": "MG Right"}]
graph = load_embed(magview=rows).graph
(exam,) = graph.records("exams", source_columns=["studydate_anon", "desc"])
assert exam["src.studydate_anon"] == "2020-01-02" and exam["description"] is None
assert json.loads(exam["src.desc"]) == {"conflict": ["MG Left", "MG Right"]}
assert graph.exam("A").to_dict(source=True)["source_values"]["desc"] == {"conflict": ["MG Left", "MG Right"]}
(link,) = graph.records("exam_pathology")
assert link["target_key"] == graph.records("pathology")[0]["entity_key"]
```

`UnresolvedClinicalRecord.accession_number` and `.finding_number` preserve
reported parent identifiers. `UnkeyedFinding.reported_laterality` is the source
side, distinct from its unresolved `laterality`. These facts, the typed
descriptors of unkeyed findings, `raw_severity` and descriptor slots of
unresolved pathology and all typed registry facts for unkeyed registry entries
are columns of `unresolved`.

Invalid-accession clinical evidence is normalized into the existing
`Patient.unresolved_clinical_records` and tabular `unresolved` interfaces,
including severity, procedure code and dates. The raw
`Patient.invalid_accession_records` remain available. For unkeyed findings,
`reported_laterality` follows the keyed EMBED null-side rule: supplied null
is bilateral; absent/unbound and unrecognized sides are UNKNOWN.

`ambiguous_finding_reference` issues and their joins are specified in the
[contract](contract.md#tabular-projections).
