# Changelog

## Unreleased

### Migration (draft)

Draft migration lines for 0.4.0. Each observable change appends one line here;
the table is compiled at release.

- kind: support | old: Python 3.9–3.13 | new: Python 3.12–3.13 (`requires-python = ">=3.12"`) | action: run on Python 3.12 or newer | silent: no
- kind: removed | old: `embed_data_graph.imaging.landmarks` (`ImageLandmark`, `LandmarkType`, `BreastGeometry`), `core.anatomy.ContinuousAnatomicalPosition`, `MammogramImage(landmarks=...)`, `.landmarks`, `.add_landmark()`, `.breast_geometry()`, `to_dict()['landmarks']` | new: none (landmark identification and localization are downstream processing; see the separate mammo-landmark-pipeline project) | action: keep landmarks in `image.metadata` or a downstream package | silent: no
- kind: behavior | old: four date parsers (validation and history anchors ISO-only; projection ISO + `MM/DD/YYYY`, with Python-version-dependent `fromisoformat` extensions) | new: one grammar everywhere: ISO with optional time/offset, `YYYYMMDD` text or integer, `MM/DD/YYYY` (`core.dates`) | action: expect US and `YYYYMMDD` dates to anchor history, attribute contexts and body measurements and to pass `validate` (no `date_format`); ISO-week and other extended text is no longer a date in projection; `history_as_of`/`attribute_as_of`/`attribute_resolution` also accept date text | silent: yes
- kind: behavior | old: an unparseable populated patient/exam/finding value (for example a non-numeric age) became unknown silently | new: it still becomes unknown, and one WARNING `value_parse` issue per field and entity names `grain`, `identity`, `field` and `value` | action: none; filter `value_parse` to audit inputs | silent: no
- kind: identity | old: `ProcedureIdentity.performed_date` was the date's text form, so `datetime(2020, 1, 5)` ("2020-01-05 00:00:00"), `20200105` and `2020-01-05` made three procedures | new: the reported day as ISO `YYYY-MM-DD` ("2020-01-05"); unparseable text keeps its stripped form and emits `value_parse` | action: rebuild graphs from source; do not refresh or merge into graphs built by ≤0.3.1; procedure and pathology `("procedure", …)` keys and `entity_key` values change for non-ISO inputs | silent: yes
- kind: behavior | old: procedure, pathology and registry values were compared as raw cells, so `1` and `"1"` conflicted (pathology became `ambiguous_pathology_identity`, fields became unknown with `conflicting_clinical_values`) | new: compared after normalization (`1`, `1.0`, `"1"`, `"1.0"` are equal); the first supplied value is kept | action: expect previously unresolved pathology and nulled fields to resolve | silent: yes
- kind: behavior | old: rows with a sentinel accession (`999`) in image, patient, history and body-measurement tables were diverted to `invalid_accession_records` (an image never loaded) | new: they load without an exam link; one INFO `invalid_accession_context` per table counts them; exams, findings, procedures, pathology and MagView still divert | action: expect more images and history rows; filter on `accession_number is None` if needed | silent: yes
- kind: behavior | old: under `parents="existing"`, each sentinel row outside the subset raised one ERROR `rows_outside_graph` | new: counted in the table's single INFO `rows_outside_graph` | action: none | silent: no
- kind: behavior | old: `validate(graph)` inspected nothing and returned `valid=True` | new: it inspects every registered entity of every kind, in kind and registration order | action: expect real issues and `valid=False` where entities are invalid | silent: yes
- kind: behavior | old: `to_dict()` could contain `date`, `datetime`, `Timestamp`, NaN/`NaT` and NumPy scalars, so `json.dumps` failed | new: dates and datetimes are ISO text, missing scalars are None, NumPy scalars are Python scalars | action: parse ISO text if you relied on date objects in `to_dict()` | silent: yes
- kind: behavior | old: a path, text or single mapping passed as a table gave one ERROR `row_not_mapping` issue and loaded nothing; `graph.procedure(tuple)` returned None | new: `TypeError` for both, and a 4-tuple is converted to `ProcedureIdentity` | action: pass rows or a DataFrame; wrap a single row in a list | silent: no
- kind: behavior | old: ROIs built from image rows took `source_path` from the `rois` binding even when `columns={"images": {"source_path": ...}}` remapped it (original-space images got anonymized ROI paths) | new: they use the image's binding | action: drop any `rois.source_path` override added to work around this | silent: yes
- kind: removed | old: `normalize_magview_location(clock_code=...)` and its `unknown_clock_code` warning | new: none; the clock hour is read from `location_code`, as EMBED writes it | action: pass clock hours in `location_code` | silent: no
- kind: behavior | old: `graph.attach(patient, exam)` set an explicit owner without a claim, `patient.add_exam` set the owner even on a contested exam, and `detach` left the claim behind | new: both add the patient's claim and reconcile (a contested exam stays unowned); `detach` removes the claim and reconciles; a key collision during `update`/`rekey` names the entity you changed | action: use `graph.assign_patient` to choose an owner explicitly | silent: yes
- kind: removed | old: `graph.claim_patient(exam, ids)` | new: `graph.set_patient_claims(exam, {*exam.asserted_patient_ids, *ids})` | action: replace the call | silent: no
- kind: key | old: `unresolved.record_key` / `unresolved_values.record_key` were the full canonical encoding of the record (averaging ~5 KB per row at scale) | new: `<32 hex sha256>:<occurrence>`, e.g. `3f2a…c9:0`; `issues.entity_key` for issues about unresolved records uses the same value, so their `issue_key` values change too | action: rebuild any cache keyed by these values; joins between the three tables are unchanged | silent: yes
- kind: behavior | old: `entity.update(name=...)` / `graph.update(entity, name=...)` with a name the entity did not have silently added an attribute | new: `ValueError` naming the unknown field; `allow_new=True` (keyword-only) adds consumer attributes | action: pass `allow_new=True` where new attributes are intended | silent: no
- kind: removed | old: `RegionOfInterest.resize()`, `.realign()`, `.intersection_area()`, `.iou()`, `.containment_ratio()`, `.center_distance()` | new: none (coordinate transforms and ROI comparison are downstream processing; flips/transposes: mammo-aligner `realign_box`) | action: scale/offset: multiply and add on `roi.coordinates` (half-open stops); matching: compute overlap in the consumer | silent: no
- kind: rename | old: `RegionOfInterest.y_max` / `.x_max` (exclusive stops despite the name) | new: `RegionOfInterest.y_stop` / `.x_stop` (same values), plus `roi.box` (a `Box`) | action: rename; never treat the old values as inclusive maxima | silent: no
- kind: rename | old: `RegionOfInterest.from_embed_coordinates(coords, **metadata)` (forwarded constructor keywords) | new: `**options` | action: none for keyword callers | silent: no
- kind: added | old: none (each consumer converted half-open boxes back to inclusive pixels itself) | new: `embed_box(coordinates, height, width)`, the embed-roi-curation covering rule | action: replace local inclusive-box conversions | silent: no
- kind: signature | old: `Finding(accession_number, laterality, finding_number, ...)` | new: `Finding(accession_number, finding_number, *, laterality, ...)`; every later parameter keyword-only | action: `Finding(a, side, n)` → `Finding(a, n, laterality=side)`; positional calls now raise TypeError | silent: no
- kind: signature | old: `Patient(patient_id, sex, birth_year, ...)` positional | new: `Patient(patient_id, *, sex=..., ...)` | action: pass everything after `patient_id` by keyword | silent: no
- kind: behavior | old: `source=` on Patient, Exam and Finding accepted any object | new: a `SourceRef` or None, else TypeError (as on every other entity) | action: pass `SourceRef` values | silent: no
- kind: behavior | old: `MammogramImage`/`RegionOfInterest` kept surrounding whitespace in `image_id`/`roi_key` | new: stripped, like patient, accession and finding keys | action: none unless keys relied on padding | silent: yes
- kind: move | old: `embed_data_graph.clinical.pathology.UnkeyedRegistryEntry` / `.UnresolvedClinicalRecord` | new: `embed_data_graph.clinical.incomplete` (beside `UnkeyedFinding` and `InvalidAccessionRecord`); root exports unchanged | action: import from `embed_data_graph` | silent: no
- kind: added | old: `code == "S"` (always False) or `code.code == "S"` | new: `Code.matches(*codes)` (case-insensitive; comma-separated text as token sets) | action: optional | silent: no
- kind: typing | old: `ProcedureIdentity(procedure_type: Code, laterality: Laterality)` while runtime accepted text | new: constructor accepts `Code | str` and `Laterality | str`; attributes stay `Code` and `Laterality` | action: none | silent: yes
- kind: typing | old: `RegionOfInterest.frame_provenance: Optional[str]` | new: `Optional[Literal["source_supplied", "source_derived"]]` (`imaging.rois.FrameProvenance`); not checked at runtime | action: type checkers flag other strings | silent: yes
- kind: added | old: unpack `pathology.identity` (`(patient_id, record_id)` or `("procedure", ProcedureIdentity)`) | new: read-only `Pathology.patient_id`, `.record_id`, `.procedure_identity` | action: optional | silent: no
- kind: added | old: `graph.parents(entity, kind)` | new: `Finding.patient`; `Procedure.exams`/`.patient`; `Pathology.procedures`/`.findings`/`.exams`/`.patient`; `CancerRegistryEntry.patient`; `MammogramImage.patient`; `RegionOfInterest.exam`/`.patient` | action: optional | silent: no
- kind: typing | old: `MammogramImage.exam` and `RegionOfInterest.image` typed `Optional[Any]`; `Finding(laterality: Laterality)` | new: `Optional[Exam]`, `Optional[MammogramImage]`; `laterality: Laterality | str` | action: none | silent: yes
- kind: typing | old: `records`/`table`/`table_schema(name: str)` on graphs and selections | new: `name: TableName` (a `Literal` of the 20 names) plus `core.tabular.TABLE_NAMES`; unknown names list the valid ones | action: annotate dynamic names as `TableName` | silent: yes
- kind: behavior | old: `graph.get(kind, key)` raised `KeyError` for an unknown kind and accepted any `str` statically | new: `kind: Level`; an unknown kind raises `ValueError` listing the eight kinds | action: catch `ValueError`; annotate dynamic kinds as `Level` | silent: no
- kind: behavior | old: unknown selection/partition levels, `columns=` tables or semantic names, and `source_keys=` tables named only the bad value | new: the `ValueError` also lists the valid choices | action: none (match on the exception type, not the message) | silent: yes
- kind: added | old: one `graph.table(name)` call per table, or `graph.tables()` for all 20 | new: `graph.tables(names)` / `selection.tables(names)` builds the named tables from one traversal | action: replace per-table loops | silent: no
- kind: added | old: pandas installed separately; a bare `ModuleNotFoundError` from `table`/`tables` | new: `embed-data-graph[pandas]` extra (`pandas>=2.0`); the `ImportError` names it and `records` | action: depend on the extra if you use DataFrames | silent: no
- kind: added | old: no per-table counts on `LoadReport` | new: `LoadReport.counts: Mapping[str, TableCounts]` (`rows`, `outside_graph`) for each table passed; `TableCounts` root-exported | action: optional | silent: no
- kind: behavior | old: default reprs (`<Exam object at 0x…>`; `LoadReport` printed every issue; `Code` printed all fields) | new: entities print their key fields, `DatasetGraph` per-kind counts, `Selection` level and size, `LoadReport` severity and row counts, `Code('B', 'Biopsy')` | action: none unless code parsed reprs | silent: yes
- kind: behavior | old: missing/incomplete identity issues (`missing_<grain>_identity`, `missing_finding_identity`, `incomplete_{procedure,pathology,registry,medication_history,procedure_history}_identity`) named no columns | new: `context["missing_fields"]` (semantic) and `context["columns"]` (bound physical column, None when unbound), also in the message; issue keys change accordingly | action: none unless issue keys or messages were stored | silent: yes
- kind: removed | old: `sources.embed.magview`, `sources.embed.histories`, `sources.embed.procedures_pathology` modules; `core.graph.ensure_graph`; `sources.embed.clinical.load_clinical`; `sources.embed.imaging.load_imaging` | new: private (`_magview`, `_histories`, `_procedures_pathology`, `_ensure_graph`, `_load_clinical`, `_load_imaging`) | action: load through `load_embed`; attach through entity `add_*` methods or `graph.attach` | silent: no
- kind: added | old: `embed_data_graph.core.selection.Selection`, `embed_data_graph.core.source.IssueSeverity` | new: root exports `Selection`, `IssueSeverity`; the supported surface is the table in docs/api.md | action: import from `embed_data_graph` | silent: no
- kind: added | old: none | new: `entity.source_values` (`SourceValues` of `SourceValue`, with `Provenance` and `Conflict`; root-exported) and `core.source_store`; empty until the C6 loader writes it | action: none | silent: no
- kind: added | old: none | new: `core.parsers` (`Parser`, `ParseError`, scalar parsers, `enum_parser`, `vocabulary_parser`, plausibility ranges) as a supported specialist module | action: none | silent: no
- kind: behavior | old: `validate` applied the age/year/month/hour/birth-year ranges to any object with an attribute of that name | new: only to the class that declares it (`HistoryTimeEstimate`, `Exam`, `Patient`, `ClockFacePosition`, and their subclasses) | action: none unless a consumer type relied on the name match | silent: yes
- kind: rename | old: `conflicting_<grain>_<field>` (for example `conflicting_exam_density`) and `conflicting_clinical_values` | new: `conflicting_value`, with `context["grain"]`, `["field"]` (`descriptor_<n>` for pathology slots), `["identity"]`, `["values"]` in first-seen order, and `["reason"] == "merge"` for merge conflicts | action: filter on `code == "conflicting_value"` plus `grain`/`field`; ELP updates its constant | silent: no
- kind: added | old: issue codes undocumented; the entity an issue concerns was inferred by parsing its code and context | new: `sources.embed.issue_codes` (`ISSUE_SEVERITY`, `IssueCode`) with a table in docs/api.md; `Issue.subject` `(kind, key)` set by the loader and included in `Issue.to_dict()` | action: none; `issues` table `kind`/`entity_key` are unchanged | silent: no
- kind: rename | old: `conflicting_image_values` (ERROR, no values in context) | new: `conflicting_value` (WARNING) with `grain="image"`, `field`, `values` | action: filter on `conflicting_value` | silent: no
- kind: added | old: none (each consumer kept its own column-to-object assumptions) | new: `embed_data_graph.sources.embed.specs` (`TableSpec`, `ColumnRule`, `TABLE_SPECS`, `LEVEL_KEY_ROLES` and the `EmbedTable`/`ColumnLevel`/`ColumnRole`/`Space` types): the level, key columns, role and identity space declared for each input table's columns | action: optional; read `TABLE_SPECS[table].level_of(column)` | silent: no
- kind: signature | old: `sources.embed.columns.resolve_columns(overrides)` returned mutable `{table: {field: column}}` dicts | new: `resolve_columns(columns=None, *, levels=None)` returns `{table: ResolvedTable}`; each `ResolvedTable` is a read-only `{field: column}` mapping with `.spec` and `.level_of(column)`; `levels=` overrides spec levels for that call only | action: reading `resolved[table][field]` is unchanged; instead of mutating a resolved map, pass a partial override such as `columns={"pathology": {"record_id": "report_id"}}` (item assignment now raises TypeError) | silent: no
- kind: behavior | old: a reversed `columns=` map (`{"empi_anon": "patient_id"}`) raised "Unknown … semantic column(s)" | new: the `ValueError` says the map looks reversed and shows the corrected entry | action: none (match on the exception type) | silent: yes
- kind: added | old: one identity space per graph, whatever `columns=` pointed at; original and anonymized loads made two disconnected copies of each patient, exam and image | new: `DatasetGraph(primary_space="anon"|"orig")`, `graph.primary_space`, `graph.contains_phi`, `entity.ids[space]` (`core.identity.SpaceIds`) and `space=` on `patient`/`exam`/`finding`/`source_image`/`image_at_path`; secondary identifiers are indexed per space and a value shared by several entities finds none | action: optional; key by original IDs with `into=DatasetGraph(primary_space="orig")` instead of remapping `columns=` | silent: no
- kind: added | old: none | new: `load_embed(spaces=, table_versions=, phi_pairs=)` and `sources.embed.spaces` (`classify_columns`, `TableSpaces`, `PHI_EXCEPTIONS`, `TableVersion`); pairs are learned only where both values are populated, one-space rows resolve through learned pairs, dates never translate | action: pass `spaces=("anon", "orig")` to read original columns; declare image table versions | silent: no
- kind: behavior | old: a table holding only original identifiers (`empi`, `accession`, `orig_dicom_path` and no `*_anon`) loaded nothing useful through the default bindings | new: `ValueError` unless `spaces` includes `"orig"`; columns bound explicitly through `columns=` are not counted as evidence | action: pass `spaces=("anon", "orig")`, or `into=DatasetGraph(primary_space="orig")` | silent: no
- kind: behavior | old: an identity field could be bound to any column | new: binding `patient_id` or `accession` to a site MRN (`cmrn`, `ejcmrn`, `euhmrn`) raises `ValueError`; MRNs are original-space patient attributes | action: bind `empi`/`PatientID` instead | silent: no
- kind: behavior | old: only a `cohortN/patient/study/series/SOP.dcm` path supplied an image's patient, study and series | new: the last four components of any path below its root do, whatever directories precede them (EMBED has no `cohortN` parent; 3D paths add a level); a non-EMBED path of four or more components now yields these facts too, and a disagreeing bound patient gives `source_patient_path_mismatch` | action: none for EMBED paths; expect study/series UIDs and patient claims on real EMBED images that had none | silent: yes
- kind: added | old: none | new: issue codes `undetermined_table_version`, `table_version_mismatch`, `ambiguous_phi_pair` (WARNING) and `missing_primary_identity` (ERROR); a pairing that meets several partners in either direction (one original image accession with several `acc_anon`, or the reverse) gives `ambiguous_phi_pair` naming both spaces and is left unresolved; a merge contradicting a stored cross-space identifier gives `conflicting_value` with `field="ids.<space>.<role>"` | action: add to issue filters | silent: no
- kind: added | old: table parameters typed with the private `core.tables._TableInput`; `core.tables` (`iter_records`, `TableRecord`) importable | new: root-exported `TableInput` (row mappings or a DataFrame); row normalization is internal (`sources.embed._rows`) and no longer copies the DataFrame index | action: annotate table variables as `TableInput`; do not import `core.tables` | silent: no
- kind: behavior | old: a CSV header row repeated inside the data (every cell equal to its column name) loaded as an image, exam or patient keyed by a column name, such as image `anon_dicom_path` | new: skipped, with one INFO `repeated_header_rows` per table (`rows`, `ordinals`); still counted in `TableCounts.rows` | action: none | silent: no
- kind: identity | old: registry entries keyed `(patient_id, registry_id)`, or `(patient_id, registry_id, record_id)` when `TUMOR_RECORD_NUMBER` was present; a row without `cancer_outcome_registry_id` was unkeyed | new: keyed `(patient_id, record_id)` (`empi_anon`, `TUMOR_RECORD_NUMBER`, D-a); `registry_id` is a nullable attribute; a row without a tumor record ID is unkeyed (its group ID stays in `payload["registry_id"]`) | action: rebuild graphs; registry `entity_key`, `exam_registry.target_key` and `issues.entity_key` for registry issues change; key lookups by tumor | silent: no
- kind: signature | old: `CancerRegistryEntry(patient_id, registry_id, payload, metadata, source, record_id=None)`; `graph.registry_entry(patient_id, registry_id, record_id=None)` | new: `CancerRegistryEntry(patient_id, record_id, payload, metadata, source, *, registry_id=None)` with `.group`; `graph.registry_entry(patient_id, record_id)` and `graph.registry_group(patient_id, registry_id)` | action: pass the tumor record ID second; look groups up with `registry_group` | silent: no
- kind: signature | old: `Exam.registry_references` held group pairs `(patient_id, registry_id)` and exact triples; `set_registry_assignments` took either | new: `Exam.registry_group_references` holds MagView group pointers `(patient_id, registry_id)` (set by `set_registry_assignments`); `Exam.registry_references` holds exact entry keys `(patient_id, record_id)` | action: read MagView pointers from `registry_group_references` | silent: no
- kind: behavior | old: `columns={"registry": {"record_id": None}}` kept the two-part key; `registry_id` was required | new: `record_id` is required and `registry_id` optional | action: bind `record_id` to the per-tumor column | silent: no
- kind: schema | old: `registry` columns `patient_id registry_id … record_id` (record_id appended) | new: `patient_id record_id registry_id …`; `unresolved.registry_id` carries an unkeyed row's group ID | action: select columns by name | silent: yes
- kind: rename | old: `registry_merge_requires_registry_id` | new: `registry_merge_requires_record_id` | action: update issue filters | silent: no
- kind: identity | old: MagView pathology without a record ID keyed `("procedure", ProcedureIdentity)`, one bundle per procedure shared by its findings | new: `("procedure", ProcedureIdentity, (accession, finding_number))`, one bundle per procedure × finding (D-b); a row without a finding keeps the procedure-only key | action: expect more pathology bundles; read `bundle.finding_key` instead of unpacking | silent: yes
- kind: removed | old: rows of one procedure that disagreed on a descriptor slot or severity became unresolved with `ambiguous_pathology_identity` | new: one bundle per key; each disagreeing value becomes unknown with `conflicting_value` (K1) | action: filter `conflicting_value` instead of `ambiguous_pathology_identity` | silent: no
- kind: behavior | old: `finding.pathology` included every bundle of its procedures | new: only a procedure's bundles keyed to no finding or to this finding's source number | action: none; use `procedure.pathology` for all of a procedure's bundles | silent: yes
- kind: added | old: none | new: `Pathology.finding_key` | action: optional | silent: no
- kind: added | old: `entity.source_values` was always empty after a load; `TableSpec` levels were declarations only | new: the level router stores every source column raw on the entity of its spec level, with space and `Provenance(table, release, source_scope, load)`; rows reaching one entity keep differing values as a `Conflict` | action: read raw columns through `entity.source_values`; expect higher retained memory per entity | silent: no
- kind: added | old: none | new: `DatasetGraph.without_space(space)` returns a deep copy without that secondary space's `ids`, indexes, source values, row-snapshot columns and issues about it; `contains_phi` is then False unless keys came from original columns | action: optional; share `graph.without_space("orig")` instead of hand-dropping columns | silent: no
- kind: added | old: `SourceValues.to_dict()` exported every stored column | new: `to_dict(spaces=None)` includes identifier columns of the primary space plus `anon` by default; pass `spaces=("anon", "orig")` for original ones (non-identifier columns always included) | action: pass `spaces=` to export original raw columns | silent: no
- kind: schema | old: `repr(DatasetGraph)` ended with `source_scope=...` | new: it also shows `primary_space=...` and `contains_phi=...` | action: none unless code parsed the repr | silent: yes
- kind: added | old: none | new: `load_embed(levels=, release=)`: per-load column moves (forwarded to `resolve_columns(levels=)`) and a provenance release label | action: optional | silent: no
- kind: added | old: none | new: INFO `default_level_columns` once per load listing MagView columns its spec does not map | action: filter INFO issues if unwanted | silent: no
- kind: added | old: an exam claimed by two patients, or an image series spanning two, raised no issue | new: ERROR `exam_patient_conflict` (subject the exam) and `series_patient_conflict` (no subject) (K17) | action: review these exams; assign an owner with `graph.assign_patient` | silent: no
- kind: behavior | old: exam patient claims were kept per table, so a later load of the same table moved the exam to a new patient | new: claims are kept per table and `release=`; a different release keeps both claims and leaves the exam unowned instead of re-parenting it | action: none for loads without `release=` | silent: yes
- kind: added | old: the loader wrote `Exam._unkeyed_findings`, `Patient._invalid_accessions` and `Patient._set_unresolved_clinical` directly | new: `Exam.replace_unkeyed_findings`, `Patient.replace_invalid_accession_records`, `Patient.replace_unresolved_clinical_records`; one graph-owned writer keeps `unresolved_records` entries in one shape (LOAD-8, MODEL-3) | action: use the replace methods instead of private state | silent: no
- kind: schema | old: clinical `unresolved_records` entries had `payload`, `attachment`, `reason`, `record` | new: they also have `kind`, like every other entry | action: none | silent: yes
- kind: behavior | old: MagView location warnings, `duplicate_finding_number` and image row issues had `Issue.subject` None | new: subjects name the finding, the exam and the image (`("image", image_id)` once an ID or SOP is known) | action: filter by `issue.subject`; projections now give these issues `kind`/`entity_key` | silent: yes
- kind: import | old: no runtime dependencies | new: `mammo-aligner @ git+https://github.com/beatrice-b-m/mammo-aligner.git@v0.4.0`, installed with the package | action: none for git installs; offline or `--no-deps` installs must provide it | silent: no
- kind: added | old: none (consumers inferred orientation and flipped boxes themselves) | new: `MammogramImage.alignment` (a mammo-aligner `Alignment` from Patient Orientation, then FOV, then IOP; None for MR), `image.realigned(pixels=None, target=None)` returning `RealignedImage` (`pixels`, `rois`, `shape`, `pixel_spacing`, `alignment`, `transform`, `coordinate_frame_id`), `roi.realigned(target=None)`, and `AlignmentUnknownError` (a `ValueError`, raised only by `realigned()`, naming missing inputs); realigned copies carry `coordinate_frame_id = "alignment:<chest_wall>,<superior>"` | action: replace local orientation inference and box flips; unknown alignment is expected for GE Pristina v1 DBT, Fuji and Siemens DBT slices | silent: no
- kind: added | old: none | new: `out_of_bounds="clip"|"raise"` (keyword-only, default `"clip"`) on `image.realigned()` and `roi.realigned()`; clip clamps the copy's box to the image (a box wholly outside becomes zero-area on the nearest edge) and lists it in `RealignedImage.clipped_rois`; `RegionOfInterest.in_bounds` (None without an image shape); stored ROI coordinates never change | action: pass `out_of_bounds="raise"` to reject boxes outside the image; check `clipped_rois` or `in_bounds` to see what was clamped | silent: no
- kind: schema | old: `images` ends at `source_view_position` | new: `alignment_chest_wall`, `alignment_superior` appended (`left`/`right`/`top`/`bottom`/`unknown`; null for MR) | action: none unless code relies on the column count | silent: no
- kind: behavior | old: a vocabulary code written as decimal text (`tissueden` `"3.0"`, `calcnumber` `"-5.0"`) decoded as an unknown code that conflicted with `3`; procedure type and pathology descriptors read float codes as `"1.0"` | new: `core.parsers.source_code` reads whole numbers and their `.0` text as integer text for decoding and comparison (`vocabulary_parser`); `YYYYMMDD.0` text is a date | action: expect these codes to gain meanings and their conflicts to disappear | silent: yes
- kind: behavior | old: registry code properties (`source_laterality`, `histology`, `behavior`, receptors, stages, `vital_status`) kept decimal text as written (`"1.0"`) | new: whole-number text reads as integer text (`"1"`), as float cells already did | action: none | silent: yes
- kind: added | old: exam and image attributes were read from rows by the adapters | new: `sources.embed.views` (`View`, `VIEWS`): each exam and image attribute is parsed, after routing, from the raw value its field's column stored in `source_values`; spellings of one value agree through `Parser.compare`; `core.parsers` gains `CLINICAL_DAY_TEXT`, `LIFE_EVENT_AGE`, `lenient_enum_parser` and `Parser.not_reported` | action: none; read the parser of an attribute from `VIEWS` | silent: no
- kind: behavior | old: `exam_date` kept the source text (`"2020-01-02 00:00:00"` from a datetime64 cell, `"20200102"`, `"03/04/2020"`), so parquet and CSV reads conflicted, and unreadable text loaded and was flagged later by `validate`/projection (`date_format`, `invalid_date`) | new: the reported day as ISO `YYYY-MM-DD` text (`CLINICAL_DAY`); unreadable text loads as None with `value_parse` | action: compare `exam_date` as ISO text; read the source text from `exam.source_values` | silent: yes
- kind: rename | old: `image_numeric_parse` and `image_flag_parse` (ERROR, context `field`, `value`) | new: `value_parse` (WARNING) with `grain="image"`, `identity`, `field`, `column`, `parser`, `value` | action: filter `value_parse` with `context["grain"] == "image"` | silent: no
- kind: behavior | old: `value_parse` and `conflicting_value` for exam fields compared decoded values without normalization and were emitted with the exam rows | new: candidates compare through each parser (`2` and `"2.0"` agree; dates by day) and the issues are emitted after routing, with `column` and `parser` in `value_parse` context | action: none | silent: yes
- kind: behavior | old: a menarche or menopause age of 0 loaded as age 0; `pregnancyage_anon` was not bound | new: a life-event age of 0 is not reported and records None (`LIFE_EVENT_AGE`, K7; the 0 stays in `source_values`); `pregnancy_age <- pregnancyage_anon` is a new intake attribute observation; `live_births` 0 stays a real 0; `Unknown` and `Not Recorded` stay distinct values | action: drop local zero-age filters | silent: yes
- kind: rename | old: `body_measurement_numeric_parse` (context `patient_id`, `measure`, `value`) | new: `value_parse` with `grain="body_measurement"`, `identity`, `field` (the measure), `parser`, `value` | action: filter `value_parse` | silent: no
- kind: rename | old: `invalid_finding_distance` (context `identity`, `value`), `unrecognized_history_flag` and `invalid_history_time_component` (context `field`, `value`) | new: `value_parse` with `grain` (`finding` or `history`), `field`, `value` and `parser` (`number`, `history_flag`); the finding one keeps its subject and `identity` | action: filter `value_parse` by `grain`/`field` | silent: no
- kind: behavior | old: `Pathology.report_documented_date` kept the source text and `CancerRegistryEntry.diagnosis_date` cut the text to ten characters (`"20200109"` stayed `"20200109"`) | new: both are the reported day as ISO `YYYY-MM-DD` through the clinical grammar; unreadable report-date text is kept stripped, and an unreadable diagnosis date reads as None (the payload keeps it) | action: none | silent: yes
- kind: removed | old: `Finding.normalization_evidence` / `Finding.normalization_warnings` (constructor parameters, attributes, `to_dict()` keys and `values` leaves) and `clinical.findings.FindingNormalizationEvidence` / `FindingNormalizationWarning` | new: none; MagView location, depth and laterality warnings are only load issues (subject the finding, MODEL-10), whose context now names `field` and the raw `value`; the raw codes stay in `source_location_codes`/`source_depth_codes` and `source_values` | action: read warnings from `report.issues` or `graph.load_issues` filtered by `issue.subject == ("finding", finding.key)` | silent: no
- kind: behavior | old: MagView `depth` digits 1–9 raised `unknown_depth_code` | new: they are the catalog's grid codes (1A–3C, S4-008): no warning and no depth third | action: none | silent: yes
- kind: added | old: a finding with source number 0 loaded without comment | new: it still loads, with WARNING `unexpected_finding_number` (subject the finding; `field="finding_number"`, `value="0"`) | action: filter these findings if you treat `numfind` 0 as invalid | silent: no
- kind: behavior | old: raw source values compared with `==`, so loading image releases together (or one table read with two dtypes) marked `2153` vs `"2153.0"`, v1b vs v1c `ContentTime` precision and list vs tuple ROI text as a `Conflict` on almost every image | new: `core.source_store.raw_values_agree` treats these spellings as one value (numbers and numeric text without leading zeros, list/tuple containers, `ContentTime` by whole seconds); `SourceValues(same=None)` uses it by default | action: none; pass `same=` to `SourceValues` for strict equality | silent: yes
- kind: behavior | old: `MammogramImage.frame_count` read `ImagesInAcquisition` and was kept only for DBT images (1 for GE DBT, the slice count for Siemens slices) | new: it reads DICOM `NumberOfFrames` for every image and is None when that column is absent, which is true of every EMBED table today; `ImagesInAcquisition` loads as `images_in_acquisition` (D-d) | action: read `images_in_acquisition` where you used `frame_count` as Hologic v1 DBT slice counts; bind `columns={"images": {"frame_count": ...}}` only to a real frame count | silent: yes
- kind: added | old: DICOM spacing, implant, counter and compression columns stayed raw in `source_values` | new: `MammogramImage.pixel_spacing` / `.imager_pixel_spacing` (`(row, column)` mm from tuple text with either quote style, list or backslash text, or a sequence), `.breast_implant_present` (`YES`/`NO`; missing is None, never False), `.bits_stored`, `.series_number`, `.instance_number` (whole numbers), `.body_part_thickness`, `.compression_force`, `.slice_thickness`, `.spacing_between_slices` (numbers) and `.images_in_acquisition`, with `to_dict()` keys and `values` leaves; unreadable values are `value_parse`; `core.parsers` gains `PIXEL_SPACING`, `pixel_spacing` and `YES_NO` | action: none | silent: no
- kind: behavior | old: `RealignedImage.pixel_spacing` was always None | new: the image's `pixel_spacing`, else `imager_pixel_spacing`, in the target frame | action: none | silent: yes
- kind: added | old: none | new: `images` table columns `images_in_acquisition`, `pixel_spacing_row`, `pixel_spacing_column`, `imager_pixel_spacing_row`, `imager_pixel_spacing_column`, `breast_implant_present`, `bits_stored`, `series_number`, `instance_number`, `body_part_thickness`, `compression_force`, `slice_thickness`, `spacing_between_slices`, appended after `alignment_superior` | action: none; select columns by name | silent: no
- kind: added | old: MagView `loc` stayed raw | new: `Pathology.biopsy_location`, a `Code` from the new delimited `sources.embed.vocabulary.BREAST_LOCATION` (tokens kept, unlisted tokens in `unknown`), and `pathology` table columns `biopsy_location` / `biopsy_location_meaning` appended last; a row with only `loc` still creates no pathology | action: none | silent: no
- kind: behavior | old: an unreadable pathology report date, registry diagnosis date or unresolved-record date loaded as text and was flagged only when projected (`invalid_date`); `Pathology.report_documented_date` kept the stripped text | new: checked at load with WARNING `value_parse` (`parser="clinical_day"`) on the pathology, the registry entry (the patient for an unkeyed entry) or the unresolved record's `unresolved` row; `report_documented_date` is None and the text stays in `source_values` | action: filter `value_parse` instead of `invalid_date` | silent: yes
- kind: removed | old: the `issues` table added projection-time `missing_date` and `invalid_date` rows, recomputed on every projection | new: none; `issues` projects `graph.load_issues` only, a missing date is not an issue, and a readable day outside 1678–2262 projects as null without an issue | action: read unreadable dates from `value_parse`; test for null date columns directly | silent: yes
- kind: schema | old: grain-table columns were hand-listed by name (`_FIELDS`), with types from name sets | new: generated from the typed views (`sources.embed.views.VIEWS`; type and shape from each parser) plus declared structural, view-derived and adapter-typed columns; every existing column keeps its name, position and type, and a view without a column is appended to its table | action: none | silent: no
- kind: added | old: `ImageType` loaded as `MammogramImage.dicom_image_type` but had no `images` column | new: `images.dicom_image_type` (string), appended after `spacing_between_slices` | action: none | silent: no
- kind: added | old: `dbt_form`, `view_modification`, `recovered_laterality` and `recovered_view_position` were image properties only | new: `images` columns of the same names (enum values as strings; `dbt_form` null for non-DBT images), appended after `dicom_image_type` | action: drop any recomputation from the DataFrame | silent: no
- kind: added | old: none (consumers joined pathology → procedure → finding → exam themselves) | new: the resolved link table `exam_pathology` (`source_key` exam, `target_key` pathology), equal to `exam.pathology`; `TableName`/`TABLE_NAMES` gain it after `pathology_exams`, so `tables()` returns 21 tables | action: replace the manual join (ELP `pathology_events.py:158-183`); code that assumed 20 tables or positional `TABLE_NAMES` indexes after `pathology_exams` must shift | silent: yes
- kind: added | old: unparsed source columns were not projectable | new: `records`/`table`/`tables(..., source_columns=True | [names], spaces=None)` append raw `src.<column>` columns to grain tables (conflicts as the JSON text `{"conflict": [...]}`); not part of `table_schema`; no long `source_values` table | action: none | silent: no
- kind: added | old: `to_dict()` exported typed fields only | new: `entity.to_dict(source=True, spaces=None)` and `graph.to_dict(source=True)` add `"source_values"` (`SourceValues.to_dict` form); the default is unchanged | action: none | silent: no
- kind: added | old: `docs/tabular.md` hand-listed every column | new: `docs/columns.md`, generated by `python -m tools.generate_column_reference` from the schemas, with each grain column's origin (view parser and default source column, structural, derived, adapter) | action: read column lists there | silent: no

