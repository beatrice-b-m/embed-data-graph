# Domain model review: `clinical/`, `imaging/`, `core/{primitives,anatomy,codes}.py`

Reviewed at `0b2a84f` (main, v0.3.1). This was a read-only review. Callers were
checked with `grep` across `src/`, `tests/`, `examples/`, `docs/` and `README.md`.
Behavioural claims marked **verified** were checked by running the installed
package with `uv run python`.

## 1. Summary and verdict

The domain model is semantically careful. Each missing value, source claim and
"not a diagnosis" guarantee in `docs/contract.md` maps to a specific field or
property, and the hard cases are modelled explicitly rather than hidden:
contested exams, split findings, unkeyed registry rows and invalid accessions.
The shared mechanism in `core/entity.py` is small and works well: key fields,
`Reference` declarations, the `_coerce` hook, graph-routed `update`/`rekey`, and
deep copy.

The weaknesses are mostly structural:

1. **Unwired geometry and DICOM features.** About 450 lines in
   `imaging/landmarks.py`, `core/anatomy.py` and `core/primitives.py` have no
   loader binding, no tabular projection and, in several places, no tests. The
   largest piece, `BreastGeometry`, computes localization, which the contract
   assigns to consumers.
2. **Per-field boilerplate around a sound base class.** Every entity repeats
   each field in five places, and the repetitions have already drifted apart:
   `source` typing, `image_id` stripping, and ROI `y_max` versus `y_stop`.
3. **Snapshot and "incomplete" record types are scattered and shaped
   differently.** The contract says they live in `clinical.incomplete`, but two
   of the four are in `pathology.py`. `pathology.py` also holds the cancer
   registry.
4. **Uneven navigation and identity vocabulary.** For example, `Pathology` has
   no navigation properties at all. Identity is spelled `key`, `identity`, or
   nothing, depending on the entity.
5. **Clinical dates are free text parsed by four different functions with
   different grammars.** This causes an observable inconsistency (MODEL-6).

**Verdict:** keep the architecture. There is no case for merging `Pathology`,
`CancerRegistryEntry`, `UnkeyedRegistryEntry` and `UnresolvedClinicalRecord`,
or `Laterality` and `BreastSide`: each pair has distinct, contract-backed
semantics (see §2). The work is pruning and consolidation, roughly in this
order: MODEL-1/2 (delete or quarantine the unwired features), MODEL-3/4
(regroup records and registry), MODEL-5 (field-spec consolidation), then the
consistency fixes. Everything proposed fits a 0.4 minor release with
deprecation shims, as `CONTRIBUTING.md` allows for 0.x.

## 2. Entity and type map

```
DatasetGraph (core/graph.py) ── owns membership; resolves keys to objects
│
├─ Patient                key patient_id
│   ├─ values: PatientAttributeObservation* (attributes.py) → AttributeResolution/AttributeStatus
│   │          PatientHistoryObservation*  (histories.py: Medication/Procedure/CancerHistoryObservation, HistoryTimeEstimate)
│   │          UnkeyedRegistryEntry*       (pathology.py)
│   │          UnresolvedClinicalRecord*   (pathology.py)     ← snapshot by attachment address
│   │          InvalidAccessionRecord*     (incomplete.py)    ← snapshot by table
│   ├─ children: Exam (Exam.patient_id)       claimed_exams adds Exam.asserted_patient_ids
│   └─ patient-scoped by identity (no exam needed): CancerRegistryEntry, Procedure, Pathology
│
├─ Exam                   key accession_number
│   refs: patient_id (parent) · linked_accessions (association) · registry_references (child, pair = group, triple = tumor)
│   values: UnkeyedFinding* (incomplete.py) · Code fields (density, exam_type, visit_type, modality)
│   derived: imaged_laterality: Laterality · breast_sides: {Laterality → BreastSide(findings, images)} · contested
│   ├─ Finding            key (accession_number, finding_number); laterality is an attribute
│   │   values: ImagingInterpretation (interpretations.py), AnatomicalPosition → Quadrant/ClockFacePosition/
│   │           AnatomicalLocationCategory (core/anatomy.py), FindingNormalizationEvidence/Warning, FindingRecordType
│   ├─ Procedure          key ProcedureIdentity(patient, date, type: Code, laterality≠UNKNOWN)
│   │   refs: finding_references*, exam_references* (both "parent")
│   │   └─ Pathology      key ("procedure", ProcedureIdentity) | (patient_id, record_id)
│   │       refs: procedure_references*, finding_references*, exam_references*
│   │       values: PathologyObservation* (Code slot), PathologySeverity (inverse IntEnum)
│   ├─ CancerRegistryEntry  key (patient_id, registry_id[, record_id]); RegistryFacts mixin reads payload
│   └─ MammogramImage     key image_id; ref accession_number; aliases sop UID / paths / derived_from
│       values: ImageLandmark*, PatientOrientation; enums ViewPosition, ImageModality, DbtForm, ViewModification
│       derived: dbt_form, view_modification, recovered_laterality/view_position, breast_geometry() → BreastGeometry
│       └─ RegionOfInterest  key (image_id, roi_key); alias (source_path, collection_position); Box (input only)
```

