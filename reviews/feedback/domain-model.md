# Domain-model reviewer feedback on `reviews/README.md`

**Verdict: agree with corrections.**

The synthesis represents the MODEL findings faithfully in substance. The
corrections below are about phase placement: several MODEL items are filed
under "no behavior change" or "outputs unchanged" but are behavior changes.
They also cover two hidden ordering dependencies, two errors outside my area
that affect Phase 0 and Phase 1, and the exact symbol list for D3. None of the
points reopens D1–D8.

Probes were run with `uv run python` against the working tree at `0b2a84f`.

## Corrections

### 1. §3 Phase 0 and §3 Phase 2.6: dates must land first, as a behavior change

- **What's wrong:**
  - LOAD-1 (Phase 0) canonicalizes procedure dates with `loader._date_value`, which accepts ISO and `YYYYMMDD` only (`sources/embed/loader.py:1838-1860`). LOAD-1 also proposes "unparseable → issue + unresolved record" (loading.md, LOAD-1).
  - Under D2, `MM/DD/YYYY` is valid. So shipping LOAD-1 before `core/dates.py` would turn US-dated procedure rows into unresolved records in Phase 0, then back into procedures in Phase 2.6. That is two identity changes and two CHANGELOG entries for one decision.
  - UX-2 (Phase 0) makes `validate(graph)` traverse every root. It would then emit `date_format` for every US-dated exam (probe: `validate(exam).issues == ['date_format']` for `studydate_anon="03/04/2020"`), and D2 would remove those warnings again later.
  - MODEL-6/TAB-7 is also filed under Phase 2 "outputs unchanged", but under D2 it changes outputs:
    - `history_known_on` and `history_as_of` start returning dates for US-dated exams (probe: it currently returns `None`);
    - `validate` stops emitting `date_format`;
    - `docs/contract.md:88-90` and `docs/api.md` ("without an ISO date") change.
- **Correction:**
  - Move "shared `core/dates.py` (D2 grammar)" to the top of Phase 0 as its own item, with behavior "history as-of and validate date rules change; CHANGELOG".
  - Make LOAD-1 depend on it.
  - Drop it from Phase 2.6.
  - The parser must also accept an integer `YYYYMMDD` (pandas int dtype), not only text.

### 2. §3 Phase 1, UX-9/MODEL-11: removing `y_max`/`x_max` is not "no behavior change"

- **What's wrong:** under the migration policy, "deprecate `y_max`/`x_max`" becomes removal. Removal is a breaking API change, so it cannot sit in Phase 1.
- **Correction:**
  - Phase 1: *add* `y_stop`/`x_stop` only.
  - Phase 3 / migration table: remove `y_max`/`x_max`.
  - Explicitly rule out UX-9's alternative ("make them inclusive after a deprecation cycle"). With no shim, reusing the name with a new meaning would be a **silent** off-by-one. Removal fails loudly with an `AttributeError`.

### 3. §3 Phase 2.6, MODEL-5 and MODEL-7: each hides a behavior change

- **What's wrong:**
  - MODEL-7 includes stripping whitespace from `image_id` and `roi_key`. That is a key-normalization change (probe: `MammogramImage(" I1 ").image_id == ' I1 '`; every other key is stripped).
  - MODEL-5 includes coercing `source` on Patient, Exam and Finding through `optional_source`. A non-`SourceRef` value then raises (today `source: Optional[object]` is unchecked; `patients.py:80`, `exams.py:183`, `findings.py:228`).
  - Phase 2 is labeled "outputs unchanged".
- **Correction:** split both tightenings into Phase 3 rows with migration-table entries. MODEL-5 and MODEL-7 stay in Phase 2 as pure refactors, verified by the golden `to_dict` and schema tests.

### 4. §2 "Duplicates merged" (LOAD-10 = MODEL-10) vs. §3 Phase 2.4/2.6: the merged item is scheduled twice, in conflicting directions

- **What's wrong:**
  - LOAD-10 (step 2.4) proposes having `normalize_magview_location` "return `Finding*` types directly".
  - MODEL-10 (step 2.6) replaces `FindingNormalizationWarning` with `Issue`.
  - Done in that order, the loader is rewired to a type that is deleted two steps later.
  - MODEL-10 also needs `Issue` in its final shape (`core/diagnostics.py`, `Issue.subject`; step 2.2).
- **Correction:** schedule one item, "LOAD-10 (magview part) + MODEL-10", after Phase 2.2 and before LOAD-9. `magview` returns `Issue` warnings and a single evidence type; the finding stores those same `Issue` objects; the loader emits them once. The rest of LOAD-10 (dead parameters, history re-checks, registry slots) stays in 2.4.

### 5. §3 Phase 2.4 vs. 2.6: LOAD-9 and MODEL-5 would create two declarative field tables for `Finding`