### Faster graph loading and tabular projection

- Reuse normalized rows across adapters and skip work for unrequested tables
  when projecting graph data. In a synthetic ELP load with 96,000 MagView rows
  and 1,600 registry rows, median loading time fell from 26.35 s to 16.01 s
  and median peak RSS rose from 1,666 to 1,857 MiB.
  [Loading profile and reproduction steps](benchmarks/projection-workload.md)

### Descriptor slots on unresolved pathology rows (#38)

- Append `descriptor_1`..`descriptor_10` and their `_meaning` companions to the
  `unresolved` schema. Unresolved pathology rows (incomplete procedure identity,
  invalid accession) now carry the same slot values and code normalization as
  `pathology` rows; the columns are null on other kinds.

### Separate tumors within registry groups (#35)

- Bind optional registry `record_id` to `TUMOR_RECORD_NUMBER` and use a third key
  component when present. Missing tumor IDs preserve legacy grouping; explicit
  column overrides support other documented per-tumor identifiers.
- Resolve patient/registry exam pointers to every tumor, including later arrivals,
  with one `exam_registry` row per tumor. Three-part references remain exact.
- Add optional `CancerRegistryEntry.record_id` and exact three-part lookup through
  `graph.registry_entry`. Append `record_id` to registry and unresolved schemas.
  Consumers should use the tumor ID for exact lookup or traverse registry entries;
  the group pointer does not pick one tumor. Mixed rows with/without tumor IDs
  remain separate rather than assigning missing identities.


