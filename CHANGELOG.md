# Changelog

## Unreleased

### Migration (draft)

## 0.5.0 — 2026-12-10

Source release `v0.5.0`. It contains breaking changes, so the minor version
goes up:
- Image identity no longer comes from paths, and image rows without UID
  columns now load (#63, #69).
- MagView pathology is keyed by procedure (#59).
- Registry entries are split by record ID (#60).
- Features that no EMBED data populates are removed (#68).

**Rebuild every graph from source with 0.5.0.** Do not refresh or merge new
rows into a graph built by 0.4.x, and do not load 0.4.x pickles. Image keys,
pathology bundles and registry entries can all differ. The `silent` and
`item` columns mean what they do in the 0.4.0 table. No name that
embed-roi-curation imports moved, and no downstream project in this
workspace references a removed name.

### Migration

| kind | old | new | action | silent | item |
| --- | --- | --- | --- | --- | --- |
| behavior | `MammogramImage.frame_count` read only `NumberOfFrames`, which no EMBED table has, so it was None on every EMBED load and frame-range checks (including `validate`'s `roi_frame_bounds`) were skipped (D-d) | it reads `NumberOfFrames` when populated, else a DBT image's `ImagesInAcquisition`, as before 0.4.0; a DBT row with `ImagesInAcquisition` 1 (GE DBT) or a Siemens one-file-per-slice DBT keeps None and reports INFO `unknown_frame_count`; `images_in_acquisition` is unchanged | drop any local `ImagesInAcquisition` fallback and read `frame_count`; expect `roi_frame_bounds` issues for out-of-range ROI frames again | y | #61 |
| behavior | `MammogramImage.dicom_image_type` kept text as written but stored a list, tuple or array `ImageType` as its Python repr (`"['ORIGINAL', 'PRIMARY']"`) | every input format gives DICOM backslash text (`ORIGINAL\PRIMARY`); a list and text of one value no longer conflict; new `MammogramImage.image_type_values` tuple and `core.parsers.DICOM_MULTI_VALUE` / `dicom_multi_value`; the raw cell stays in `source_values` | match tokens with `image_type_values` instead of substring tests on the repr | y | #64 |
| added | an empty graph with a source graph's settings needed every constructor keyword listed by hand (`source_scope`, `primary_space`), and lost the PHI label | `DatasetGraph.empty_like()` copies the scope, primary space, PHI label, per-space column names and load counter | replace hand-built `DatasetGraph(source_scope=..., primary_space=...)` fallbacks with `graph.empty_like()` | n | #65 |
| behavior | `graph.table("images")` time per row grew with the number of source columns (about 270 µs per row at 300 columns), because `alignment` merged every raw column of the row for each of its nine reads | `SourceValues` reads (`raw`, `[column]`, `in`, `get`) merge only the requested column; per-row time is flat across widths (about 28 µs at 300 columns); results are unchanged | none | n | #53 |
| behavior | an image's secondary-space `ids[space].accession` was always None, so an image's `acc_anon` in an `orig`-primary graph was reachable only through its exam, and not at all when the exam pair was ambiguous | it holds the accession the image's own rows name in that space; rows or a merge that disagree leave it None with `conflicting_value` (`field="ids.<space>.accession"`); exam-level `ambiguous_phi_pair` is unchanged | read an image's paired accession from `image.ids[space].accession` instead of joining the source table | y | #62 |
| identity | MagView pathology without a record ID was keyed `("procedure", ProcedureIdentity, (accession, finding_number))` (D-b), one bundle per finding row of a procedure; `exam.pathology`, `exam_pathology`, `patient.pathology` and `graph.pathology` listed each procedure's result once per row, and an exam saw another exam's row of a shared procedure | keyed `("procedure", ProcedureIdentity)`: one bundle per procedure, since MagView reports pathology per procedure and repeats it on each finding row; every linked finding, exam and patient reaches it once; rows that disagree make the typed value unknown with `conflicting_value` and keep every raw value as `source_values[column].conflict.candidates` | stop deduplicating pathology per procedure; rebuild graphs and tables; join pathology to findings through `pathology_procedures` → `procedure_findings` | y | #59 |
| removed | `Pathology.finding_key`, and the `pathology_findings` rows it added for MagView pathology (0.4.1) | gone: MagView bundles name no finding; `pathology_findings` lists explicit `finding_references` only | reach a finding's MagView pathology through its procedures (`finding.pathology`, or `pathology_procedures` → `procedure_findings`) | n | #59 |
| behavior | a procedure (MagView, `procedures` or `pathology` row) with a missing or unreadable side was an unresolved record (`incomplete_procedure_identity`), so its pathology reached only `patient.unresolved_clinical_records` and no exam, finding or breast | it is a procedure with `identity.laterality` UNKNOWN (never the finding side), with its pathology linked like any other; INFO `unknown_procedure_laterality`, and WARNING `possible_duplicate_procedure` when the same patient, day and type also has a known side; `ProcedureIdentity` accepts UNKNOWN; rows missing a patient, date or type stay unresolved | stop treating a missing side as "no procedure"; read `identity.laterality` before placing a procedure on a breast | y | #59 |
| added | a finding linked to several procedures had no single severity summary | `Finding.most_severe_pathology_severity`: the lowest `PathologySeverity` among `finding.pathology`; None when none has one | replace local min-over-procedures aggregation | n | #59 |
| behavior | `BreastSide` held findings and images only, and an image without a single side was on no side | `BreastSide` adds `procedures` and `pathology` (placed by the procedure's own side; BILATERAL on both) and `possible_procedures`, `possible_pathology` and `possible_images` (UNKNOWN-side procedures, their pathology, pathology attached to the exam itself, and images without a single side, listed on both sides); `exam.breast_sides` lists a side with a procedure, and both sides whenever anything is only possible | read side pathology from `side.pathology`, and treat `side.possible_pathology` as "may have", never as absent | y | #59 |
| behavior | registry rows of one patient and `TUMOR_RECORD_NUMBER` under different `cancer_outcome_registry_id` merged into one entry, nulling date, side, histology, behavior and group as `conflicting_value` | each group is its own entry keyed `(patient_id, record_id, identity_group)`; a stored pair-keyed entry is rekeyed on a merge load; rows without a group keep the pair key alone; WARNING `ambiguous_registry_identity` names the entries; the `registry` table adds `identity_group` | handle three-part registry identities; read `identity_group` | y | #60 |
| behavior | `registry_entry` and the `space=` lookups (`patient`, `exam`, `finding`, `source_image`, `image_at_path`) returned None when several entities matched | they raise `AmbiguousLookupError` (a `LookupError`) with every match in `candidates`; None means none match; `registry_record_entries(patient_id, record_id)` lists a record's entries without raising | catch `AmbiguousLookupError` where several matches are possible | n | #60 |
| type | `CancerRegistryEntry.identity` and `Exam.registry_references` were `(str, str)` pairs | `identity` is a pair or `(patient_id, record_id, identity_group)`; new `identity_group` and `record_key`; `registry_references` holds `Tuple[str, ...]` | widen annotations | n | #60 |
| behavior | an image's SOP UID came from its `<SOP>.dcm` filename, and its patient, study and series from the last four path components; in a two-space load the secondary UIDs were parsed from a path too, so with `primary_space="orig"` the anonymized path's UIDs were labelled original | identifiers come from columns only: `source_sop_instance_uid`, `study_instance_uid` and `series_instance_uid` default to `SOPInstanceUID_anon`, `StudyInstanceUID_anon` and `SeriesInstanceUID_anon`, each paired with its original partner; a path is an alias and is never parsed; a row without an image ID or SOP value is not loaded and reports `unresolved_image_identity` naming the column | add `SOPInstanceUID_anon` (and the study and series columns) to V1c image tables, or bind `source_sop_instance_uid`; bind `patient_id` where the path supplied it | y | #63 |
| behavior | two-space images paired by path and took their secondary SOP from the paired path's filename | images pair by their SOP UID columns; the secondary path, study and series come from those columns' partners, and each role whose rows disagree is reported (`ambiguous_phi_pair`) and left unknown | none | n | #63 |
| behavior | ROI rows were matched to images by path, then by filename SOP, and an unmatched row registered a shell image from its filename | ROIs on an image row belong to that row's image; a `rois=` row names its image by image ID, SOP column or an already recorded path alias, registers an image only from an ID or SOP, and otherwise reports `unresolved_roi_identity` | give `rois=` rows an image ID or `SOPInstanceUID_anon` | y | #63 |
| removed | issue codes `source_sop_path_mismatch` and `source_patient_path_mismatch` | gone: nothing is read from a path to disagree with | stop filtering on them | n | #63 |
| behavior | the image adapter, `rois=` rows, the level router and the series check each looked images up in their own order, so a merged row whose image ID and SOP UID named different images had its accession and patient stored on one image and its laterality and view on the other, silently | every reader resolves an image row once, in one order (explicit ID, SOP UID, then a recorded path for a row with neither); identifiers naming different images give `conflicting_image_identity` (warning) and the row's facts all go to the strongest one's image; a path-only image row loads onto the image recording its path | filter on `conflicting_image_identity` to find rows with contradictory identifiers | y | #69 |
| behavior | `image_at_path` and `roi_at_source` in the primary space returned whichever image was indexed last when several recorded the path | they raise `AmbiguousLookupError` naming every holder, as the secondary-space lookups already did; the loader reports `ambiguous_image_locator` (warning) once per path | catch `AmbiguousLookupError` around `image_at_path` where paths may be shared | n | #69 |
| behavior | an image row without an image ID or SOP UID value was dropped (`unresolved_image_identity`, one error per row), so every image of a table without UID columns, such as V1c, was lost | every image row loads, keyed by an opaque hash of its whole path (`"locator"`) or of its source row (`"row"`); a path-only `rois=` row on no image registers a `"locator"` image; a missing or partly null SOP, study or series column is reported once per table (`missing_image_identity_columns`, `incomplete_image_identity`, warnings) | read `image.identity_basis` before treating `image_id` as a SOP UID; do not persist `"row"` IDs | y | #69 |
| added | nothing said how an image's `image_id` was formed | `MammogramImage.identity_basis` (`ImageIdentityBasis`: `"explicit"`, `"sop"`, `"locator"`, `"row"`; inferred when omitted) and an `identity_basis` column in the images table | none | n | #69 |
| added | a provisionally keyed image could not take a UID that arrived later | a row with an image ID or SOP UID that names a `"locator"` image by path rekeys it in place, moving its ROIs; `image_identity_upgraded` (info) maps old to new IDs | follow `image_identity_upgraded` if you stored provisional IDs | n | #69 |
| behavior | in a two-space load an image's other-space identifiers were learned only from rows with a primary SOP UID, and its other-space patient and accession only from rows with both SOP UIDs | they come from every row placed on the image, whatever its `identity_basis` | none | y | #69 |
| removed | issue code `unresolved_image_identity` | gone: image rows no longer fail for lack of an identifier | filter on `missing_image_identity_columns` and `incomplete_image_identity` instead | n | #69 |
| removed | `MammogramImage.derived_from` (constructor keyword, field and `images` table column), the `images.derived_from` binding, the exemption of derivatives from the SOP and path indexes, and the issue code `derivative_requires_image_id` | gone: every image is indexed by its SOP UID and source paths, and a derived row is keyed like any other | keep derivation in `metadata`; drop the keyword and the column | n | #68 |
| removed | `RegionOfInterest.confidence`, the `rois.confidence` binding, its `rois` table column and the `confidence_range` validation rule | gone: EMBED ROIs carry no score; confidence no longer takes part in ROI collection comparison | keep model scores in `metadata` | n | #68 |
| removed | the `rois.roi_key` column binding, which the loader never read | gone: binding it raises as an unknown semantic column; loaded ROIs are keyed by collection position as before; `RegionOfInterest.roi_key` stays | drop the override | n | #68 |
| removed | the `images.coordinate_frame_id` and `rois.coordinate_frame_id` column bindings | gone: binding them raises as unknown; loaded images and ROIs are in the stored DICOM frame (None); the entity fields stay and `realigned()` still sets them | drop the override | n | #68 |
| removed | `core.primitives.FovRotation` and `FovHorizontalFlip` | gone: nothing produced them; the raw `FieldOfViewRotation` and `FieldOfViewHorizontalFlip` cells stay in `source_values` and feed `image.alignment` | read the raw cells or `image.alignment` | n | #68 |

## 0.4.1 — 2026-12-04

Source release `v0.4.1`: one tabular fix on top of 0.4.0, plus faster key
encoding in projection. The 0.4.0 table below now gives
`registry_merge_requires_record_id` its real WARNING severity. Rebuild tables
from a 0.4.1 graph; a pickle is valid only for the version that wrote it.

### Migration

| kind | old | new | action | silent | item |
| --- | --- | --- | --- | --- | --- |
| behavior | `pathology_findings` held only explicit `finding_references`, so MagView pathology keyed `("procedure", ProcedureIdentity, (accession, finding_number))` (D-b) had no finding row and reached findings only through `pathology_procedures` → `procedure_findings`, which attaches each result to every finding of the procedure | each such bundle also has one `pathology_findings` row to the finding its key names (`Pathology.finding_key`), matching `finding.pathology`; record-keyed and procedure-only bundles and `exam_pathology` are unchanged | join pathology to findings through `pathology_findings`, plus procedure-level bundles (no `pathology_findings` row) through `procedure_findings`; a consumer that unioned both paths now sees each finding-level result through its finding row as well | y | C6 |

## 0.4.0 — 2026-12-03

Source release `v0.4.0`. This entry is the migration table for downstream
projects. **Rebuild every graph from source with 0.4.0: do not refresh or merge
new rows into a graph built by 0.3.x, and do not load 0.3.x pickles.** A pickle
is valid only for the version that wrote it. There are no deprecation aliases;
the only way to restore old behavior is to pin `v0.3.1`.

`silent` is `y` when an unmodified consumer gets different results without an
error (including an issue filter whose code no longer occurs). `item` is the
roadmap row (`reviews/ROADMAP.md`) or, for changes merged after 0.3.1 and
before the refactor, the pull-request number. 0.3.1 had no tabular
projection, so `schema` rows compare with the last pre-0.4.0 `main`. No name
that embed-roi-curation imports (root exports, `core.primitives`,
`sources.embed.columns.resolve_columns` and `DEFAULT_COLUMNS`) moved; the
`resolve_columns` return type changed (see its `signature` row).

### Migration

| kind | old | new | action | silent | item |
| --- | --- | --- | --- | --- | --- |
| identity | rows with one accession and finding number but different populated sides formed one finding `(accession, number)` with pooled descriptors | one finding per side with distinct opaque numbers; `Finding.source_finding_number` keeps the source number; `duplicate_finding_number` names the number and sides; number-only procedure and pathology references stay unresolved with `ambiguous_finding_reference` | look split findings up through `exam.findings` or side views, not the source number; filter `ambiguous_finding_reference` | y | #32 |
| schema | `findings` without the source number | `source_finding_number` appended | select columns by name | n | #32 |
| identity | one registry entry per `(patient_id, registry_id)` group, so the tumors of a group merged into one entry and one `exam_registry` row | one entry per tumor (`TUMOR_RECORD_NUMBER`; see the D-a key row); a MagView group pointer resolves to every tumor of the group, with one `exam_registry` row per tumor, including tumors loaded later | count tumors, not groups; pick a tumor by record ID rather than through the group pointer | y | #35 |
| schema | `unresolved` as first projected (#21) | appended in order: `finding_number`, `reported_laterality` and the unkeyed-registry facts `registry_id` through `her2_meaning` (#24), `raw_severity` and the finding descriptors `mass` through `implant_finding` with `_meaning` companions (#28, #30), `record_id` (#35), `descriptor_1`..`descriptor_10` with `_meaning` companions (#38); null on kinds they do not apply to | select columns by name; read unresolved pathology descriptors like `pathology` rows | n | #24–#38 |
| behavior | MagView rows with an accession but no finding number added nothing (their assessment and descriptors were dropped without an issue) | each is kept on its exam as an unkeyed assessment (`exam.unkeyed_findings`, `unresolved` rows of kind `finding`) with ERROR `missing_finding_identity`; on a full EMBED load this is the largest new source of unresolved rows and errors | expect many more `unresolved` rows and ERROR issues; filter `missing_finding_identity` if you only need keyed findings | y | #20 |
| support | Python 3.9–3.13 | Python 3.12–3.13 (`requires-python = ">=3.12"`) | run on Python 3.12 or newer | n | A1 |
| removed | `embed_data_graph.imaging.landmarks` (`ImageLandmark`, `LandmarkType`, `BreastGeometry`), `core.anatomy.ContinuousAnatomicalPosition`, `MammogramImage(landmarks=...)`, `.landmarks`, `.add_landmark()`, `.breast_geometry()`, `to_dict()['landmarks']` | none (landmark identification and localization are downstream processing; see the separate mammo-landmark-pipeline project) | keep landmarks in `image.metadata` or a downstream package | n | B1 |
| behavior | four date parsers (validation and history anchors ISO-only; projection ISO + `MM/DD/YYYY`, with Python-version-dependent `fromisoformat` extensions) | one grammar everywhere: ISO with optional time/offset, `YYYYMMDD` text or integer, `MM/DD/YYYY` (`core.dates`) | expect US and `YYYYMMDD` dates to anchor history, attribute contexts and body measurements and to pass `validate` (no `date_format`); ISO-week and other extended text is no longer a date in projection; `history_as_of`/`attribute_as_of`/`attribute_resolution` also accept date text | y | B2 |
| behavior | an unparseable populated patient/exam/finding value (for example a non-numeric age) became unknown silently | it still becomes unknown, and one WARNING `value_parse` issue per field and entity names `grain`, `identity`, `field` and `value` | none; filter `value_parse` to audit inputs | n | B3 |
| identity | `ProcedureIdentity.performed_date` was the date's text form, so `datetime(2020, 1, 5)` ("2020-01-05 00:00:00"), `20200105` and `2020-01-05` made three procedures | the reported day as ISO `YYYY-MM-DD` ("2020-01-05"); unparseable text keeps its stripped form and emits `value_parse` | rebuild graphs from source; do not refresh or merge into graphs built by ≤0.3.1; procedure and pathology `("procedure", …)` keys and `entity_key` values change for non-ISO inputs | y | B4 |
| behavior | procedure, pathology and registry values were compared as raw cells, so `1` and `"1"` conflicted (pathology became `ambiguous_pathology_identity`, fields became unknown with `conflicting_clinical_values`) | compared after normalization (`1`, `1.0`, `"1"`, `"1.0"` are equal); the first supplied value is kept | expect previously unresolved pathology and nulled fields to resolve | y | B5 |
| behavior | rows with a sentinel accession (`999`) in image, patient, history and body-measurement tables were diverted to `invalid_accession_records` (an image never loaded) | they load without an exam link; one INFO `invalid_accession_context` per table counts them; exams, findings, procedures, pathology and MagView still divert | expect more images and history rows; filter on `accession_number is None` if needed | y | B6 |
| behavior | under `parents="existing"`, each sentinel row outside the subset raised one ERROR `rows_outside_graph` | counted in the table's single INFO `rows_outside_graph` | none | n | B6 |
| behavior | `validate(graph)` inspected nothing and returned `valid=True` | it inspects every registered entity of every kind, in kind and registration order | expect real issues and `valid=False` where entities are invalid | y | B7 |
| behavior | `to_dict()` could contain `date`, `datetime`, `Timestamp`, NaN/`NaT` and NumPy scalars, so `json.dumps` failed | dates and datetimes are ISO text, missing scalars are None, NumPy scalars are Python scalars | parse ISO text if you relied on date objects in `to_dict()` | y | B8 |
| behavior | a path, text or single mapping passed as a table gave one ERROR `row_not_mapping` issue and loaded nothing; `graph.procedure(tuple)` returned None | `TypeError` for both, and a 4-tuple is converted to `ProcedureIdentity` | pass rows or a DataFrame; wrap a single row in a list | n | B11 |
| behavior | ROIs built from image rows took `source_path` from the `rois` binding even when `columns={"images": {"source_path": ...}}` remapped it (original-space images got anonymized ROI paths) | they use the image's binding | drop any `rois.source_path` override added to work around this | y | B12 |
| removed | `normalize_magview_location(clock_code=...)` and its `unknown_clock_code` warning | none; the clock hour is read from `location_code`, as EMBED writes it | pass clock hours in `location_code` | n | B13 |
| behavior | `graph.attach(patient, exam)` set an explicit owner without a claim, `patient.add_exam` set the owner even on a contested exam, and `detach` left the claim behind | both add the patient's claim and reconcile (a contested exam stays unowned); `detach` removes the claim and reconciles; a key collision during `update`/`rekey` names the entity you changed | use `graph.assign_patient` to choose an owner explicitly | y | B14 |
| removed | `graph.claim_patient(exam, ids)` | `graph.set_patient_claims(exam, {*exam.asserted_patient_ids, *ids})` | replace the call | n | B15 |
| key | `unresolved.record_key` / `unresolved_values.record_key` were the full canonical encoding of the record (averaging ~5 KB per row at scale) | `<32 hex sha256>:<occurrence>`, e.g. `21a89f95bf12718b3166e5a0ef857708:0`; `issues.entity_key` for issues about unresolved records uses the same value, so their `issue_key` values change too | rebuild any cache keyed by these values; joins between the three tables are unchanged | y | B16 |
| key | procedure `entity_key` encoded `performed_date` as the cell's text, so a datetime cell gave `["str","2020-01-05 00:00:00"]` | the reported day, e.g. `["ProcedureIdentity",[["patient_id",["str","P1"]],["performed_date",["str","2020-01-05"]],["procedure_type",["code","B"]],["laterality",["Laterality",["str","L"]]]]]`; pathology keys without a record ID gain the finding part (D-b) and registry keys become `(patient_id, record_id)` (D-a), so their `entity_key`, link-table `source_key`/`target_key` and `issues.entity_key` values change too | rebuild; never join `entity_key` values across versions | y | B4, C6 |
| behavior | `entity.update(name=...)` / `graph.update(entity, name=...)` with a name the entity did not have silently added an attribute | `ValueError` naming the unknown field; `allow_new=True` (keyword-only) adds consumer attributes | pass `allow_new=True` where new attributes are intended | n | B17 |
| removed | `RegionOfInterest.resize()`, `.realign()`, `.intersection_area()`, `.iou()`, `.containment_ratio()`, `.center_distance()` | none (coordinate transforms and ROI comparison are downstream processing; flips/transposes: mammo-aligner `realign_box`) | scale/offset: multiply and add on `roi.coordinates` (half-open stops); matching: compute overlap in the consumer | n | B18 |
| rename | `RegionOfInterest.y_max` / `.x_max` (exclusive stops despite the name) | `RegionOfInterest.y_stop` / `.x_stop` (same values), plus `roi.box` (a `Box`) | rename; never treat the old values as inclusive maxima | n | B19 |
| rename | `RegionOfInterest.from_embed_coordinates(coords, **metadata)` (forwarded constructor keywords) | `**options` | none for keyword callers | n | B19 |
| added | none (each consumer converted half-open boxes back to inclusive pixels itself) | `embed_box(coordinates, height, width)`, the embed-roi-curation covering rule | replace local inclusive-box conversions | n | B20 |
| signature | `Finding(accession_number, laterality, finding_number, ...)` | `Finding(accession_number, finding_number, *, laterality, ...)`; every later parameter keyword-only | `Finding(a, side, n)` → `Finding(a, n, laterality=side)`; positional calls now raise TypeError | n | B21 |
| signature | `Patient(patient_id, sex, birth_year, ...)` positional | `Patient(patient_id, *, sex=..., ...)` | pass everything after `patient_id` by keyword | n | B21 |
| behavior | `source=` on Patient, Exam and Finding accepted any object | a `SourceRef` or None, else TypeError (as on every other entity) | pass `SourceRef` values | n | B21 |
| behavior | `MammogramImage`/`RegionOfInterest` kept surrounding whitespace in `image_id`/`roi_key` | stripped, like patient, accession and finding keys | none unless keys relied on padding | y | B21 |
| move | `embed_data_graph.clinical.pathology.UnkeyedRegistryEntry` / `.UnresolvedClinicalRecord` | `embed_data_graph.clinical.incomplete` (beside `UnkeyedFinding` and `InvalidAccessionRecord`); root exports unchanged | import from `embed_data_graph` | n | B22 |
| added | `code == "S"` (always False) or `code.code == "S"` | `Code.matches(*codes)` (case-insensitive; comma-separated text as token sets) | optional | n | B23 |
| typing | `ProcedureIdentity(procedure_type: Code, laterality: Laterality)` while runtime accepted text | constructor accepts `Code \| str` and `Laterality \| str`; attributes stay `Code` and `Laterality` | none | y | B23 |
| typing | `RegionOfInterest.frame_provenance: Optional[str]` | `Optional[Literal["source_supplied", "source_derived"]]` (`imaging.rois.FrameProvenance`); not checked at runtime | type checkers flag other strings | y | B23 |
| added | unpack `pathology.identity` (`(patient_id, record_id)` or `("procedure", ProcedureIdentity)`) | read-only `Pathology.patient_id`, `.record_id`, `.procedure_identity` | optional | n | B23 |
| added | `graph.parents(entity, kind)` | `Finding.patient`; `Procedure.exams`/`.patient`; `Pathology.procedures`/`.findings`/`.exams`/`.patient`; `CancerRegistryEntry.patient`; `MammogramImage.patient`; `RegionOfInterest.exam`/`.patient` | optional | n | B23 |
| typing | `MammogramImage.exam` and `RegionOfInterest.image` typed `Optional[Any]`; `Finding(laterality: Laterality)` | `Optional[Exam]`, `Optional[MammogramImage]`; `laterality: Laterality \| str` | none | y | B23 |
| typing | `records`/`table`/`table_schema(name: str)` on graphs and selections | `name: TableName` (a `Literal` of the 20 names) plus `core.tabular.TABLE_NAMES`; unknown names list the valid ones | annotate dynamic names as `TableName` | y | B24 |
| behavior | `graph.get(kind, key)` raised `KeyError` for an unknown kind and accepted any `str` statically | `kind: Level`; an unknown kind raises `ValueError` listing the eight kinds | catch `ValueError`; annotate dynamic kinds as `Level` | n | B24 |
| behavior | unknown selection/partition levels, `columns=` tables or semantic names, and `source_keys=` tables named only the bad value | the `ValueError` also lists the valid choices | none (match on the exception type, not the message) | y | B24 |
| added | one `graph.table(name)` call per table, or `graph.tables()` for all 20 | `graph.tables(names)` / `selection.tables(names)` builds the named tables from one traversal | replace per-table loops | n | B24 |
| added | pandas installed separately; a bare `ModuleNotFoundError` from `table`/`tables` | `embed-data-graph[pandas]` extra (`pandas>=2.0`); the `ImportError` names it and `records` | depend on the extra if you use DataFrames | n | B24 |
| added | no per-table counts on `LoadReport` | `LoadReport.counts: Mapping[str, TableCounts]` (`rows`, `outside_graph`) for each table passed; `TableCounts` root-exported | optional | n | B24 |
| behavior | default reprs (`<Exam object at 0x…>`; `LoadReport` printed every issue; `Code` printed all fields) | entities print their key fields, `DatasetGraph` per-kind counts, `Selection` level and size, `LoadReport` severity and row counts, `Code('B', 'Biopsy')` | none unless code parsed reprs | y | B24 |
| behavior | missing/incomplete identity issues (`missing_<grain>_identity`, `missing_finding_identity`, `incomplete_{procedure,pathology,registry,medication_history,procedure_history}_identity`) named no columns | `context["missing_fields"]` (semantic) and `context["columns"]` (bound physical column, None when unbound), also in the message; issue keys change accordingly | none unless issue keys or messages were stored | y | B24 |
| removed | `sources.embed.magview`, `sources.embed.histories`, `sources.embed.procedures_pathology` modules; `core.graph.ensure_graph`; `sources.embed.clinical.load_clinical`; `sources.embed.imaging.load_imaging` | private (`_magview`, `_histories`, `_procedures_pathology`, `_ensure_graph`, `_load_clinical`, `_load_imaging`) | load through `load_embed`; attach through entity `add_*` methods or `graph.attach` | n | B25 |
| added | `embed_data_graph.core.selection.Selection`, `embed_data_graph.core.source.IssueSeverity` | root exports `Selection`, `IssueSeverity`; the supported surface is the table in docs/api.md | import from `embed_data_graph` | n | B25 |
| added | none | `entity.source_values` (`SourceValues` of `SourceValue`, with `Provenance` and `Conflict`; root-exported) and `core.source_store`; empty until the C6 loader writes it | none | n | C1 |
| added | none | `core.parsers` (`Parser`, `ParseError`, scalar parsers, `enum_parser`, `vocabulary_parser`, plausibility ranges) as a supported specialist module | none | n | C3 |
| behavior | `validate` applied the age/year/month/hour/birth-year ranges to any object with an attribute of that name | only to the class that declares it (`HistoryTimeEstimate`, `Exam`, `Patient`, `ClockFacePosition`, and their subclasses) | none unless a consumer type relied on the name match | y | C3 |
| rename | `conflicting_<grain>_<field>` (for example `conflicting_exam_density`) and `conflicting_clinical_values` | `conflicting_value`, with `context["grain"]`, `["field"]` (`descriptor_<n>` for pathology slots), `["identity"]`, `["values"]` in first-seen order, and `["reason"] == "merge"` for merge conflicts | filter on `code == "conflicting_value"` plus `grain`/`field`; ELP updates its constant | y | C5 |
| added | issue codes undocumented; the entity an issue concerns was inferred by parsing its code and context | `sources.embed.issue_codes` (`ISSUE_SEVERITY`, `IssueCode`) with a table in docs/api.md; `Issue.subject` `(kind, key)` set by the loader and included in `Issue.to_dict()` | none; `issues` table `kind`/`entity_key` are unchanged | n | C5 |
| rename | `conflicting_image_values` (ERROR, no values in context) | `conflicting_value` (WARNING) with `grain="image"`, `field`, `values` | filter on `conflicting_value` | y | C5 |
| added | none (each consumer kept its own column-to-object assumptions) | `embed_data_graph.sources.embed.specs` (`TableSpec`, `ColumnRule`, `TABLE_SPECS`, `LEVEL_KEY_ROLES` and the `EmbedTable`/`ColumnLevel`/`ColumnRole`/`Space` types): the level, key columns, role and identity space declared for each input table's columns | optional; read `TABLE_SPECS[table].level_of(column)` | n | C2 |
| signature | `sources.embed.columns.resolve_columns(overrides)` returned mutable `{table: {field: column}}` dicts | `resolve_columns(columns=None, *, levels=None)` returns `{table: ResolvedTable}`; each `ResolvedTable` is a read-only `{field: column}` mapping with `.spec` and `.level_of(column)`; `levels=` overrides spec levels for that call only | reading `resolved[table][field]` is unchanged; instead of mutating a resolved map, pass a partial override such as `columns={"pathology": {"record_id": "report_id"}}` (item assignment now raises TypeError) | n | C2 |
| behavior | a reversed `columns=` map (`{"empi_anon": "patient_id"}`) raised "Unknown … semantic column(s)" | the `ValueError` says the map looks reversed and shows the corrected entry | none (match on the exception type) | y | C2 |
| added | one identity space per graph, whatever `columns=` pointed at; original and anonymized loads made two disconnected copies of each patient, exam and image | `DatasetGraph(primary_space="anon"\|"orig")`, `graph.primary_space`, `graph.contains_phi`, `entity.ids[space]` (`core.identity.SpaceIds`) and `space=` on `patient`/`exam`/`finding`/`source_image`/`image_at_path`; secondary identifiers are indexed per space and a value shared by several entities finds none | optional; key by original IDs with `into=DatasetGraph(primary_space="orig")` instead of remapping `columns=` | n | C4 |
| added | none | `load_embed(spaces=, table_versions=, phi_pairs=)` and `sources.embed.spaces` (`classify_columns`, `TableSpaces`, `PHI_EXCEPTIONS`, `TableVersion`); pairs are learned only where both values are populated, one-space rows resolve through learned pairs, dates never translate | pass `spaces=("anon", "orig")` to read original columns; declare image table versions | n | C4 |
| behavior | a table holding only original identifiers (`empi`, `accession`, `orig_dicom_path` and no `*_anon`) loaded nothing useful through the default bindings | `ValueError` unless `spaces` includes `"orig"`; columns bound explicitly through `columns=` are not counted as evidence | pass `spaces=("anon", "orig")`, or `into=DatasetGraph(primary_space="orig")` | n | C4 |
| behavior | an identity field could be bound to any column | binding `patient_id` or `accession` to a site MRN (`cmrn`, `ejcmrn`, `euhmrn`) raises `ValueError`; MRNs are original-space patient attributes | bind `empi`/`PatientID` instead | n | C4 |
| behavior | only a `cohortN/patient/study/series/SOP.dcm` path supplied an image's patient, study and series | the last four components of any path below its root do, whatever directories precede them (EMBED has no `cohortN` parent; 3D paths add a level); a non-EMBED path of four or more components now yields these facts too, and a disagreeing bound patient gives `source_patient_path_mismatch` | none for EMBED paths; expect study/series UIDs and patient claims on real EMBED images that had none | y | C4 |
| added | none | issue codes `undetermined_table_version`, `table_version_mismatch`, `ambiguous_phi_pair` (WARNING) and `missing_primary_identity` (ERROR); a pairing that meets several partners in either direction (one original image accession with several `acc_anon`, or the reverse) gives `ambiguous_phi_pair` naming both spaces and is left unresolved; a merge contradicting a stored cross-space identifier gives `conflicting_value` with `field="ids.<space>.<role>"` | add to issue filters | n | C4 |
| added | table parameters typed with the private `core.tables._TableInput`; `core.tables` (`iter_records`, `TableRecord`) importable | root-exported `TableInput` (row mappings or a DataFrame); row normalization is internal (`sources.embed._rows`) and no longer copies the DataFrame index | annotate table variables as `TableInput`; do not import `core.tables` | n | C6 |
| behavior | a CSV header row repeated inside the data (every cell equal to its column name) loaded as an image, exam or patient keyed by a column name, such as image `anon_dicom_path` | skipped, with one INFO `repeated_header_rows` per table (`rows`, `ordinals`); still counted in `TableCounts.rows` | none | n | C6 |
| identity | registry entries keyed `(patient_id, registry_id)`, or `(patient_id, registry_id, record_id)` when `TUMOR_RECORD_NUMBER` was present; a row without `cancer_outcome_registry_id` was unkeyed | keyed `(patient_id, record_id)` (`empi_anon`, `TUMOR_RECORD_NUMBER`, D-a); `registry_id` is a nullable attribute; a row without a tumor record ID is unkeyed (its group ID stays in `payload["registry_id"]`) | rebuild graphs; registry `entity_key`, `exam_registry.target_key` and `issues.entity_key` for registry issues change; key lookups by tumor | n | C6 |
| signature | `CancerRegistryEntry(patient_id, registry_id, payload, metadata, source, record_id=None)`; `graph.registry_entry(patient_id, registry_id, record_id=None)` | `CancerRegistryEntry(patient_id, record_id, payload, metadata, source, *, registry_id=None)` with `.group`; `graph.registry_entry(patient_id, record_id)` and `graph.registry_group(patient_id, registry_id)` | pass the tumor record ID second; look groups up with `registry_group` | n | C6 |
| signature | `Exam.registry_references` held group pairs `(patient_id, registry_id)` and exact triples; `set_registry_assignments` took either | `Exam.registry_group_references` holds MagView group pointers `(patient_id, registry_id)` (set by `set_registry_assignments`); `Exam.registry_references` holds exact entry keys `(patient_id, record_id)` | read MagView pointers from `registry_group_references` | n | C6 |
| behavior | `columns={"registry": {"record_id": None}}` kept the two-part key; `registry_id` was required | `record_id` is required and `registry_id` optional | bind `record_id` to the per-tumor column | n | C6 |
| schema | `registry` columns `patient_id registry_id … record_id` (record_id appended) | `patient_id record_id registry_id …`; `unresolved.registry_id` carries an unkeyed row's group ID | select columns by name | y | C6 |
| rename | `registry_merge_requires_registry_id` | `registry_merge_requires_record_id` | update issue filters | y | C6 |
| identity | MagView pathology without a record ID keyed `("procedure", ProcedureIdentity)`, one bundle per procedure shared by its findings | `("procedure", ProcedureIdentity, (accession, finding_number))`, one bundle per procedure × finding (D-b); a row without a finding keeps the procedure-only key | expect more pathology bundles; read `bundle.finding_key` instead of unpacking | y | C6 |
| removed | rows of one procedure that disagreed on a descriptor slot or severity became unresolved with `ambiguous_pathology_identity` | one bundle per key; each disagreeing value becomes unknown with `conflicting_value` (K1) | filter `conflicting_value` instead of `ambiguous_pathology_identity` | n | C6 |
| behavior | `finding.pathology` included every bundle of its procedures | only a procedure's bundles keyed to no finding or to this finding's source number | none; use `procedure.pathology` for all of a procedure's bundles | y | C6 |
| added | none | `Pathology.finding_key` | optional | n | C6 |
| added | `entity.source_values` was always empty after a load; `TableSpec` levels were declarations only | the level router stores every source column raw on the entity of its spec level, with space and `Provenance(table, release, source_scope, load)`; rows reaching one entity keep differing values as a `Conflict` | read raw columns through `entity.source_values`; expect higher retained memory per entity | n | C6 |
| added | none | `DatasetGraph.without_space(space)` returns a deep copy without that secondary space's `ids`, indexes, source values, row-snapshot columns and issues about it; `contains_phi` is then False unless keys came from original columns | optional; share `graph.without_space("orig")` instead of hand-dropping columns | n | C11 |
| added | `SourceValues.to_dict()` exported every stored column | `to_dict(spaces=None)` includes identifier columns of the primary space plus `anon` by default; pass `spaces=("anon", "orig")` for original ones (non-identifier columns always included) | pass `spaces=` to export original raw columns | n | C11 |
| schema | `repr(DatasetGraph)` ended with `source_scope=...` | it also shows `primary_space=...` and `contains_phi=...` | none unless code parsed the repr | y | C11 |
| added | none | `load_embed(levels=, release=)`: per-load column moves (forwarded to `resolve_columns(levels=)`) and a provenance release label | optional | n | C6 |
| added | none | INFO `default_level_columns` once per load listing MagView columns its spec does not map | filter INFO issues if unwanted | n | C6 |
| added | an exam claimed by two patients, or an image series spanning two, raised no issue | ERROR `exam_patient_conflict` (subject the exam) and `series_patient_conflict` (no subject) (K17) | review these exams; assign an owner with `graph.assign_patient` | n | C6 |
| behavior | exam patient claims were kept per table, so a later load of the same table moved the exam to a new patient | claims are kept per table and `release=`; a different release keeps both claims and leaves the exam unowned instead of re-parenting it | none for loads without `release=` | y | C6 |
| added | the loader wrote `Exam._unkeyed_findings`, `Patient._invalid_accessions` and `Patient._set_unresolved_clinical` directly | `Exam.replace_unkeyed_findings`, `Patient.replace_invalid_accession_records`, `Patient.replace_unresolved_clinical_records`; one graph-owned writer keeps `unresolved_records` entries in one shape (LOAD-8, MODEL-3) | use the replace methods instead of private state | n | C6 |
| schema | clinical `unresolved_records` entries had `payload`, `attachment`, `reason`, `record` | they also have `kind`, like every other entry | none | y | C6 |
| behavior | MagView location warnings, `duplicate_finding_number` and image row issues had `Issue.subject` None | subjects name the finding, the exam and the image (`("image", image_id)` once an ID or SOP is known) | filter by `issue.subject`; projections now give these issues `kind`/`entity_key` | y | C6 |
| import | no runtime dependencies | `mammo-aligner @ git+https://github.com/beatrice-b-m/mammo-aligner.git@v0.4.0`, installed with the package | none for git installs; offline or `--no-deps` installs must provide it | n | C10 |
| added | none (consumers inferred orientation and flipped boxes themselves) | `MammogramImage.alignment` (a mammo-aligner `Alignment` from Patient Orientation, then FOV, then IOP; None for MR), `image.realigned(pixels=None, target=None)` returning `RealignedImage` (`pixels`, `rois`, `shape`, `pixel_spacing`, `alignment`, `transform`, `coordinate_frame_id`), `roi.realigned(target=None)`, and `AlignmentUnknownError` (a `ValueError`, raised only by `realigned()`, naming missing inputs); realigned copies carry `coordinate_frame_id = "alignment:<chest_wall>,<superior>"` | replace local orientation inference and box flips; unknown alignment is expected for GE Pristina v1 DBT, Fuji and Siemens DBT slices | n | C10 |
| added | none | `out_of_bounds="clip"\|"raise"` (keyword-only, default `"clip"`) on `image.realigned()` and `roi.realigned()`; clip clamps the copy's box to the image (a box wholly outside becomes zero-area on the nearest edge) and lists it in `RealignedImage.clipped_rois`; `RegionOfInterest.in_bounds` (None without an image shape); stored ROI coordinates never change | pass `out_of_bounds="raise"` to reject boxes outside the image; check `clipped_rois` or `in_bounds` to see what was clamped | n | C10 |
| schema | `images` ended at `source_view_position` | appended in order: `alignment_chest_wall`, `alignment_superior` (C10); `images_in_acquisition`, `pixel_spacing_row`, `pixel_spacing_column`, `imager_pixel_spacing_row`, `imager_pixel_spacing_column`, `breast_implant_present`, `bits_stored`, `series_number`, `instance_number`, `body_part_thickness`, `compression_force`, `slice_thickness`, `spacing_between_slices` (C8); `dicom_image_type`, `dbt_form`, `view_modification`, `recovered_laterality`, `recovered_view_position` (C9; enum values as strings, `dbt_form` null for non-DBT images; alignment null for MR) | select columns by name; drop any recomputation of `dbt_form`, `view_modification` or `recovered_*` from the DataFrame | n | C8, C9, C10 |
| behavior | a vocabulary code written as decimal text (`tissueden` `"3.0"`, `calcnumber` `"-5.0"`) decoded as an unknown code that conflicted with `3`; procedure type and pathology descriptors read float codes as `"1.0"` | `core.parsers.source_code` reads whole numbers and their `.0` text as integer text for decoding and comparison (`vocabulary_parser`); `YYYYMMDD.0` text is a date | expect these codes to gain meanings and their conflicts to disappear | y | C7 |
| behavior | registry code properties (`source_laterality`, `histology`, `behavior`, receptors, stages, `vital_status`) kept decimal text as written (`"1.0"`) | whole-number text reads as integer text (`"1"`), as float cells already did | none | y | C7 |
| added | exam and image attributes were read from rows by the adapters | `sources.embed.views` (`View`, `VIEWS`): each exam and image attribute is parsed, after routing, from the raw value its field's column stored in `source_values`; spellings of one value agree through `Parser.compare`; `core.parsers` gains `CLINICAL_DAY_TEXT`, `LIFE_EVENT_AGE`, `lenient_enum_parser` and `Parser.not_reported` | none; read the parser of an attribute from `VIEWS` | n | C7 |
| behavior | `exam_date` kept the source text (`"2020-01-02 00:00:00"` from a datetime64 cell, `"20200102"`, `"03/04/2020"`), so parquet and CSV reads conflicted, and unreadable text loaded and was flagged later by `validate`/projection (`date_format`, `invalid_date`) | the reported day as ISO `YYYY-MM-DD` text (`CLINICAL_DAY`); unreadable text loads as None with `value_parse` | compare `exam_date` as ISO text; read the source text from `exam.source_values` | y | C7 |
| rename | `image_numeric_parse` and `image_flag_parse` (ERROR, context `field`, `value`) | `value_parse` (WARNING) with `grain="image"`, `identity`, `field`, `column`, `parser`, `value` | filter `value_parse` with `context["grain"] == "image"` | y | C7 |
| behavior | `value_parse` and `conflicting_value` for exam fields compared decoded values without normalization and were emitted with the exam rows | candidates compare through each parser (`2` and `"2.0"` agree; dates by day) and the issues are emitted after routing, with `column` and `parser` in `value_parse` context | none | y | C7 |
| behavior | a menarche or menopause age of 0 loaded as age 0; `pregnancyage_anon` was not bound | a life-event age of 0 is not reported and records None (`LIFE_EVENT_AGE`, K7; the 0 stays in `source_values`); `pregnancy_age <- pregnancyage_anon` is a new intake attribute observation; `live_births` 0 stays a real 0; `Unknown` and `Not Recorded` stay distinct values | drop local zero-age filters | y | C7 |
| rename | `body_measurement_numeric_parse` (context `patient_id`, `measure`, `value`) | `value_parse` with `grain="body_measurement"`, `identity`, `field` (the measure), `parser`, `value` | filter `value_parse` | y | C7 |
| rename | `invalid_finding_distance` (context `identity`, `value`), `unrecognized_history_flag` and `invalid_history_time_component` (context `field`, `value`) | `value_parse` with `grain` (`finding` or `history`), `field`, `value` and `parser` (`number`, `history_flag`); the finding one keeps its subject and `identity` | filter `value_parse` by `grain`/`field` | y | C7 |
| behavior | `Pathology.report_documented_date` kept the source text and `CancerRegistryEntry.diagnosis_date` cut the text to ten characters (`"20200109"` stayed `"20200109"`) | both are the reported day as ISO `YYYY-MM-DD` through the clinical grammar; unreadable report-date text is kept stripped, and an unreadable diagnosis date reads as None (the payload keeps it) | none | y | C7 |
| removed | `Finding.normalization_evidence` / `Finding.normalization_warnings` (constructor parameters, attributes, `to_dict()` keys and `values` leaves) and `clinical.findings.FindingNormalizationEvidence` / `FindingNormalizationWarning` | none; MagView location, depth and laterality warnings are only load issues (subject the finding, MODEL-10), whose context now names `field` and the raw `value`; the raw codes stay in `source_location_codes`/`source_depth_codes` and `source_values` | read warnings from `report.issues` or `graph.load_issues` filtered by `issue.subject == ("finding", finding.key)` | n | C7 |
| behavior | MagView `depth` digits 1–9 raised `unknown_depth_code` | they are the catalog's grid codes (1A–3C, S4-008): no warning and no depth third | none | y | C7 |
| added | a finding with source number 0 loaded without comment | it still loads, with WARNING `unexpected_finding_number` (subject the finding; `field="finding_number"`, `value="0"`) | filter these findings if you treat `numfind` 0 as invalid | n | C7 |
| behavior | raw source values compared with `==`, so loading image releases together (or one table read with two dtypes) marked `2153` vs `"2153.0"`, v1b vs v1c `ContentTime` precision and list vs tuple ROI text as a `Conflict` on almost every image | `core.source_store.raw_values_agree` treats these spellings as one value (numbers and numeric text without leading zeros, list/tuple containers, `ContentTime` by whole seconds); `SourceValues(same=None)` uses it by default | none; pass `same=` to `SourceValues` for strict equality | y | C7 |
| behavior | `MammogramImage.frame_count` read `ImagesInAcquisition` and was kept only for DBT images (1 for GE DBT, the slice count for Siemens slices) | it reads DICOM `NumberOfFrames` for every image and is None when that column is absent, which is true of every EMBED table today; `ImagesInAcquisition` loads as `images_in_acquisition` (D-d) | read `images_in_acquisition` where you used `frame_count` as Hologic v1 DBT slice counts; bind `columns={"images": {"frame_count": ...}}` only to a real frame count | y | C8 |
| added | DICOM spacing, implant, counter and compression columns stayed raw in `source_values` | `MammogramImage.pixel_spacing` / `.imager_pixel_spacing` (`(row, column)` mm from tuple text with either quote style, list or backslash text, or a sequence), `.breast_implant_present` (`YES`/`NO`; missing is None, never False), `.bits_stored`, `.series_number`, `.instance_number` (whole numbers), `.body_part_thickness`, `.compression_force`, `.slice_thickness`, `.spacing_between_slices` (numbers) and `.images_in_acquisition`, with `to_dict()` keys and `values` leaves; unreadable values are `value_parse`; `core.parsers` gains `PIXEL_SPACING`, `pixel_spacing` and `YES_NO` | none | n | C8 |
| behavior | `RealignedImage.pixel_spacing` was always None | the image's `pixel_spacing`, else `imager_pixel_spacing`, in the target frame | none | y | C8 |
| added | MagView `loc` stayed raw | `Pathology.biopsy_location`, a `Code` from the new delimited `sources.embed.vocabulary.BREAST_LOCATION` (tokens kept, unlisted tokens in `unknown`); a row with only `loc` still creates no pathology | none | n | C8 |
| schema | `pathology` ended at its last descriptor column | `biopsy_location`, `biopsy_location_meaning` appended last | select columns by name | n | C8 |
| behavior | procedure-history `GYNECOLOGICAL_PROCEDURE` code `OS` meant "Ovaries removed" | "Both ovaries removed (bilateral oophorectomy)", the catalog's current wording (`sources.embed.vocabulary` regenerated) | match on the code `OS`, not its meaning text | y | D2 |
| behavior | an unreadable pathology report date, registry diagnosis date or unresolved-record date loaded as text and was flagged only when projected (`invalid_date`); `Pathology.report_documented_date` kept the stripped text | checked at load with WARNING `value_parse` (`parser="clinical_day"`) on the pathology, the registry entry (the patient for an unkeyed entry) or the unresolved record's `unresolved` row; `report_documented_date` is None and the text stays in `source_values` | filter `value_parse` instead of `invalid_date` | y | C9 |
| removed | the `issues` table added projection-time `missing_date` and `invalid_date` rows, recomputed on every projection | none; `issues` projects `graph.load_issues` only, a missing date is not an issue, and a readable day outside 1678–2262 projects as null without an issue | read unreadable dates from `value_parse`; test for null date columns directly | y | C9 |
| schema | grain-table columns were hand-listed by name (`_FIELDS`), with types from name sets | generated from the typed views (`sources.embed.views.VIEWS`; type and shape from each parser) plus declared structural, view-derived and adapter-typed columns; every existing column keeps its name, position and type, and a view without a column is appended to its table | none | n | C9 |
| schema | none (consumers joined pathology → procedure → finding → exam themselves) | the resolved link table `exam_pathology` (`source_key` exam, `target_key` pathology), equal to `exam.pathology`; `TableName`/`TABLE_NAMES` gain it after `pathology_exams`, so `tables()` returns 21 tables | replace the manual join (ELP `pathology_events.py:158-183`); code that assumed 20 tables or positional `TABLE_NAMES` indexes after `pathology_exams` must shift | y | C9 |
| added | unparsed source columns were not projectable | `records`/`table`/`tables(..., source_columns=True \| [names], spaces=None)` append raw `src.<column>` columns to grain tables (conflicts as the JSON text `{"conflict": [...]}`); not part of `table_schema`; no long `source_values` table | none | n | C9 |
| added | `to_dict()` exported typed fields only | `entity.to_dict(source=True, spaces=None)` and `graph.to_dict(source=True)` add `"source_values"` (`SourceValues.to_dict` form); the default is unchanged | none | n | C9 |
| added | `docs/tabular.md` hand-listed every column | `docs/columns.md`, generated by `python -m tools.generate_column_reference` from the schemas, with each grain column's origin (view parser and default source column, structural, derived, adapter) | read column lists there | n | C9 |
| issue code | `conflicting_<grain>_<field>` (WARNING), e.g. `conflicting_exam_density` | `conflicting_value` (WARNING) | filter on `conflicting_value` with `context["grain"]`/`["field"]` | y | C5 |
| issue code | `conflicting_clinical_values` (WARNING) | `conflicting_value` (WARNING) | as above | y | C5 |
| issue code | `conflicting_image_values` (ERROR) | `conflicting_value` (WARNING), `grain="image"` | as above | y | C5 |
| issue code | `ambiguous_pathology_identity` (ERROR) | none; disagreeing values become unknown with `conflicting_value` (WARNING) | filter `conflicting_value` with `grain="pathology"` | y | C6 |
| issue code | `image_numeric_parse` (ERROR); `image_flag_parse`, `body_measurement_numeric_parse` (unreleased) | `value_parse` (WARNING) | filter `value_parse` by `context["grain"]` | y | C7 |
| issue code | `invalid_finding_distance`, `invalid_history_time_component`, `unrecognized_history_flag` (WARNING) | `value_parse` (WARNING) | as above | y | C7 |
| issue code | `unknown_clock_code` (WARNING) | none | remove from filters | y | B13 |
| issue code | `registry_merge_requires_registry_id` (WARNING; unreleased) | `registry_merge_requires_record_id` (WARNING) | update filters | y | C6 |
| issue code | `missing_date`, `invalid_date` rows added to the `issues` table at projection | none; unreadable dates are `value_parse` at load | filter `value_parse` with `parser="clinical_day"` | y | C9 |
| issue code | every other 0.3.1 load code | same code and severity | none | n | C5 |
| issue code | none | ERROR: `invalid_accession`, `missing_body_measurement_identity`, `missing_cancer_history_identity`, `duplicate_finding_number`, `unkeyed_merge_requires_identity`, `exam_patient_conflict`, `series_patient_conflict`, `ambiguous_finding_reference`, `missing_primary_identity`; WARNING: `unusable_source_key`, `unexpected_finding_number`, `undetermined_table_version`, `table_version_mismatch`, `ambiguous_phi_pair`, `conflicting_body_measurement`, `history_known_on_unresolved`, `unknown_cancer_history_subject`; INFO: `invalid_accession_context`, `repeated_header_rows`, `default_level_columns`, `unkeyed_registry_entries`. All 70 codes and severities: `sources.embed.issue_codes.ISSUE_SEVERITY` | add to issue filters | n | C5 |

### Faster graph loading and tabular projection

- Reuse normalized rows across adapters and skip work for unrequested tables
  when projecting graph data. Timings and memory:
  [loading profile and reproduction steps](benchmarks/projection-workload.md).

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
