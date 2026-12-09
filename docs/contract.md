# EMBED Data Graph contract

This document defines the library's scope and behavior. The [API reference](api.md)
specifies method, identity, and loading semantics; the [user guide](user-guide.md)
provides runnable examples.

## Scope and clinical structure

EMBED Data Graph represents clinical and mammography data as mutable objects.
It supports FFDM, DBT, and synthetic 2D, with optional EMBED table adapters.
Ultrasound and MRI are outside the supported imaging scope.
It is not a common data model: the adapters translate source rows into objects
and the relationships those rows establish, without mapping them into a target
schema or a standard vocabulary.

The clinical containment path is patient → exam → finding → procedure → pathology.
Exams also expose images and supplied registry associations; images contain ROIs.
Objects support direct child and descendant traversal. Patients are independent
clinical roots, grouped by `DatasetGraph` for membership and lookup. Construction
and updates use patient and semantic indexes to avoid scanning unrelated objects.

Linked exams and registry assignments preserve source-supplied relationships.
A registry entry is patient-scoped and may be assigned to multiple exams; a
patient reaches its entries whether or not any exam is assigned to them. A
registry row without a tumor record ID is kept as an unkeyed record of its patient,
never matched to a keyed entry or given an inferred identity. Registry fields
are kept as reported: an unspecified side is unknown rather than dropped, and
no severity or outcome is derived from histology, stage or receptors. Missing
endpoints remain inspectable references and resolve when their objects arrive.
The adapter preserves assignments without rerunning matching or inferring diagnoses.

Findings and images can share exam and breast-side context without a direct
finding-to-image or finding-to-ROI association. Cohort selection, localization,
matching, cross-image correspondence, ROI transfer, pixel processing, patch
extraction, visualization, and scientific interpretation belong to consumers.

## Semantic identity and ownership

Clinical identity comes from mapped source identifiers, never DataFrame indexes
or row order. One accession identifies one exam. Conflicting source patient claims
remain in `asserted_patient_ids`; ownership stays unset until explicitly assigned
with `graph.assign_patient`, and an exam is never moved to another patient by a
later claim. Explicit ownership persists across reloads. Claims are kept per
source table and release: refresh replaces the claims a table of the same
release supplied before with the claims it supplies now, so reloading a
corrected table corrects its claim, while claims from other tables, other
releases and claims added outside the loader remain. An exam left with several
claimed patients raises `exam_patient_conflict`; an image series spanning two
patients raises `series_patient_conflict`. Merge adds claims. `graph.attach(patient, exam)` and `patient.add_exam(exam)`
add that patient's claim the same way and reconcile, so they never take over a
contested exam; `graph.detach(patient, exam)` removes the claim and reconciles.
The claims an exam asserts therefore do not depend
on the order in which tables are loaded. An image row whose patient column
disagrees with its EMBED path claims the column's patient and is reported.