### Clinical exam context for split findings (#36)

- Keep exam links for procedures and pathology with ambiguous finding numbers,
  including existing links and pathology reached through a procedure.
- Address ambiguity diagnostics to each clinical entity and include candidate
  finding keys and sides. Incomplete records retain exam context and diagnostics
  join their `unresolved.record_key`; corrected loads clear those snapshots.
- Keep original finding references unresolved; no side-based attribution is inferred.


### Repeated finding numbers on different sides (#32)

- Separate rows with the same accession/number and different populated valid
  finding sides; keep each side's descriptors, assessment and recommendation.
  Emit `duplicate_finding_number` with the source number and sides.
- Preserve ordinary two-part keys. Split findings use distinct opaque numbers
  and expose `source_finding_number` in the object, serialization and an appended
  `findings` table column. Use breast-side views or `exam.findings` to find them;
  the original number alone no longer resolves.
- Keep missing/null-side grouping unchanged unless a number is split. In split
  groups, absent/invalid sides remain UNKNOWN and null sides remain bilateral.
  Partial refresh/merge preserves the split. An existing known-side object is
  reused; an earlier UNKNOWN aggregate is detached to avoid carrying pooled
  facts into either side.
- Leave number-only clinical references unresolved, including existing links
  and wide MagView rows, and report `ambiguous_finding_reference`. Explicit
  consumer attachment is available after source review.