**Answers to the "parallel types" questions:**

| Pair | Same thing? | Recommendation |
|---|---|---|
| `Pathology` / `CancerRegistryEntry` | No. Different sources, keys and graph positions. | Separate modules (MODEL-4). |
| `CancerRegistryEntry` / `UnkeyedRegistryEntry` | Same facts with different identity status. They already share facts through the `RegistryFacts` mixin, which is good. | Keep both; move them to `registry.py`. |
| `UnresolvedClinicalRecord` / `Procedure`/`Pathology` | A row whose identity did not resolve. The contract forbids promoting it. | Keep as a value; co-locate with the other records (MODEL-3). |
| `Laterality` / `BreastSide` | No. `Laterality` is an enum; `BreastSide` is a per-breast *view* (findings + images). | Keep. The name reads like an enum, so consider `ExamBreastView` with an alias (MODEL-12). |
| Anatomy / landmarks / ROI geometry | Three coordinate notions: discrete clinical anatomy (used), continuous landmark anatomy (unused), pixel boxes (used). | Keep discrete anatomy and pixel geometry; remove or quarantine the continuous/landmark layer (MODEL-1). |

## 3. Findings (ranked)

### MODEL-1 — Unwired landmark/continuous-anatomy layer implements consumer localization
- **Where:** `imaging/landmarks.py:76-275` (`BreastGeometry`), `imaging/landmarks.py:14` (`LandmarkType`), `imaging/images.py:438` (`breast_geometry`), `imaging/images.py:319` (`add_landmark`), `core/anatomy.py:254-354` (`ContinuousAnatomicalPosition`, `_quantize_*`).
- **Evidence:**
  - `BreastGeometry`, `breast_geometry`, `LandmarkType`, `add_landmark`, `depth_value_for_point`, `depth_third_for_point` and `continuous_position_for_point` have **zero** references in `tests/`, `examples/` and `docs/`.
  - `ContinuousAnatomicalPosition` is used only by `BreastGeometry` plus one anatomy test.
  - No loader binds landmarks, and `core/tabular.py` does not project them.
  - The point-to-anatomy projection is localization. `docs/contract.md` says "Cohort selection, localization, matching … belong to consumers", and `docs/mammography-breast-coordinate-system.md` says "it does not perform image localization".
  - `depth_third_for_point` duplicates the thresholds in `anatomy._quantize_depth`.
- **Category / severity:** overengineering, scope. **High.**
- **Proposed change:**
  - Remove `BreastGeometry`, `MammogramImage.breast_geometry`, `ContinuousAnatomicalPosition` and the quantizers.
  - Keep `ImageLandmark` and `MammogramImage.landmarks`. They are consumer-supplied, validated storage (`core/validation.py:95`).
  - Move the projection maths into a documented recipe in `docs/mammography-breast-coordinate-system.md`, or into `examples/`.
  - If the maths should stay importable, put it in an explicitly optional `embed_data_graph.imaging.geometry` that is not re-exported, and give it tests.