Identity is in one space per graph; see [Identity spaces](#identity-spaces).

A finding's side is an attribute, not part of its two-part graph key. In EMBED a supplied
null finding side means bilateral (code `B`) and projects to both breast sides;
a side column absent from every row leaves the side unknown. Finding sides list
the breasts with a finding, not the breasts imaged; an exam's imaged laterality
comes from its description only, and an underivable one stays unknown rather
than defaulting to a side.

When rows in one load repeat `(accession, numfind)` with different populated
valid finding sides, the loader separates their facts by side and reports
`duplicate_finding_number` with the accession, source number and sides.
Ordinary findings keep their existing keys. Split findings have distinct opaque
`finding_number` values and retain the original in `source_finding_number`.
Missing/null sides alone do not trigger splitting: an L row plus a null or
absent-side row keeps the existing L grouping and ordinary field conflicts.
Once split, rows with absent/invalid sides form an UNKNOWN group, while supplied
nulls form a bilateral group; neither is pooled into an L or R group.

Split identities persist across partial refresh/merge calls and graph copies.
Rows sharing a side still reconcile normally. A first split reuses an existing
known-side object for that side, preserving its consumer state; an old UNKNOWN
aggregate is detached because its pooled facts cannot safely seed either side.
Previously stored number-only procedure/pathology links, and new references
from both wide and narrow clinical rows, remain at the original unresolved key
with `ambiguous_finding_reference`. Neither finding side nor biopsy side is used
to infer these links. Consumers may explicitly attach a resolved clinical entity
to the intended split finding after reviewing the source.

Procedure identity is patient, performed date, procedure type, and laterality.
A missing or unreadable side is UNKNOWN in the identity, never taken from a
finding: the procedure and its pathology stay in the graph and may concern
either breast (`unknown_procedure_laterality`; `possible_duplicate_procedure`
when the same patient, day and type also has a known side). A missing patient,
date or type leaves the row unresolved.
Pathology uses an explicit patient-scoped record ID or, for MagView rows, the
identity of the procedure it belongs to (`(empi_anon, procdate_anon, type,
bside)`). MagView reports pathology per procedure and repeats it on every
finding row the procedure covers, so one procedure has one result: each finding
and exam linked to the procedure reaches that one bundle, once. The
provisional pathology report date is an attribute, never identity. Rows with
one key that disagree on a descriptor slot or a supplied severity make that
typed value unknown with `conflicting_value`; every disagreeing raw value stays
on the bundle as `source_values[column].conflict.candidates`.
Pathology without a complete procedure or record ID remains an unresolved record. Unresolved records stay reachable from the patient their row
names, keep what the row reported, and never take a missing procedure side from
the finding side.
Unkeyed histories are patient-scoped reported facts, without inferred event identity.
Cancer history about a relative is never the patient's own diagnosis or
genetic result, and no reported history entry is a verified diagnosis.
A reported fact is known as of its context exam's date; one without a resolvable
context exam date has no as-of date and is never treated as known earlier.

An image's mutable `image_id` is separate from its source SOP UID and path aliases.
Image identifiers (SOP, study and series UIDs, patient, accession) are read
from table columns only; a file path is a location alias and is never parsed,
since a filename or directory layout is not evidence of an identifier. A
missing or null identifier column never keeps an image out: a row without an
image ID or SOP UID value loads onto the image that already records its path,
and is otherwise keyed by an opaque hash of its whole path (`"locator"`) or of
its source row (`"row"`), recorded as `image.identity_basis`. Missing columns
are reported once per table (`missing_image_identity_columns`,
`incomplete_image_identity`). Every reader of an image row names its image in one order
(explicit ID, SOP UID, then a recorded path for a row with neither), so one
row's facts never land on two images; identifiers that name different images
are reported as `conflicting_image_identity`. ROIs on an image row belong to that row's image;
a separate ROI row names its image by ID, SOP UID or a recorded path alias, and
a path-only ROI row on no registered image registers a `"locator"` image.

Image metadata describes the stored DICOM frame: `height`/`width` are the
stored `Rows`/`Columns`, ROI coordinates are in that frame, and
`source_view_position` keeps the supplied view text that orientation tools
need, which `view_position` may collapse to UNKNOWN. `image.alignment` is a
mammo-aligner `Alignment` describing that frame (None for MR). The graph is
never reoriented: `image.realigned()` and `roi.realigned()` return detached
copies in a target frame, labeled through `coordinate_frame_id` as
`alignment:<chest_wall>,<superior>`, and raise `AlignmentUnknownError` when
the alignment is unknown. Loaded images and ROIs keep `coordinate_frame_id`
None, meaning the stored frame.

An ROI has an image-local collection key. Source annotation positions are zero-based
addresses within the loaded collection, not durable lesion identities. Equal boxes
remain separate annotations. Collection replacement can change what a position denotes.

## Identity spaces

EMBED identifiers come in two spaces: anonymized (`anon`, the `*_anon`
columns) and original (`orig`, PHI, present only on approved servers). A
graph keys every entity in one primary space, anonymized by default and
original with `DatasetGraph(primary_space="orig")`. Keys, typed fields and
default lookups never mix spaces.

- **Reading.** `load_embed` reads original columns only when asked
  (`spaces=("anon", "orig")`); otherwise they are left out of every row, and
  a table with only original identifiers raises. Image metadata tables
  declare their version with `table_versions=`, because DICOM names alone
  never say which space a column is in. A non-standard original column is
  named with `phi_pairs=`.
- **Storing.** Identifiers in the secondary space live in `entity.ids[space]`
  and their own per-space indexes, and lookups take `space=`. A pair is
  learned only from a row that populates both sides; dates and ages never
  translate between spaces, because anonymized dates are patient-shifted.
  For the same reason, never compute an age from anonymized dates; read the
  reported age columns, such as `age_at_study_anon` (`exam.patient_age`).
- **Ambiguity.** A pairing that meets several partners is reported as
  `ambiguous_phi_pair` and never chosen. The pair data is still kept: the
  image tables' own `acc_anon → AccessionNumber` crosswalk is not one-to-one
  in EMBED (several anonymized accessions can share one original accession),
  so each entity keeps the original value it was paired with, and only a
  lookup or a row that would have to choose among several partners stays
  unresolved. No row or entity is dropped for an ambiguous pair.
- **Missing partner.** A row whose identifier exists only in the secondary
  space resolves through pairs learned earlier or in the same call. With no
  partner its identifier is left out with `missing_primary_identity`;
  reloading after the pair is known resolves it.
- **Sharing.** Raw projection includes the primary and `anon` spaces unless
  `spaces=` asks for more. `without_space("orig")` returns a copy with
  original identifiers, original-space source values and issues about them
  removed. `contains_phi` and the graph `repr` label a graph. These are
  conveniences on approved servers, not an access control: free text and
  unclassified columns are not inspected.

## Loading and refresh

Every supported table input is optional. One `load_embed` invocation groups rows
into a complete snapshot per addressed semantic grain and returns its graph and
issues. Callers assemble complete groups before applying streamed refreshes.

Default refresh updates existing objects in place and replaces bound
adapter-managed scalar fields whose columns the rows supply, including explicitly
null values. A column absent from every row of a grain leaves its field
unchanged, so partial tables and extracts can be loaded progressively. This holds
for composite values too: a finding's anatomical position is derived from the
supplied side, location, depth and distance plus the stored values of any it
omits, and a patient-attribute row without the exam-date column addresses the
dated context its accession already has. It preserves Python
references, subclasses, consumer attributes and metadata, unbound fields, and
unsupplied child grains. Child-only loads ensure parent objects without resetting
their scalar fields. Explicit merge applies non-null values. Complementary rows
combine; a populated value that conflicts with another supplied value or with the
populated value already in the graph becomes unknown with a diagnostic.

Image metadata projects ROI collections by default. Valid supplied ROI collections
replace the addressed image collection in either load mode, including manual ROIs.
Missing or null input preserves the collection; an empty collection clears it;
malformed or conflicting input preserves it with an issue. Explicit ROI input takes
precedence over automatic projection. Individual ROI updates preserve the object.

Rows create the patients and exams they address by default. With
`parents="existing"` a load never adds a patient or exam: rows addressing one
absent from the target graph at the start of the call are counted and skipped,
so later tables integrate into a subset without growing it.

Supplied linked-accession and registry-assignment sets replace on refresh and union
on merge. Absent or unbound columns preserve the sets; explicit null clears them.
Clearing an association does not delete its target object.

## Source values

Typed attributes are one reading of a row; the row itself is also kept.
After identity is resolved, every source column of every loaded row is stored
raw, as read, on the entity at that column's spec level, and read through
`entity.source_values`. Nothing a table supplies is dropped, including
columns no typed attribute parses.

- **Levels.** Each table's `TableSpec` assigns a column to a level (patient,
  `patient@exam` for per-visit patient answers, exam, finding, procedure,
  pathology, registry, image, ROI). A row that names no
  entity at that level stores the column on the nearest entity it does name.
  An unlisted MagView column goes to the finding level and is reported once
  per load as INFO `default_level_columns`. History and body-measurement
  columns stay on their typed observations.