### Leading BI exam descriptions (#33)

- Recognize a leading `BI` token, ignoring case and initial whitespace, as
  bilateral at the same priority as `bil`. Embedded text such as `biopsy`
  does not trigger this rule.

### Typed facts on unresolved records (#28, #30)

- Project unkeyed findings' mammography descriptors in `unresolved` as the same
  typed columns as `findings` (`mass` through `implant_finding`, with `_meaning`
  companions and the same code normalization); null on other kinds.
- Add `raw_severity` to `unresolved`, so an out-of-scale pathology code on an
  incomplete or invalid-accession record is distinguishable from a missing one.
- The new columns are appended after the existing `unresolved` columns.

### Pathology severity conflicts (#29)

- `conflicting_clinical_values` issues now carry the `kind` and `entity_key` of
  the procedure, pathology or registry record whose value they nulled, so they
  join to that record in `issues`.
- Procedure-keyed pathology rows (no record ID) that disagree on the supplied
  severity are now unresolved as `ambiguous_pathology_identity`, like a
  descriptor-slot disagreement, and each keeps its own `severity` and
  `raw_severity`. Previously one `Pathology` kept a null severity that read the
  same as no code. Consumers counting `pathology` rows should also read these
  unresolved rows. Explicit record-ID conflicts still become unknown.