- **API impact:** none of these are root-exported or mentioned in `docs/api.md`. Deprecate in 0.4 (module `__getattr__` warning) and remove in 0.5. The capability is preserved as a recipe or optional module.
- **Effort:** S.

### MODEL-2 — Unused DICOM primitives and a never-populated image field
- **Where:** `core/primitives.py:189-342` (`OrientationDirection`, `PatientOrientation`, `FovRotation`, `FovHorizontalFlip`), `imaging/images.py:167` (`patient_orientation`).
- **Evidence:**
  - `FovRotation` and `FovHorizontalFlip` are referenced only in their own module and `tests/model/test_primitives.py`.
  - `PatientOrientation` is used only to coerce `MammogramImage.patient_orientation`. No adapter binds that field: `grep -i orientation sources/embed/` finds nothing, and tabular does not project it.
- **Category / severity:** overengineering. **Medium.**
- **Proposed change:** delete `FovRotation` and `FovHorizontalFlip`. Either bind `patient_orientation` to the EMBED metadata column in the image adapter and project it (it matters for the coordinate-system doc's "resolve from image-orientation metadata"), or drop the field together with `OrientationDirection` and `PatientOrientation`. Binding it is the better option for researchers.
- **API impact:** specialist-module only; follow the same deprecation path as MODEL-1.
- **Effort:** S (delete) or M (bind and project).

### MODEL-3 — Snapshot/"incomplete" record types are scattered, inconsistently shaped, and stored through inconsistent APIs
- **Where:** `clinical/incomplete.py:12,62` (`UnkeyedFinding`, `InvalidAccessionRecord`), `clinical/pathology.py:530,571` (`UnkeyedRegistryEntry`, `UnresolvedClinicalRecord`). Storage is in `clinical/patients.py:106-115,239,258` and `clinical/exams.py:235`.
- **Evidence:**
  - `docs/contract.md:210` states "The supported record classes live in `embed_data_graph.clinical.incomplete`", but two of the four live in `pathology.py`.
  - Shapes differ:
    - `reason` is a required argument on `UnresolvedClinicalRecord` but a fixed `init=False` field on the others.
    - `UnkeyedRegistryEntry` has no `reason`.
    - Only two of the four define `to_dict`.
    - `UnresolvedClinicalRecord.kind` is a free `str` validated by hand.
  - Storage differs:
    - `set_unkeyed_registry_entries` is public.
    - `_set_unresolved_clinical` is private but written by the loader (`loader.py:481`, `clinical.py:362`).
    - `_invalid_accessions` and `Exam._unkeyed_findings` are written directly by the loader (`loader.py:471,532`).
- **Category / severity:** organization, consistency. **High.**
- **Proposed change:**
  - Move all four into one module, `clinical/records.py`, and keep `clinical/incomplete.py` as a re-export.
  - Give each record a common shape: frozen `kind: Literal[...]`, `reason`, `source`, and `to_dict()` via `plain_value`.
  - Give `Patient` and `Exam` one documented replace-snapshot method per record collection, used by the loader instead of private attributes.
- **API impact:** import paths keep working through re-exports and root exports are unchanged. Adding a fixed `reason` to `UnkeyedRegistryEntry` is additive.
- **Effort:** M.

### MODEL-4 — `pathology.py` mixes pathology, the cancer registry and cross-grain records
- **Where:** `clinical/pathology.py` (668 lines).
- **Evidence:** the module holds `PathologySeverity`, `PathologyObservation` and `Pathology`, plus `RegistryFacts`, `CancerRegistryEntry` and `UnkeyedRegistryEntry` (lines 267-568), plus `UnresolvedClinicalRecord`, which covers *procedure* rows too.
  - The registry is not pathology. The guardrail "no severity is derived from histology/stage" is easier to keep when the two are not co-located.
  - `_required_text` is defined here and duplicated elsewhere (MODEL-7).
- **Category / severity:** organization. **Medium.**
- **Proposed change:** split into `clinical/pathology.py` (pathology only), `clinical/registry.py` (`RegistryFacts`, both registry entries, `_code_text`, `_whole`) and `clinical/records.py` (MODEL-3). Re-export the old names from `pathology.py`.
- **API impact:** none, given the re-exports and unchanged root exports.
- **Effort:** S.

### MODEL-5 — Each entity field is written five times, and the copies have drifted
- **Where:** all eight entities. For example, `MammogramImage` has 26 fields across `imaging/images.py:121-277` and `:471-501`.
- **Evidence:** each field appears as (1) a class annotation with docstring, (2) an `__init__` parameter, (3) an `__init__` assignment, (4) a `_coerce` branch, (5) a `_to_dict_data` entry, plus a NumPy `Parameters` entry. Drift already visible:
  - `Patient`, `Exam` and `Finding` declare `source: Optional[object]` and never coerce it (`patients.py:80`, `exams.py:183`, `findings.py:228`). `Pathology` and `CancerRegistryEntry` run `optional_source`.
  - `Pathology.source`, `.metadata` and `.payload` have no class annotations or attribute docstrings, unlike every other field (`pathology.py:148-169`).
  - ROI `to_dict` exports `"frame_indices"` for the `source_frame_indices` attribute (`rois.py:553`; **verified**).
  - The coercion rules for `metadata → dict(...)` and `set(...)` references are repeated in every `_coerce`.
- **Category / severity:** duplication, consistency. **High** for maintainability; it is the main reason `images.py` and `rois.py` are long.
- **Proposed change:** extend `core/entity.py` with a declarative per-class field table. For example, `_fields: ClassVar[Tuple[Field, ...]]` with `Field(name, coerce=..., export=True)` and shared coercers (`text_required`, `text_optional`, `source_ref`, `str_set`, `mapping_copy`, `enum(Laterality)`). The base `_coerce` and `_to_dict_data` are then derived from it. **Keep the explicit `__init__` signatures and annotations**, because AGENTS.md requires statically discoverable signatures on Python 3.9; avoid `dataclass_transform` magic. This removes forms (4) and (5) and makes drift a test failure: add one test asserting that each `_fields` entry matches an annotation.
- **API impact:** none if outputs are kept identical. Write a `to_dict` and tabular golden test first. Fixing `source` coercion on Patient, Exam and Finding is a small behaviour tightening (non-`SourceRef` input now raises), so add a changelog entry.
- **Effort:** M–L.

### MODEL-6 — Clinical dates are free text parsed by four functions with different grammars
- **Where:**
  - `clinical/patients.py:691` (`_iso_day`: ISO prefix only)
  - `core/tabular.py:208` (`_date`: ISO, `MM/DD/YYYY`, pandas range)
  - `core/validation.py:175` (`date.fromisoformat(value[:10])`)
  - `sources/embed/loader.py:1838` (`_date_value`: ISO or `YYYYMMDD`)
- **Evidence (verified):** loading an exam with `studydate_anon="03/04/2020"` and a hormone history row gives:
  - `exam.exam_date == '03/04/2020'`
  - `graph.records("exams")[0]["exam_date"] == 2020-03-04 00:00:00`
  - `patient.history_known_on(...) is None`
  - `validate(graph).issues == []`

  The tabular view dates the exam, but the as-of history API silently drops the fact and validation does not flag it. `Exam.exam_date`, `ProcedureIdentity.performed_date`, `Pathology.report_documented_date` and `RegistryFacts.diagnosis_date` are all `str`. `PatientAttributeObservation.context_date` is `datetime.date`.
- **Category / severity:** consistency, UX, behaviour. **High.** This touches the "no temporal leakage" guarantee, even though it fails closed.
- **Proposed change:** add one `core/dates.py` with `parse_clinical_date(value) -> Optional[date]` (a single grammar and range) used by all four sites. Add derived `Exam.exam_day`, `Procedure.performed_day` and similar `date` properties so researchers stop parsing strings. Keep the text fields as the reported values. Make `validate` warn on unparseable or non-ISO clinical dates.
- **API impact:** `history_known_on` and `history_as_of` would start returning dates for US-format exams. That is a documented behaviour change ("without an ISO date" in `docs/contract.md`/`docs/api.md`), so it needs a changelog entry. Identity is unchanged because `performed_date` text stays the key.
- **Effort:** M.

### MODEL-7 — Small validators and helpers duplicated per module, with semantic drift
- **Where:**
  - `_required_text`: `exams.py:460`, `findings.py:351`, `pathology.py:665`
  - `_require_image_id`: `images.py:535`, `rois.py:577`
  - `_unique`: `patients.py:730` (O(n²) identity scan), `exams.py:466` (id-set), `core/graph.py:1178`; inline again in `findings.py:314-317`
  - `_optional_text`: `histories.py:332`
- **Evidence (verified):** `MammogramImage(" I1 ").image_id == ' I1 '`, while every other key field (`patient_id`, `accession_number`, `registry_id`, …) is stripped. `roi_key` is not stripped either.
- **Category / severity:** duplication, consistency. **Medium.**
- **Proposed change:** create a private `core/_values.py` (or the coercers from MODEL-5) holding `required_text`, `optional_text` and `unique_by_identity`. Strip `image_id` and `roi_key` like the other keys.
- **API impact:** stripping image and ROI keys is a key-normalization change. EMBED IDs never carry whitespace, so it is safe, but record it in the changelog.
- **Effort:** S.

### MODEL-8 — Navigation properties are asymmetric across entities

| Entity | Has | Missing (reachable only via `graph.parents`/`children`) |
|---|---|---|
| Pathology | — | `procedures`, `findings`, `exams`, `patient` |
| Procedure | `findings`, `pathology` | `exams`, `patient` |
| Finding | `exam`, `procedures`, `pathology` | `patient`, `rois`/`images` (intentionally absent per contract) |
| MammogramImage | `exam`, `rois` | `patient` (has `patient_id`) |
| CancerRegistryEntry | `exams` | `patient` |
| RegionOfInterest | `image` | `exam` |

- **Evidence:** `grep "def (patient|exam|exams|…)(self"` over `clinical/` and `imaging/`. `MammogramImage.exam` and `RegionOfInterest.image` are typed `Optional[Any]` (`images.py:306`, `rois.py:237`), which breaks editor navigation through returned objects, contrary to AGENTS.md.
- **Category / severity:** UX, consistency. **Medium.** A researcher going from a pathology result back to its exam has to know `graph.parents(p, "exam")`.
- **Proposed change:** add the missing read-only properties, all derived from existing `Reference` declarations. Ideally add one generic `MutableEntity._related(kind, role)` helper to replace the eight hand-written `_children` and `graph is not None` guards. Type `exam`/`image` precisely under `TYPE_CHECKING`. Do not add finding→image links (contract).
- **API impact:** additive only.
- **Effort:** S–M.

### MODEL-9 — Identity vocabulary and the `Pathology` tagged-tuple key
- **Where:** `core/entity.py:135` (`key`); `identity` properties at `findings.py:288`, `images.py:294`, `rois.py:325`, `pathology.py:504`; `identity` *fields* on `Procedure` and `Pathology`; neither on `Patient` or `Exam`. Decoding of the Pathology key is at `pathology.py:237-246`.
- **Evidence:** the same concept is spelled `key`, `identity` or `<x>_id` depending on the entity. `Pathology.identity` is either `("procedure", ProcedureIdentity)` or `(patient_id, record_id)`, distinguished by tuple shape and the `"procedure"` sentinel string. That decoding is hidden in `_scope_patient_id`. No public accessor returns a pathology's patient or procedure.
- **Category / severity:** consistency, UX. **Medium.**
- **Proposed change:**
  - Make `identity` a base-class property equal to `key` for all eight entities.
  - Add `Pathology.patient_id`, `Pathology.procedure_identity` (Optional) and `Pathology.record_id` (Optional) as read-only accessors over the existing tuple.
  - Keep the tuple key itself. Changing it would alter hashing and identity, which `CONTRIBUTING.md` flags as high-risk.
- **API impact:** additive.
- **Effort:** S.

### MODEL-10 — Finding normalization warnings exist in three parallel types
- **Where:** `sources/embed/magview.py:54` (`MagViewNormalizationWarning`) → `clinical/findings.py:90` (`FindingNormalizationWarning`) → `Issue` (`loader.py:1588-1596`, emitted from the same warning loop). Evidence is duplicated the same way: `MagViewSourceEvidence` (`magview.py:27`) → `FindingNormalizationEvidence` (`findings.py:36`).
- **Evidence:**
  - `FindingNormalizationWarning` is `Issue` (code, message, source) plus `source_field` and `raw_value`, which fit `Issue.context`.
  - Both finding types hand-write `to_dict`, which `plain_value` already produces for dataclasses.
  - `FindingNormalizationEvidence` and `normalization_evidence` have zero test, docs or examples references.
- **Category / severity:** duplication. **Medium.**
- **Proposed change:**
  - Store `Issue` values in `Finding.normalization_warnings` (`severity=WARNING`, `context={"source_field", "raw_value"}`), and alias the old name to a thin factory.
  - Have the loader emit the *same* `Issue` objects into the report.
  - Drop the custom `to_dict` methods.
  - Either keep `normalization_evidence` and add a test, or remove it from the model: `source_location_codes` and related fields already hold the raw codes.
- **API impact:** `FindingNormalizationWarning` attribute names change (`.source_field` moves to `.context["source_field"]`), so add a deprecation property shim for one minor release.
- **Effort:** S–M.

### MODEL-11 — ROI geometry naming and duplicated transforms
- **Where:** `imaging/rois.py:17-56` (`Box`), `:330-352` (`y_max`/`x_max`), `:378-470` (`resize`, `realign`), `:318` (`frame_indices`), `:245-316` (`from_embed_coordinates` overloads).
- **Evidence:**
  - `Box` and the tabular `rois` schema say `y_stop`/`x_stop`, and the tabular schema's `source_y_max` means *inclusive* max. `RegionOfInterest.y_max` means exclusive stop, documented as "despite the historical max name".
  - `RegionOfInterest.coordinates` is a bare tuple. `Box` is root-exported but only accepted as constructor input.
  - `resize(...)` equals `realign(offset=0, ...)`.
  - `frame_indices` is an alias of `source_frame_indices`.
  - The `**metadata` kwargs in `from_embed_coordinates` are really constructor options, not metadata.
  - Every `y_min`/`x_min`/… access re-validates through `_numeric_box`.
- **Category / severity:** UX, duplication. **Medium.** Inclusive versus exclusive confusion is exactly the "ROI coordinates" risk named in `CONTRIBUTING.md`.
- **Proposed change:**
  - Store a `Box` and add `RegionOfInterest.box`.
  - Move `height`, `width`, `area`, `centroid`, `intersection_area`, `iou`, `containment_ratio` and `center_distance` onto `Box`, with ROI delegating to them.
  - Add `y_stop`/`x_stop` on ROI and deprecate `y_max`/`x_max`.
  - Make `resize` a documented thin wrapper over `realign`, or deprecate it.
  - Rename `**metadata` to `**options`.
- **API impact:** deprecations only, and `coordinates` keeps returning the tuple. Capability is unchanged.
- **Effort:** M.

### MODEL-12 — Module boundaries: domain vocabulary lives in `core/`
- **Where:** `core/anatomy.py` (breast anatomy; used only by `findings.py`, `sources/embed/magview.py` and `landmarks.py`); `core/primitives.py` (generic `CoercibleEnum` alongside mammography `ViewPosition`, `ImageModality`, `DbtForm`, `ViewModification` and DICOM orientation enums); `clinical/interpretations.py` (81 lines, one class used by `Finding` and `UnkeyedFinding`).
- **Evidence:** `core/` otherwise holds graph mechanics (entity, graph, source, selection, validation, tabular). `Laterality` is genuinely shared across clinical and imaging, but image enums and clinical anatomy are not.
- **Category / severity:** organization. **Low–Medium.**
- **Proposed change:**
  - Move `ViewPosition`, `ImageModality`, `DbtForm`, `ViewModification` (and `PatientOrientation` if kept) into `imaging/values.py`.
  - Move anatomy into `clinical/anatomy.py`.
  - Keep `Laterality` and `CoercibleEnum` in `core/primitives.py`, with re-exports in the old locations.
  - Fold `ImagingInterpretation` into `findings.py`, or leave it; it is harmless.
  - Keep `attributes.py` and `histories.py`: each is cohesive.
- **API impact:** none, given the re-exports.
- **Effort:** S.

### MODEL-13 — Provenance is modelled four different ways
- **Where:** `source` single (Patient, Exam, Finding: uncoerced; Pathology, CancerRegistryEntry: coerced); `sources` tuple (`Procedure`, `ImagingInterpretation`, which also has a `source` property); `MammogramImage` has none (only `source_paths` aliases); `ImageLandmark.source` is a *free-text annotator label* (`landmarks.py:59`), not a `SourceRef`.
- **Category / severity:** consistency. **Low–Medium.**
- **Proposed change:** document a single rule: every entity keeps `sources: Tuple[SourceRef, ...]` plus a `source` convenience property. Rename `ImageLandmark.source` to `annotation_source`, matching `RegionOfInterest.annotation_source`.
- **API impact:** additive, plus one renamed field with a shim.
- **Effort:** M (it touches the loaders that set `source`).

### MODEL-14 — Snapshot mutation verbs on `Patient` are inconsistent
- **Where:** `clinical/patients.py`. There are eight mutators with five verb patterns: `add_attribute_observation`, `replace_attribute_history`, `add_history_observation`, `set_history_snapshot`, `replace_history`, `update_history`, `set_unkeyed_registry_entries`, and the private `_set_unresolved_clinical`.
- **Category / severity:** UX. **Low.**
- **Proposed change:** settle on `add_<x>`, `replace_<x>(…)` (whole collection or one kind) and `update_<x>`. Alias the old names. Fold this into MODEL-3's storage API.
- **API impact:** aliases only.
- **Effort:** S.

### MODEL-15 — Positional constructor traps
- **Where:** `Finding(accession_number, laterality, finding_number, …)` (`findings.py:231`), while the key is `(accession_number, finding_number)`; `RegionOfInterest(coordinates, image_id, roi_key)` (`rois.py:177`) puts the key last; `Patient(patient_id, sex, birth_year, race, …)` has 11 positional parameters.
- **Evidence:** the docs teach `Finding("A1", "B", "1")` (`exams.py:131`). It is easy to swap the side and the number when both are short strings. `MammogramImage` already makes its tail keyword-only.
- **Category / severity:** UX. **Low.**
- **Proposed change:** make every parameter after the key and its one obvious companion keyword-only, using the `MammogramImage` pattern. Warn on positional use for one minor release.
- **API impact:** breaks positional callers after the deprecation window.
- **Effort:** S.

### MODEL-16 — Default-unbound pathology fields and mixed enum styles
- **Where:** `Pathology.diagnosis`, `.result_category` and `.malignant` (`pathology.py:150-155`); anatomy enums (`core/anatomy.py:13-70`).
- **Evidence:**
  - All three fields are mapped to `None` in every default EMBED binding (`sources/embed/columns.py:209-211, 235-237`), so they are populated only by custom column mappings. They are not speculative if custom bindings are a supported feature, but this should be stated in their docstrings.
  - Anatomy enums are plain `Enum` with lowercase values and no `coerce`.
  - Primitives are `CoercibleEnum` with uppercase values.
  - `FindingRecordType` and `AttributeStatus` are `str, Enum`; `PathologySeverity` is `IntEnum`.
- **Category / severity:** consistency. **Low.**
- **Proposed change:** document "populated only by custom mappings" on the three fields. Make the anatomy enums `CoercibleEnum`. Leave the enum values alone, since they are serialized and changing them would alter outputs.
- **Effort:** S.

## 4. Proposed target structure

```
embed_data_graph/
  core/            graph mechanics only
    entity.py      MutableEntity + Reference + declarative Field/coercers (MODEL-5), _related() nav helper (MODEL-8)
    primitives.py  CoercibleEnum, Laterality
    codes.py       Code, Vocabulary (unchanged)
    dates.py       parse_clinical_date (MODEL-6)
    _values.py     required_text/optional_text/unique_by_identity (MODEL-7)
    graph.py source.py selection.py validation.py tabular.py tables.py
  clinical/
    patients.py    Patient (uniform snapshot API)
    exams.py       Exam, BreastSide
    findings.py    Finding, FindingRecordType, ImagingInterpretation; warnings are Issue
    anatomy.py     Quadrant, ClockFacePosition, AnatomicalPosition, axis enums   (from core/)
    procedures.py  Procedure, ProcedureIdentity
    pathology.py   Pathology, PathologyObservation, PathologySeverity             (+ re-exports)
    registry.py    RegistryFacts, CancerRegistryEntry, UnkeyedRegistryEntry      (from pathology.py)
    records.py     UnkeyedFinding, InvalidAccessionRecord, UnresolvedClinicalRecord (incomplete.py re-exports)
    attributes.py  histories.py                                                  (unchanged)
  imaging/
    images.py      MammogramImage (+ patient nav, bound PatientOrientation or field removed)
    rois.py        Box (owns geometry), RegionOfInterest
    values.py      ViewPosition, ImageModality, DbtForm, ViewModification[, PatientOrientation]
    landmarks.py   ImageLandmark only
    (geometry.py   optional, unexported BreastGeometry if kept — MODEL-1)
```

Root `__all__` is unchanged apart from any additions. Every moved name stays
importable from its old path for at least one minor release.

## 5. Cross-area notes (for other reviewers)

- **Graph core:**
  - Domain properties reach into graph privates: `Patient.claimed_exams` uses `graph._claimants` (`patients.py:159`), and `Patient.procedures`, `.pathology` and `.registry_entries` use `graph._scoped_to` (`patients.py:180,195,212`). These deserve public, typed graph methods.
  - `Exam` passes the private `_owner_explicit` through `graph.update` (`patients.py:302`, `exams.py:278`).
  - The ownership state machine is split between `Exam._prepare_update`/`_renamed_reference` and the graph.
- **Loading:**
  - The loader writes entity private state directly: `_invalid_accessions` (`loader.py:471`), `_unkeyed_findings` (`loader.py:532`) and `_set_unresolved_clinical` (`loader.py:481`, `clinical.py:362`). See MODEL-3.
  - The registry column binding carries pathology-only keys mapped to `None` (`columns.py:235-242`: `diagnosis`, `severity`, `descriptor_1..10`).
  - `magview._merge_quadrant` (`magview.py:500`) re-implements `Quadrant.merge_missing` with conflict warnings, and `merge_missing` has no production caller. Keep one of them.
  - `_date_value` is one of the four date parsers (MODEL-6).
- **Tabular:** the `rois` schema uses `y_stop` and `source_y_max` while the ROI object exposes `y_max` (MODEL-11). `_date` accepts US dates that the model's own date logic rejects (MODEL-6).
- **Periphery and tests:**
  - `BreastGeometry`, `LandmarkType` and `FindingNormalizationEvidence` have no tests (MODEL-1, MODEL-10).
  - `tests/typing/public_api.py` covers few specialist types. If MODEL-12 moves modules, add import-path checks for the re-exports.
- **Docs:** `docs/contract.md:210` is already out of step with the code location of the record classes (MODEL-3).