- **Provenance.** Values are grouped into segments, one per contributing
  `(table, release)`, each with a `Provenance` (table, release label, source
  scope, load). Refresh replaces the entity's segment for that table and
  release; merge combines with it; other tables and releases are kept
  alongside.
- **Conflicts.** Rows that reach one entity combine per column: equal values
  merge (spellings such as `3` and `3.0` are equal), a null yields to a
  populated value, and different populated values are kept together as a
  `Conflict`. `raw()` raises `SourceConflictError` rather than pick one, and
  the typed attribute reports `conflicting_value` and is unknown.
- **Identifiers.** A raw value is the cell before identifiers are rewritten
  to the primary space, tagged with its identity space. Projections leave out
  original-space identifier columns unless `spaces=` asks for them.
- **Projection.** Raw values are opt-in in tables: `source_columns=` appends
  `src.<column>` columns, and `to_dict(source=True)` adds them per entity. A
  conflicted value projects as `{"conflict": [...]}`. The set of `src.*`
  columns depends on what was loaded, so it is not part of the stable
  schema. There is no long source-values table.

`examples/source_values.py` runs each of these steps on synthetic rows.

## Mutation and graph membership

Entities are mutable and can be constructed independently of a graph. Each stores
the keys of related entities rather than object pointers, and a graph resolves
those keys through its indexes; a relationship exists whenever both ends are
registered, in any arrival order. `update` changes fields and `rekey` changes
keys; a key change is propagated to every entity that stored the old key, after
a collision check covering the whole change. Collections are resolved views.
Source claims remain source facts.