### Incomplete source normalization fixes (#26)

- Retain typed procedure/pathology evidence on invalid-accession rows alongside
  raw mapped values, without creating exams or clinical entities.
- Apply the keyed EMBED side rule to unkeyed `reported_laterality`: a supplied
  null is bilateral; absent/unbound columns and unrecognized codes are unknown.
  Consumers that treated all unkeyed null sides as unknown should use the
  corrected reported side; unresolved `laterality` itself remains UNKNOWN.

### Incomplete-record projection fixes (#24)

- Preserve reported exam and finding identifiers on unresolved clinical records,
  including in subsets whose referenced finding is absent.
- Expose source side as `reported_laterality` on unkeyed assessments without
  changing their unresolved finding identity or `laterality`.
- Project the same typed registry facts for unkeyed entries in `unresolved`.
- Emit missing/invalid-date diagnostics only for applicable unresolved fields.

### Incomplete clinical contacts (#20)

- Retain assessments without finding numbers on their exam, with unknown side.
- Expose contested exams through every claimant and include them in patient partitions.
- Retain configurable invalid accessions (default `999`) as patient-scoped records.
- Bind accession category, reported left/right finding totals and patient cohort number.

### Tabular projections (#21)

- Add graph and selection records, optional pandas tables, and inspectable schemas.
- Flatten clinical codes and dates; expose supplied links, nested values,
  unresolved records, and historical load/current projection diagnostics.