- **What's wrong:** LOAD-9 adds a loader-side `FINDING_FIELDS` spec (step 2.4) before MODEL-5 adds entity `Field` specs (step 2.6). Without a stated boundary, the finding converters and coercers get declared twice.
- **Correction:** either run MODEL-5 before LOAD-9, or state the boundary in both items:
  - LOAD-9's spec holds source semantics, combine rules and derivation only;
  - MODEL-5's `Field` holds coercion and export only;
  - LOAD-9 may call `Field.coerce` but never re-declares it.

  This mirrors the MODEL-5 vs TAB-5 reconciliation, which I agree with.

### 6. §2 "Unresolved and incomplete records" and §3 Phase 2.3: MODEL-3's storage proposal is superseded by LOAD-8, but the synthesis doesn't say so

- **What's wrong:**
  - MODEL-3 proposed public `Patient`/`Exam` replace-snapshot methods for the loader.
  - LOAD-8 proposes a graph-owned store that owns the entry shape and the patient/exam mirrors.
  - These conflict. The theme row adopts LOAD-8 implicitly, while MODEL-14 (Patient verb consistency) still assumes entity setters.
- **Correction:**
  - State that LOAD-8 wins: `Patient.unresolved_clinical_records`, `invalid_accession_records`, `unkeyed_registry_entries` and `Exam.unkeyed_findings` become read-only views over the store.
  - `set_unkeyed_registry_entries` and `_set_unresolved_clinical` are removed (migration-table rows).
  - MODEL-14 shrinks to the history and attribute verbs only. Schedule it in Phase 3 next to CORE-4; it currently has no phase.

### 7. §3 Phase 2.4, LOAD-5: MODEL-13 is a prerequisite, and it is unscheduled

- **What's wrong:**
  - LOAD-5 threads `source` through clinical and imaging.
  - `MammogramImage` has no `source` attribute at all (`imaging/images.py:121-188`).
  - `Procedure` uses `sources` (a tuple), while Patient/Exam/Finding/Pathology use `source` (single).
  - MODEL-13 decides the target shape, but it appears only in the no-shim list, not in any phase. If LOAD-5 lands first, the loader threads provenance into today's inconsistent slots and then has to be redone.
- **Correction:** add MODEL-13 to Phase 3 (it renames `ImageLandmark.source`, and D3 removes that class, so only the `sources`/`source` rule remains). Place it before LOAD-5, or make LOAD-5 explicitly additive only, adding `MammogramImage.sources`.

### 8. §3 Phase 3 and §4: MODEL-2 has no decision, and the remainder of MODEL-11 is unscheduled

- **MODEL-2:**
  - Phase 3 lists "MODEL-1/MODEL-2", but D3 covers only MODEL-1.
  - Deleting `FovRotation` and `FovHorizontalFlip` (tests only: `tests/model/test_primitives.py`) needs no decision.
  - `PatientOrientation`/`patient_orientation` does need one: bind it in the image adapter, or drop it. The embed-context catalog's V1c `metadata_all_cohorts_v1c` table matched a search for the DICOM orientation and FOV attributes on its columns, so binding looks feasible; the image-loading owner should confirm.
- **MODEL-11 remainder:** these items appear in no phase:
  - store `Box` and move geometry helpers onto it (internal, Phase 2);
  - fold `resize` into `realign`, remove the `frame_indices` alias, and rename the `**metadata` kwargs to `**options` (all breaking, Phase 3).
- **Correction:**
  - Add a "D9: `PatientOrientation` bind or drop" row. Add the Fov deletion to Phase 3 with no decision.
  - Add the MODEL-11 remainder: the internal part to Phase 2.6, the breaking part to Phase 3.
  - The `to_dict` key `frame_indices` → `source_frame_indices` is a serialized-key change and needs a migration-table row.
  - MODEL-16 (docstring notes on custom-binding-only Pathology fields; anatomy enums to `CoercibleEnum`) can fold into Phase 2.6. It does not change values.

### 9. §4 D3: exact scope (no factual error in the decision)

**Move to `mammo-landmark-pipeline`** (as reference snippets):
- `imaging/landmarks.py` in full: `ImageLandmark`, `LandmarkType`, `BreastGeometry` (all point/depth methods), `_distance`.
- `core/anatomy.py:254-354`: `ContinuousAnatomicalPosition`, `_quantize_ml`, `_quantize_si`, `_quantize_depth`.
- From `MammogramImage`: the `landmarks` field (constructor parameter, annotation, `_coerce` branch, `to_dict` key `"landmarks"`), `add_landmark` and `breast_geometry` (`imaging/images.py:83-84,171,216,244,266-270,319-323,438-469,493`).
- `"landmarks"` in the aggregate traversal at `core/validation.py:95`.
- The `ContinuousAnatomicalPosition` tests in `tests/model/test_anatomy.py:92-130`.
- `docs/mammography-breast-coordinate-system.md`. It describes the localization algorithm, so it belongs with the snippets. Leave a one-line pointer in `docs/README.md:14`.