An entity belongs to at most one graph. Registration rejects distinct objects at
occupied keys. Popping an entity moves it and what it contains into a new graph;
a patient also takes the registry entries, procedures and pathology that name it
in their identity, even when no exam reaches them. Exclusive descendants retain Python identity; descendants also contained by
something that stays are deep-copied at the boundary. Linked exams are
associations, not containment; keys crossing the boundary stay unresolved until
their targets are present.

Image laterality and view are the source tags; a side or view parsed from the
series description is exposed separately as recovered, never written over a
populated tag. Projection-or-reconstruction form and view modification are
derived values with an unknown state.

Selections are live, non-owning views. Partitions are independent graphs of deep
copies: the selected entities, what they contain, and their ancestors as context.
A selected patient brings its patient-scoped entities as `pop` does. A link that
only an exam outside the partition records is kept on the copied exam, so it stays
an unresolved reference rather than disappearing. The context mark records how an
entity entered the partition; later loads do not change it, and it ends when the
entity is removed or moved out. Consumer metadata is copied; unsupported copy
operations raise an error.

## Validation and evidence

Ingestion performs the parsing and representation checks needed to construct
objects and relationships. Clinical plausibility and geometric quality checks are
explicit, read-only validation operations. Loading does not invoke validation or
promise transaction rollback. Optional source diagnostics do not govern identity.

`validate` returns a `ValidationResult`. Errors make it invalid; warnings remain
valid unless `warnings_invalid=True`. Missing optional tables alone are valid.
Consumers can inspect results, partition by validation, or select with independent
predicates without imposing a study-specific rejection policy on the library.

Synthetic tests establish software behavior. Private-data, real-pixel, and downstream
scientific qualification require their own evidence. See
[loading measurements](../benchmarks/README.md) for synthetic scale results.

### Incomplete contacts and contested ownership

`Patient.claimed_exams` includes owned exams and all exams naming that patient
in their source claims, once each. `Patient.exams` retains its ownership-only
meaning. `Exam.contested` marks multiple source claims, including when an owner
was explicitly chosen. Patient partitions include claimed exams and descendants;
a contested exam can therefore occur in more than one patient partition.

`Exam.unkeyed_findings` retains each assessment row lacking a finding number,
with its interpretation and descriptors, `finding_number=None`, and UNKNOWN
laterality. `reported_laterality` separately retains the source side: a supplied
null means BILATERAL under EMBED semantics, just as for keyed findings. An
absent/unbound side column or unrecognized code stays UNKNOWN. These are
snapshot records, not invented finding entities. Include
them when reviewing all assessments of an exam. Refresh replaces an addressed
exam/input-table snapshot; merge appends incoming rows and reports that identity
is required to deduplicate them. Repeated merge loads retain repeated rows.

`load_embed(invalid_accessions=("999",))` excludes the internal V2 sentinel from
exam identity by default; pass `()` to disable or supply other values. In tables
whose accession is part of row identity (exams, findings, procedures, pathology,
MagView) such rows are retained in `Patient.invalid_accession_records` and
`graph.unresolved_records` with an `invalid_accession` issue. In tables where the
accession is only context (patients, images, histories, body measurements) the
row loads without an exam link, and one INFO `invalid_accession_context` issue per
table counts those rows. Under `parents="existing"`, sentinel rows outside the
subset are counted in that table's INFO `rows_outside_graph` issue. Missing patient IDs leave them graph-scoped.
Refresh replaces each addressed patient/input-table snapshot; merge appends all
incoming rows with a diagnostic because no identity can deduplicate them. Invalid rows never become exams or clinical children.
Mapped values remain available by semantic `grain.field` names. The supported
record classes live in `embed_data_graph.clinical.incomplete`. Reported procedure
and pathology facts on invalid rows are additionally normalized into
`UnresolvedClinicalRecord` values under `Patient.unresolved_clinical_records`
and the graph unresolved table, with reason `invalid_accession`. They retain
the reported invalid accession and follow the same refresh/merge snapshot as
the raw wrapper. No typed record is emitted for a grain without reported facts.
The wrapper and typed records describe the same source row, not independent
clinical events.

Exam bindings include `accession_type`, `total_left_findings` (`total_L_find`),
and `total_right_findings` (`total_R_find`). The patient `cohort_number`
(`cohort_num`) is an opaque string, with varying observations resolved like
other patient attributes. Counts are reported values, never recomputed.