- Keep keys and row ordering independent of source indexes and physical mappings.

### Added

- Registry payload bindings for the internal registry file:
  `DATE_OF_DIAGNOSIS_ANON`, `LATERALITY`, `HISTOLOGY_ICDO3`, `BEHAVIOR_ICDO3`,
  `PRIMARY_SITE`, `T_Stage`, `N_Stage`, `M_Stage`, `STAGE_GRP`,
  `ESTROGEN_RECEPTOR`, `PROGESTERONE_RECEPTOR`, `HER2` and `VITAL_STATUS`, read
  through typed properties on `CancerRegistryEntry` and `UnkeyedRegistryEntry`
  (`diagnosis_date`, `laterality`, `icdo3`, `primary_site`, stages, receptors,
  `vital_status`). Registry laterality codes 0, 3, 5 and 9 load as an UNKNOWN
  side rather than being dropped; receptors keep their source codes.
- A `body_measurements` table input for the dated measurement table
  (`magview_bmi_anon`), bound by default to `empi_anon`,
  `collection_date_anon`, `height_inches`, `weight_pounds` and `bmi`. Each
  value is a patient attribute observation of the same name dated by its
  collection date, read with `Patient.attribute_as_of`.
  `Patient.replace_attribute_history` replaces one attribute's observations.
- Intake answers `menarche_age`, `menopause_age` and `live_births`, bound to
  `menarcheage_anon`, `menopauseage_anon` and `livebirths`, recorded as
  attribute observations per exam context without a patient scalar.
- `Exam.location_id`, an opaque exam-location identifier bound to
  `loc_num_anon`.
- A `cancer_history` table input for CancerHist, loading
  `CancerHistoryObservation` values (`embed_data_graph.clinical.histories`)
  read through `Patient.cancer_history` and the history kind `"cancer"`. The
  subject flag decodes to `about_relative`; relationship, category and cancer
  codes keep source codes without meanings, and BRCA, side and timing fields
  stay raw text, because their catalog meanings are provisional or
  unresolved.
- `Patient.history_known_on` and `Patient.history_as_of`. Reported history is
  captured at the intake of its context exam, so a fact is known on that exam's
  date, resolved on each access; facts without a resolvable date are left out
  of `history_as_of`. A load reports history with no context accession, or
  whose loaded context exam has no date or belongs to another patient, once per
  call as the WARNING `history_known_on_unresolved`.
- `Patient.attribute_resolution`, returning `AttributeResolution` with an
  `AttributeStatus` (`embed_data_graph.clinical.attributes`), so a caller can
  tell an attribute that was never reported from one whose latest reports
  disagree. `attribute_as_of` is unchanged.
- Image rows load `manufacturer`, `series_description`, `dicom_image_type`,
  `view_modifier` and `spot_magnification`, bound by default to
  `Manufacturer`, `SeriesDescription`, `ImageType`,
  `0_ViewCodeSequence_0_ViewModifierCodeSequence_CodeMeaning` and `spot_mag`,
  and keep the supplied view text as `source_view_position`. These were
  previously rejected as unknown image fields.
- `MammogramImage.dbt_form` (`DbtForm`: projection, reconstruction or unknown)
  for DBT images, read from projection or reconstruction wording; a Hologic
  series description naming neither form is a reconstruction, `MammogramImage.view_modification` (`ViewModification`:
  standard, modified or unknown), and `recovered_laterality` /
  `recovered_view_position`, which fall back to the series description only
  when no tag value was supplied. `DbtForm` and `ViewModification` are root
  exports. `view_position` coercion is unchanged, so a modified view still
  reads as its base view; use `view_modification` to keep it out of standard
  CC and MLO coverage.
- `Exam.imaged_laterality`, the `Laterality` of the breasts an exam imaged
  (LEFT, RIGHT, BILATERAL or UNKNOWN). It is read from the exam description by
  case-insensitive substrings in order (`bil`, then `left`, then `right`), the
  rule EMBED cohort pipelines use, never from findings or images.
  `Exam.breast_sides` is unchanged: it lists sides with a finding or image,
  which is not the set of breasts imaged.
- `UnresolvedClinicalRecord`, exported at the root, and
  `Patient.unresolved_clinical_records`. A procedure or pathology row that
  cannot resolve its identity (a missing side, date or type, or disagreeing
  pathology) now also carries a typed `record` in `graph.unresolved_records`,
  and the patient its row names reaches it. The record keeps what the row
  reported; an unreported procedure side is `UNKNOWN` and is never taken from
  the finding side. The identity issue's context now includes `patient_id`.
- `UnkeyedRegistryEntry`, exported at the root, and
  `Patient.unkeyed_registry_entries` / `Patient.set_unkeyed_registry_entries`.
  A registry row with a patient but no registry ID now loads as an unkeyed
  record of that patient, reported once per call by the INFO issue
  `unkeyed_registry_entries`. Refresh replaces the unkeyed records of each
  patient the rows address; merge preserves them and reports
  `registry_merge_requires_registry_id`. Unkeyed records travel with patient
  partitions and appear in `graph.to_dict()` under each patient.

### Changed

- MagView `height` and `weight` remain unbound and are now documented as
  intentionally so: they are unreliable and mostly missing, and the
  body-measurement table is the canonical source.

- `Patient.procedures` and `Patient.pathology` now include procedures and
  bundles whose identity names the patient but that no exam reaches, ahead of
  those reached through exams.
- An unresolved procedure or pathology row without an accession is kept under
  `("clinical", kind, ("patient", patient_id))` instead of under a single
  unattached address shared by all patients, so a refresh replaces it per
  patient. A pathology row now also addresses its exam or finding when it
  resolves, so a corrected row clears the stale unresolved record an earlier
  incomplete row left there.
- The default `registry` `registry_id` binding is now
  `cancer_outcome_registry_id`, the column name in the internal registry file
  and in the MagView assignment pointer. Previously it was
  `cancer_registry_id`, which matched no registry column. Inputs that still use
  `cancer_registry_id` can pass `columns={"registry": {"registry_id":
  "cancer_registry_id"}}`.
- Registry rows without a registry ID are no longer dropped with
  `incomplete_registry_identity`; that issue now means the row has no patient.
- `Patient.registry_entries` now includes the patient's entries that no exam
  is assigned to, ahead of entries reached through its exams. Previously only
  exam-assigned entries were returned, so a patient-scoped search missed
  registry diagnoses never linked to an imaging accession.
- The `findings` fields `mass`, `asymmetry`, `architectural_distortion` and
  `calcification` are no longer bound by default. The MagView `mass`,
  `asymmetry`, `arch_distortion` and `calc` columns were computed by a legacy
  labeling rule, not recorded by radiologists, and that rule has known errors,
  so loading them as source flags misrepresented them. `finding.descriptors`
  no longer contains these four keys after a default load. To keep the
  previous behavior, pass `columns={"findings": {"mass": "mass", "asymmetry":
  "asymmetry", "architectural_distortion": "arch_distortion",
  "calcification": "calc"}}`; the values then load as legacy derived codes.