**Stay in this repo:**
- Discrete clinical anatomy, all populated by the MagView adapter: `Quadrant`, `AnatomicalPosition`, `ClockFacePosition` (including `to_quadrant`, used at `sources/embed/magview.py`), `AnatomicalLocationCategory`, `MedialLateralAxis`, `SuperiorInferiorAxis`, `DepthThird`.
- `coordinate_frame_id` on images and ROIs (bound by the image adapter and projected; `core/tabular.py:66-67`).
- ROI pixel geometry (`Box`, `area`, `iou`, and the rest; MODEL-11).

**Correction to my own MODEL-1:** I recommended keeping `ImageLandmark` storage, and I called `LandmarkType` caller-free. In fact `LandmarkType` is the type of `ImageLandmark.landmark_type`, so the two move together. D3 as worded ("landmark … geometry") is better served by moving both. Consumers can still attach landmarks via `image.metadata`, so the capability survives.

**Other D3 work:**
- Migration rows: `MammogramImage(landmarks=...)`, `.landmarks`, `.add_landmark`, `.breast_geometry`, `embed_data_graph.imaging.landmarks`, and `core.anatomy.ContinuousAnatomicalPosition`.
- Update `docs/api.md:236` and `docs/tabular.md:53`.

### 10. Migration policy (§4) and pickles: dropping shims is safe; the pickle guidance is wrong as planned

- **Module moves without re-exports are safe for imports.** Every case fails loudly with `ImportError` or `AttributeError`: MODEL-3/4/12, `clinical.incomplete` → `records`, `pathology` → `registry`, `core.anatomy` → `clinical.anatomy`, image enums → `imaging/values.py`. No case reuses a name with a new meaning, apart from the `y_max` caveat in point 2. Keep the existing rule of never reordering a parameter that stays positional (MODEL-15).
- **Pickles do not survive 0.4.0 whatever we do about shims.** Phase 2 changes private layout regardless of module paths: `_GraphIndex`, the graph-owned unresolved store, `Issue` → `core/diagnostics.py`, and entity private fields. Pickle restores `__dict__`, so a 0.3.x pickle would load into the wrong internal shape. Re-export shims would not save them.
- **Correction:** UX-8's Phase 1 doc item must say pickles are bound to the exact library version. The 0.4.0 migration table must say "0.3.x pickles cannot be loaded; reload from tables". There is no reason to keep shims for pickle's sake.

### 11. Outside my area: UX-8's premise is wrong, because pickle fails on any graph with a load issue

- **Evidence (probe):**
  - `pickle.dumps(load_embed(pathology=[{...one pathology row...}]).graph)` raises `TypeError: cannot pickle 'mappingproxy' object`.
  - The traversal locates it at `graph.load_issues[0].context`, because `Issue.__post_init__` stores `MappingProxyType(context)` (`core/source.py:313`).
  - `user-journeys.md:441` showed "works" only on a graph with no issues.
  - Real loads almost always carry issues, so Phase 1's "document pickle as the reuse path, with a round-trip test" would document a broken path.
- **Correction:** add a Phase 0 item: make `Issue` picklable. Either store a plain `dict` behind a read-only `context` property, or add `__reduce__`. Then add a round-trip test on a fixture with load issues and unresolved records. The UX-8 docs item depends on it.

### 12. Outside my area: UX-8's `to_dict` fix in Phase 0 is narrower than the defect

- **Evidence (probe):** with a `datetime` in the input rows, `json.dumps(entry.to_dict())` fails for `CancerRegistryEntry` (`payload["diagnosis_date"]` is a raw `datetime`) and for `UnresolvedClinicalRecord` (its `payload`). The Phase 0 row mentions only `context_date`.
- **Correction:** fix it once in `core/entity.plain_value`: `date`/`datetime` → ISO text, plus NaN and pandas `Timestamp`/`NaT` handling. Test `json.dumps` across every entity and record type of a fixture built from typed (pandas-parsed) inputs.

### 13. Correction to my own report, for the synthesis's evidence trail

MODEL-6 said "`validate(graph).issues == []` — validation does not flag it". That only shows UX-2: `validate(graph)` inspects nothing. In fact `validate(exam)` *does* flag `date_format` for the US date. That matches TAB-7. The conclusion of MODEL-6 is unchanged: the object, table and validation views disagree. I have not edited `domain-model.md`, because the review is read-only; the lead may want to annotate it.