### Tabular projections

Projections read a snapshot of current entity values without changing graph
membership or ownership. Records and frames are detached; metadata and consumer
attributes are excluded. Selections project selected roots, descendants and
ancestor context, with the same membership rules as partitions. Entity tables
retain one row per registered entity and deterministic semantic keys, including
when source DataFrame indexes are duplicated or reordered. Supplemental snapshot
records have occurrence keys that are explicitly not clinical identities.

The library uses one clinical date grammar everywhere (loading, validation, as-of lookups
and projection): ISO dates or timestamps with an optional UTC offset, `YYYYMMDD`
text or integers, and US `MM/DD/YYYY`. Other text, such as ISO week dates, is
not a date. Day-level uses (identity, validation, `history_as_of`,
`attribute_as_of`) take the calendar day as reported, so an offset never moves
the clinical day. Projection normalizes to naive UTC, within 1678-01-01 inclusive to 2262-01-01 exclusive. Missing or
invalid dates are null. Dates are checked when they load: an unreadable one is a
`value_parse` issue, and projection adds no issues. `graph.load_issues` retains
historical load diagnostics, deduplicated across loads, and the `issues` table
projects exactly those. Partitions/selections retain load issues
that address included entities; unaddressed batch diagnostics remain on the full
graph. See [tabular schemas](tabular.md) for types and relationship contracts.

Grain-table columns are generated from the typed views plus declared columns,
so their names, order and types change only with a declaration and a migration
note. Raw values project only on request; see [Source values](#source-values).

Incomplete clinical records preserve their reported accession and finding number
as optional source facts, not new identities. Subsets retain unresolved records
through their reported exam even when their referenced finding is absent.
The unresolved projection exposes typed registry facts for unkeyed entries and
fills only the date columns applicable to the record type; unrelated columns in
the shared schema remain null. An unreadable applicable date was reported at load
as `value_parse` on the record's row.


When a finding number is split, clinical entities retain their unambiguous exam
link while the original finding reference remains unresolved. Each
`ambiguous_finding_reference` diagnostic identifies the clinical `grain` and
`identity`, plus the original `finding_key` and candidate finding keys/sides.
In the `issues` projection, `kind` and `entity_key` join to that clinical entity.
Incomplete records stay exam-scoped snapshots; their projected diagnostic joins
`unresolved.record_key` rather than inventing an entity identity. A missing
procedure identity still requires complete mapped procedure columns or a
patient-scoped pathology record ID; finding ambiguity does not supply one.


## Registry tumor identity

Registry entries are tumor records keyed by `(patient_id, record_id)`, the
patient and `TUMOR_RECORD_NUMBER`, expected to be unique per patient. The
registry group ID `cancer_outcome_registry_id` is a nullable attribute: it is
often missing, and several tumors can share it. A row without a tumor record
ID is an unkeyed record of its patient and is never matched to a keyed entry.
Rows sharing a key and a group (or with no group) are one entry; their
disagreeing values become `conflicting_value`.

Rows of one patient and tumor number under different non-null registry groups
are different tumors sharing an identity, and are never merged. Each group's
entry is keyed `(patient_id, record_id, identity_group)` with
`identity_group` set to its group ID, an entry stored under the pair is
rekeyed to its group, and rows without a group keep the pair key on their own
entry. The load reports WARNING `ambiguous_registry_identity` naming the
entries. On a merge load a stored entry's group counts; on a refresh load
only an entry already split does, so refresh still rewrites a group ID.

MagView's pointer is a group pointer `(patient_id, registry_id)` stored in
`Exam.registry_group_references`. It reaches every registered entry of that
patient with that group ID, so MagView does not discard or pick among multiple
tumors. Exact entry keys live in `Exam.registry_references`. Pointer
resolution is independent of load order and updates when tumors arrive, change
group, or are removed. Unmatched pointers stay visible.

`registry_entry(patient_id, record_id)` finds the one entry with that patient
and record ID, None when there is none, and raises `AmbiguousLookupError`
(with every entry as `candidates`) when there are several;
`registry_record_entries(patient_id, record_id)` lists them without raising,
and `registry_group(patient_id, registry_id)` lists a group. Rekeying a tumor
updates exact references; a group pointer follows the group ID. Detaching one
tumor reached through a group pointer replaces that pointer with exact
references to the group's other current tumors. Copies preserve the reference
form and independently copy tumor facts and consumer state.