### Fixed

- A pandas `NaT` in a dated column, such as a null `studydate_anon` in a
  patients frame or a null `collection_date_anon` in a body-measurement frame
  parsed with `pd.to_datetime`, is now a missing date. Previously it raised
  `TypeError` and aborted the whole load.

## 0.3.1 — 2026-10-21

Source release `v0.3.1`. This patch release fixes image identity: image and ROI
rows stored outside the `cohortN/patient/study/series/SOP.dcm` layout now load
by their `<SOP>.dcm` filename. The public API, Python 3.9–3.13 support and the
absence of mandatory runtime dependencies are unchanged.

### Fixed

- Image and ROI rows take the source SOP UID from a `<SOP>.dcm` filename in any
  directory layout. Previously the path had to match
  `cohortN/patient/study/series/SOP.dcm`, so anonymized tables, which have no
  SOP column, dropped files stored elsewhere with `unresolved_image_identity`.
  A mapped SOP column still wins, and `source_sop_path_mismatch` now compares
  it with the filename. A matching cohort layout still supplies patient, study
  and series facts.

### Changed

- `unparseable_image_path` is no longer reported, because the directory layout
  no longer decides whether an image loads. A path that names no SOP UID and
  leaves the row without identity is reported as `unresolved_image_identity`,
  whose context now includes the path. Consumers that filtered on
  `unparseable_image_path` can drop that filter.

## 0.3.0 — 2026-09-28

Source release `v0.3.0`. This release renames the project to EMBED Data Graph.
It is breaking only in name: the distribution, the import namespace and the
repository change, and the public API, loading behavior, Python 3.9–3.13
support and the absence of mandatory runtime dependencies are unchanged. The
Changed section gives the migration steps.

### Changed

- The project is renamed from EMBED Data Model to EMBED Data Graph. The
  distribution is now `embed-data-graph` and the Python namespace is now
  `embed_data_graph`. The source repository moves to
  `beatrice-b-m/embed-data-graph`. The old name suggested a common data model
  such as OMOP. The library builds a graph of the objects that EMBED rows
  describe and does not map them into a target schema. The API is otherwise
  unchanged.

  This is a breaking change with no compatibility shim: `embed_data_model` can
  no longer be imported. To migrate:

  1. Replace the `embed-data-model` dependency with `embed-data-graph`, pinned
     to the new tag or commit from
     `https://github.com/beatrice-b-m/embed-data-graph.git`.
  2. Replace every `embed_data_model` import with `embed_data_graph`, including
     submodules such as `embed_data_graph.sources.embed.columns`.
  3. Reinstall into existing environments. An editable install of the old
     distribution does not provide the new namespace.

## 0.2.1 — 2026-09-28

Source release `v0.2.1`. This patch release fixes incremental loading and
partitioning: later tables and partial extracts no longer overwrite patient
claims, anatomy or dated attributes loaded earlier, and partitions keep the
records and links that belong to their patients. It adds an opt-in
`parents="existing"` mode to `load_embed`; the default behavior of documented
APIs is unchanged apart from the fixes below. Python 3.9–3.13 support and the
absence of mandatory runtime dependencies are unchanged.

### Added

- `load_embed(..., parents="existing")` loads whole tables into a subset graph
  without adding patients or exams. A row loads only when every patient and exam
  it addresses is already in the target graph; skipped rows are counted in one
  INFO issue per table (`rows_outside_graph`). The default, `parents="create"`,
  keeps the previous behavior, which registers the patients and exams rows
  address. Previously, loading a full image table into a partition re-grew it
  with placeholder exams unless the rows were filtered first.

### Fixed

- Loading images, procedures or pathology after MagView no longer replaces the
  exam's patient claims. Claims are kept per source table, and refresh replaces
  only the claims of the table being reloaded. Previously the last table loaded
  won: an image path naming another patient could re-parent an exam or hide a
  conflict, and the result depended on load order. `set_patient_claims` still
  replaces every claim. An image row whose patient column disagrees with its
  path is reported as `source_patient_path_mismatch`.
- Partial finding extracts keep the anatomy they do not supply. A row with only
  distance or location no longer resets the finding's side and depth to
  unknown, and a side-only correction now moves the anatomical position to the
  new side instead of leaving it on the old one. MagView side and a narrow
  location table give the same position in either load order.
- A patient-attribute correction without the exam-date column replaces the
  observation for its accession's dated context. Previously it added a second,
  undated observation and the scalar attribute became unknown.
- `is_context` no longer reports a newly added object as context when it
  reuses the Python id of a removed one. Removing or moving an entity ends its
  context mark; later loads leave the mark unchanged.
- Patient partitions, `pop` and `register` of a patient now carry registry
  entries not assigned to an exam and procedures or pathology without an
  accession. Previously these were dropped from the copy or left behind.
- A partition keeps a link that only an exam outside it records, as an
  unresolved reference on the copied exam. Previously the link disappeared.
- Partitioning no longer scans every unresolved record once per group, which
  made per-exam partitions quadratic in the number of unresolved records.

## 0.2.0 — 2026-09-23

Source release `v0.2.0`. This release aligns the model with the EMBED
clinical-semantic catalog and simplifies the public API. It contains breaking
changes: coded fields load as `Code` values, several unused types and aliases
are removed, and relationships are resolved through the graph. The Removed and
Changed sections list each change and how to migrate. Python 3.9–3.13 support
and the absence of mandatory runtime dependencies are unchanged.

### Added

- `Code`, a source code together with its human-readable meaning. Assessment,
  recommendation, exam density/type/visit type/modality, finding descriptors,
  procedure type, pathology descriptor slots and patient-history category,
  code and result load as `Code` values decoded
  with EMBED vocabulary tables (`sources.embed.vocabulary`), generated from the
  EMBED catalog by `tools/generate_embed_vocabulary.py`. These fields no longer
  equal plain strings; compare `.code` or `.meaning`.
- Exam fields `density` (`tissueden`), `exam_type` (`mg_exam_type`),
  `visit_type` (`vtype`), `modality` (`modality_desc`) and `patient_age`
  (`age_at_study_anon`), loaded by default. `validate` flags a patient age
  outside 1-89 (EMBED top-codes ages at 89; zero is a data-quality error).
- Patient `race` and `ethnicity`, recorded per exam context like `sex`.
- Finding descriptors from the MagView mass, asymmetry, architectural
  distortion, calcification, other-finding and implant columns, stored in
  `finding.descriptors` as `Code` values under semantic names. Each descriptor
  follows refresh and merge on its own. Comma-separated codes are kept whole,
  with the meaning of each part.
  The unbound free-form `descriptors` binding is removed.

### Removed

- `core.birads` and its lexicon normalizers. They were never used by the loader
  and accept only English BI-RADS terms such as "oval", while EMBED stores
  source codes such as "O" in columns that mix finding kinds. EMBED finding
  descriptors are now loaded as their source codes (see Added).
- Graph internals exposed as API: `reference`, `remove_reference`,
  `clear_references`, `operation_counts`, `issues`, `identity_namespace`, and
  the `core.selection.select`/`partition` functions (use the graph methods).
- Aliases and duplicate methods: `pathologies`, `registry_pathology`,
  `finding_index`, `finding_id`, `extend_findings`, `set_linked_exam`,
  `set_registry_entry`, `add_linked_accession`, `add_registry_reference`,
  `Finding.merge_observation`, `Selection.owning`.
- `ExamAttributeObservation` and `Exam.attribute_observations`: exam fields are
  invariant across rows and were never loaded as observations.
- `PathologyDiagnosis`, an intermediate object the adapter copied field by
  field into `Pathology`. `normalize_pathology` returns a dictionary of
  supplied `Pathology` fields plus the descriptor slots.
- `docs/qualification.md`, a dated record of one local test run whose counts
  and commit hashes went stale with the next change. CI records test results.
- `load_embed` parameters `retain_raw` (validated but never used),
  `registry_rows` (an alias of `registry`) and `identity_namespace` (a label
  that changed nothing).
- The `core.provenance` module (`SourceLocator`, `BuildIssue`,
  `SourceOccurrence`, `ResolutionState`, `AvailabilityState`,
  `SourceScopeKind` and a duplicate `IssueSeverity`). The loader only ever
  produced `SourceRef`, which is now the single source-row type; each class
  validates it through `core.source.optional_source`.
  `ImagingInterpretation` drops its availability fields and its separate
  `source` constructor argument; pass `sources`.
- Unused association and attribution types that the library never produced:
  the `clinical.associations` module (`AttributionStatus`,
  `ClinicalObjectReference`, `FindingProcedureLink`, `AssociationLink`),
  `PathologyReference`, `PathologyAttributionLink`, `PathologyRecordKind` and
  `UnresolvedProcedureOccurrence`. Relationships are represented by the graph
  and unresolved records keep their source payload.

### Changed

- Relationships are stored as keys on the entities and resolved by
  `DatasetGraph` indexes. A finding stores its exam's accession, a procedure the
  keys of its findings and exams (`finding_references`, `exam_references`),
  pathology the keys of its procedures, findings and exams, and an exam its
  owner, links and registry assignments. Relationships form in any arrival
  order, collections are resolved on access, and a changed key is propagated to
  every entity that stored it.
- Adding a child to an entity without a graph registers both in a new graph.
  The standalone-tree rekey is gone; rekeying always goes through a graph.
- `graph.pop(entity)` returns the entity inside a new graph that holds what it
  contains, instead of a graph-less tree. `register` and `pop` no longer take a
  `boundary` argument.
- Assigning a key or reference field of a registered entity goes through the
  graph instead of raising `AttributeError`.
- `Exam.breast_sides` is computed on access, so it always matches finding and
  image laterality. `BreastSide` is a frozen view and `Exam.ensure_side` is
  removed.
- Partition context is reported by `graph.is_context(entity)` instead of a
  `context` attribute on copies. Copies keep the keys they stored, so
  relationships to entities outside a group stay unresolved references.
- `to_dict()` exports one entity's fields, with related entities as keys,
  instead of nesting its descendants.
- Constructors no longer accept child collections (`Patient(exams=...)`,
  `Exam(findings=..., images=..., procedures=..., pathology=...,
  registry_pathology=..., breast_sides=...)`, `Finding(procedures=...)`,
  `Procedure(pathologies=...)`, `MammogramImage(rois=...)`); use the `add_*`
  methods.
- `PathologyObservation` is a frozen value `(descriptor, source_slot,
  source_ordinal, source)`.
- `ImagingInterpretation(assessment=None, recommendation=None, sources=())` is
  a mutable value stored on its finding; it no longer takes or repeats
  `accession_number` and `finding_number`.
- Patient history observations and `HistoryTimeEstimate` are values stored
  on their `Patient` and no longer carry `patient_id`; construct them without
  it. Observations stay mutable through `update`, which re-checks fields.
  `HistoryTimeEstimate` is frozen. The history normalizers no longer take a
  `patient_id` argument.
- `MedicationHistoryObservation.category`/`medication` and
  `ProcedureHistoryObservation.category`/`procedure`/`reported_result` are
  `Code` values with EMBED meanings, replacing library-invented labels such as
  `"hormone"` or `"core_biopsy"`. A history code is decoded in its category's
  table. Category and code are now the first, required constructor fields;
  `source` and `record_id` follow the other fields. The coarse
  `ProcedureHistoryObservation.detail` grouping is removed.
- `ImageLandmark` is a frozen value `(y, x, landmark_type, confidence,
  source)` that no longer repeats its image's ID. Change one with
  `dataclasses.replace`. `ImageLandmark.owned_by`, the `image_id` and
  `provenance` fields, and `MammogramImage.with_landmark` (a shallow copy that
  shared mutable state) are removed.
- `PathologySeverity` members carry their EMBED meanings
  (`INVASIVE_BREAST_CANCER`=0 through `NON_BREAST_CANCER`=5) instead of
  `SEVERITY_0`–`SEVERITY_5`. The docstring records the inverse ordering and
  that code 5 is non-breast cancer.
- Patient attributes are recorded per exam context as
  `PatientAttributeObservation(attribute, value, accession_number,
  context_date)`. `Patient.attribute_as_of` and `Patient.attribute_history`
  choose values explicitly. `patient.sex` keeps a value only when all
  observations agree. Values that differ between exams are no longer reported
  as conflicts or discarded. `Patient.context_date` and the unused
  `select_patient_attribute_as_of` selection types are removed.
- `Pathology(...)` requires an explicit `identity` or both `patient_id` and
  `record_id`. The undocumented `**identity_parts` attachment/report-date
  fallback, which could not be reached through the constructor, is removed.
- Refresh replaces only fields whose columns the rows supply. An explicit null
  still clears a field, but a column absent from every row now leaves it
  unchanged. Previously a findings-only MagView load cleared the exam date,
  exam description and patient sex loaded earlier.
- Default column bindings now name only columns that exist in the internal
  EMBED tables. `patients.birth_year`, `images.series_instance_uid` and
  pathology `diagnosis`, `result_category` and `malignant` are unbound by
  default; bind them through `columns` if a source provides them.

### Fixed

- A prior-procedure history result of `NONE` loads as a `Code` meaning "No
  reported result" instead of None, so it stays distinct from a blank result. `NONE` means no
  result was reported; it is not a negative result.
- Pathology on MagView procedure rows is keyed by its procedure and attaches to
  it. It was keyed on the provisional pathology report date (`pdate_anon`), so
  pathology without that date became an unresolved record even when its
  procedure was fully identified. The report date is now only an attribute.
- A refresh that supplies a corrected patient ID for an exam now replaces its
  source claims. Previously claims only accumulated, so a corrected row left
  the exam permanently unowned. Merge still adds claims.
  `DatasetGraph.set_patient_claims` replaces an exam's claims directly.
- `mode="merge"` now detects values that contradict a populated value already
  in the graph. The field becomes unknown and the load reports
  `conflicting_<grain>_<field>`. Previously a later merge silently overwrote
  the earlier value, and only conflicts within one call were detected.
- A supplied null finding `side` now loads as bilateral and projects to both
  breast sides, matching the EMBED MagView convention. It previously loaded as
  unknown and the finding appeared on neither side.
- Coded values (assessment, recommendation, procedure type, pathology
  descriptors) are trimmed and uppercased before comparison, so formatting
  variants of one code no longer register as conflicting values. Procedure
  identities and descriptors now carry the normalized code.
- A negative finding `distance` (EMBED uses values such as -2 and -99 as
  undocumented exceptional codes) is no longer stored as a distance from the
  nipple. The raw code stays in `source_distance_codes` and the load reports
  `exceptional_finding_distance`. `validate` flags a negative or non-finite
  distance supplied directly.
- `ImagesInAcquisition` is loaded as `frame_count` only for DBT images; on other
  image types it is not a frame count. `validate` no longer rejects every DBT
  image with a frame count (it compared against the wrong modality value), and
  multiple frames on a non-DBT image is now a warning instead of an error.
- Image `height`, `width` and `frame_count` load as integers, matching their
  documented type; a fractional value is reported instead of stored.
- Unknown or conflicting location and depth codes are reported as finding
  `normalization_warnings` and load issues whether or not `source_keys` are
  supplied. Previously they were silently dropped without source keys.
  `FindingNormalizationEvidence` and `FindingNormalizationWarning` accept
  `source=None`.

## 0.1.0 — 2026-09-09

First tagged source release, `v0.1.0`, under the MIT license, with Python
3.9–3.13 qualification and no mandatory runtime dependencies.

### Data model

- Provide mutable patient, exam, finding, procedure, pathology, image, and ROI
  objects, with indexed graph membership and source lookups.
- Load optional EMBED tables using semantic identities, in-place refresh,
  explicit merge, and inspectable unresolved records and relationships.
- Support consumer extensions, explicit validation, live selections,
  independent partitions, and subtree movement.

### Packaging

- Distribute `embed-data-model` with the Python namespace `embed_data_model`.
- Include typed source, MIT license text, and wheel installation checks.
- Provide a Python project at the repository root with a locked development
  environment and tests for each supported Python minor version.

### Documentation

- Provide installation instructions, runnable researcher examples, and
  downstream integration guidance.
- Specify object and API contracts, development checks, and compatibility policy.
- Record local test qualification and synthetic loading measurements.
