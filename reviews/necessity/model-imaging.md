# Necessity pass: domain model, imaging, ROIs and alignment

Read-only review on `docs/library-review`, written 2026-11-24. Code checked
on `main` (`0b2a84f`), embed-roi-curation `minimal-refactor` (`d7b2e3a`), and
mammo-aligner 0.3.0 (scratch clone). Probes ran on synthetic values only. No
source, test, docs or existing review file was changed.

Scope: MODEL-1–16, ALIGN-1–11, D3, D9, Q5, Q8, `coordinate_frame_id`,
CORE2-2/4/7/8/10/13 (including `ImageStack`), and the Phase 0–3 and
workstream C steps about entities, anatomy, images, ROIs and alignment.

## 1. Summary

**51 items: 11 keep · 18 keep, reduced · 7 drop · 4 move · 11 superseded ·
0 open.** The maintainer answered the §4 questions on 2026-11-24, so Q8 and
CORE2-13 are now settled. The Phase 3 "MODEL-5/7 tightenings" step is folded
into the MODEL-7 row, and the matching-metric reference snippets into the
ALIGN-11 row.

Two decisions shrink this area a lot. Q4 keeps every raw column on its
object, so any item whose purpose was "don't lose the raw value" is already
done. Q-A3 makes mammo-aligner a dependency, and the aligner already parses
orientation and FOV totally. So any item that rebuilds that parsing here is a
duplicate.

**Biggest cuts:**

1. **The library-side orientation and FOV work: ALIGN-1, ALIGN-2, ALIGN-2c,
   D9 as a separate item, and the raw-sibling fields.**
   - Probe: mammo-aligner's `PatientOrientation.coerce` never raises. It
     accepts `"['A', 'L']"` and `A\FL`, keeps the full code `FL`, and returns
     empty components for NaN, `[]`, `['A']` and `PL`.
   - The CORE2 store holds the raw text, so the library needs no total
     parser, no `row_code`/`column_code`, and no `source_patient_orientation`,
     `source_image_laterality` or `source_series_laterality` fields.
2. **`IMAGE_DICOM_KEYWORDS` and `dicom_attributes()` are still listed in
   CORE2-9.** Q-A6 dropped them, so strike them there too.
3. **CORE2-10 is reshaped around the user's task (maintainer answer 3).**
   - Replace `ImageFrame`, `frame()` and `realign_pixels()` with one entry
     point, `image.realigned(pixels=None, target=None)`. It returns the image
     and all its ROIs in the target orientation (§4, answer 3).
   - Drop the `"dicom-pixel"` stamp, which CORE2-10 still lists. It would
     break curation: `translation/stages.py:199` flags every ROI whose
     `coordinate_frame_id` is not `None` and not `"image:<id>"` as
     `coordinate_frame_mismatch`.
4. **I-9 "EMBED row writer" becomes one covering function (Q8).**
   Curation's `export.embed_record` already writes the row
   (`export.py:59-99`). Most of its columns are curation provenance, such as
   `curation_unit_id` and `curation_stage`, which this library should not
   own.
5. **Module and verb churn: MODEL-4, MODEL-12 and MODEL-14.**
   - Under the no-stub policy, each rename is a migration row and breaks
     imports for no user-facing gain.
   - The renames also touch frozen curation surface: `core.primitives`
     imports (`translation/alignment.py:7`), and the `Box` module path that
     curation writes into its persisted documents (`persistence.py:81`).
6. **CORE2-8's parser list is about half too long.** Text columns such as
   `ProtocolName`, `ContentTime`, the device fields and source laterality
   need no parser: the store already keeps them losslessly. Parse only what
   is not directly usable: multi-valued DS strings, codes, flags and dates.
7. **CORE2-13 `ImageStack` is a V2-only, minimal design.**
   - The maintainer confirmed that V1c has no multi-file images. Its only
     multi-frame images are single-file DBTs. Siemens per-frame DBT appears
     only in the WIP V2 MG metadata, and MR only in the WIP V2 MRI metadata.
   - Nothing in the 0.4.0 V1c path needs stacks.
   - The design waits for the audit to print the V2 MG and MRI column lists.
   - Defer the `Image`/`MRImage`/`UltrasoundImage` hierarchy, `groups()`,
     `frame_index_space` and spill-down until those columns are in hand.

## 2. Item verdicts

Abbreviations: **cur.** is embed-roi-curation (`src/embed_roi_curation/`),
**MA** is mammo-aligner, and **lib** is this repo's `src/embed_data_graph/`.

### 2.1 Domain model (MODEL)

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| MODEL-1 | Remove `BreastGeometry`, continuous anatomy and landmark localization | **superseded by D3** | D3 moves the whole layer, including `ImageLandmark`, which the domain report wanted to keep. Grep: no callers in tests, examples or docs, and none in curation or the label pipeline. | None beyond D3 |
| MODEL-2 | Delete the FOV enums (already reversed: bind them) | **superseded by CORE2-8** | The data is preserved by the store (CORE2-6). **O-5 decided (maintainer):** drop the library's `FovRotation`, `FovHorizontalFlip`, `PatientOrientation` and `OrientationDirection`. Typed views use mammo-aligner's types. | Waits on the curation cutover: cur. still imports them and relies on `coerce` raising (`translation/alignment.py:7-11,54`) |
| MODEL-3 | Move all record types into one module with a common shape and storage API | **keep, reduced** | The real problem is a doc/code mismatch: `docs/contract.md:210` names `clinical.incomplete`, but two classes live in `pathology.py`. Move the two classes, which is already decided. CORE2-6 rewrites the loader anyway, so give it one public snapshot setter per collection. Drop the uniform `kind: Literal` and `reason` reshaping, because UX-8a already makes `to_dict` uniform. | The CORE2-6 loader uses the setter instead of privates |
| MODEL-4 | Split registry types out of `pathology.py` | **drop** | Cosmetic. The root exports are unchanged, so users see nothing. Under the no-stub policy it costs migration rows for the specialist import paths. Revisit only if CORE2-7's per-class `VIEWS` make the file unwieldy. | Frees Phase 2 step 3 |
| MODEL-5 | Declarative per-field spec | **superseded by CORE2-7** | Already listed as superseded (core-model-redesign §12.2). | — |
| MODEL-6 | Four date parsers | **superseded by D2 (Phase 0 steps 4–5) and CORE2-4** | Done by D2, with the `*_day` properties in UX-13. | — |
| MODEL-7 | Shared text helpers; strip `image_id`/`roi_key` | **keep, reduced** | On the load path, CORE2-4's `identifier` parser replaces the helpers. What remains is stripping keys on direct construction, which is a real inconsistency (verified: `MammogramImage(" I1 ").image_id == " I1 "`). Fold the Phase 3 "MODEL-5/7 tightenings" in here. | cur. builds IDs from parsed paths, so it is unaffected |
| MODEL-8 | Missing upward navigation; typed `exam`/`image` | **keep** | A real researcher problem: pathology → exam needs `graph.parents`. It is additive. | — |
| MODEL-9 | Identity vocabulary; `Pathology` key accessors | **keep, reduced** | Keep `Pathology.patient_id`, `procedure_identity` and `record_id`, which decode a hidden tagged tuple. Drop "identity as a base-class property everywhere", which renames a concept without fixing a user problem. | — |
| MODEL-10 | Normalization warnings in three parallel types | **superseded by CORE2-7** | The `magview_location` parser emits `Issue`s. The §0 condition (keep the raw codes) is now met by the store, so also **delete `FindingNormalizationEvidence`**, which has zero references. | — |
| MODEL-11 | Store a `Box`, `y_stop`/`x_stop`, metrics onto `Box`, `frame_indices` alias, `**options` | **keep, reduced** | Keep: store a `Box`, `y_stop`/`x_stop` (UX-9), and the `**metadata` → `**options` rename. "Metrics onto `Box`" is withdrawn by Q5. The removal of the **`frame_indices` alias hits curation in 9 places** (`export.py:70`, `review.py:153,407`, `visualization.py:84-90,209`, `depth/inference.py:65,191`) and in its loader column key (`loading.py:261`), so it must be coordinated with curation. **Internal decision:** remove the alias in Phase 3 as planned (no stub). Curation renames to `source_frame_indices` first, and the change goes on the hand-off list for the curation session. | Curation must rename before Phase 3 |
| MODEL-12 | Move domain enums and anatomy out of `core/` | **drop** | Organization only. The moved names are root-exported (`ViewPosition`, `ImageModality`), so users see no difference. The non-root ones are frozen curation imports, and O-5 may delete the orientation/FOV enums outright. Revisit with CORE2-13's `Image` base class if it needs `imaging/values.py`. | Removes the ordering constraint "MODEL-12 before ALIGN-2" |
| MODEL-13 | One provenance rule: `sources` tuple everywhere, `MammogramImage.sources` | **keep, reduced** | CORE2 gives every entity `source_values`, with table and release provenance per segment. So `MammogramImage.sources` is redundant. Keep only the coercion fix (`source` is uncoerced on Patient, Exam and Finding). The `ImageLandmark.source` rename is moot under D3. | Phase 2 step 5.3 shrinks to a coercion fix |
| MODEL-14 | Consistent mutation verbs on `Patient` | **drop** | The plan relied on aliases, which the no-stub policy forbids, so renames would be pure breakage. MODEL-3's single setter covers the loader path. | — |
| MODEL-15 | Keyword-only constructors after the key | **keep, reduced** | The real trap is `Finding(acc, laterality, number)` (side and number swap), plus `Patient`'s 11 positional parameters. **Leave `RegionOfInterest` alone.** Cur. constructs it positionally at `translation/stages.py:367` and `annotation/transfer.py:239`, and its first three arguments are not a trap. | Removes the curation conflict in interop §7.3 |
| MODEL-16 | Document custom-binding-only pathology fields; anatomy enums → `CoercibleEnum` | **keep, reduced** | Under CORE2-7 these fields are views over named columns, so the docstring is the deliverable. Converting the anatomy enums to `CoercibleEnum` adds no capability; drop it unless a parser needs `coerce`. | — |

### 2.2 mammo-aligner interop (ALIGN)

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| ALIGN-1 | Total, DICOM-aware orientation parsing here | **superseded by CORE2-10 (Q-A3)** | Probe: MA `PatientOrientation.coerce` is already total and keeps `FL` codes. The alignment view reads raw store values (core-model-redesign §8.1), so the library needs no parser of its own. If a typed `image.patient_orientation` view stays, use MA's type (O-5). | No freeze work needed for `coerce` |
| ALIGN-2 | Bind orientation and FOV as fields with lossless raw siblings | **superseded by CORE2-6/CORE2-8** | The store is the raw sibling. Keep at most the typed `patient_orientation` (cur. reads it at `review.py:67`) and `fov_rotation`/`fov_horizontal_flip` views. **No `fov_origin` parser:** nothing consumes it, and its raw value is in the store. | — |
| ALIGN-2b | Bind `PixelSpacing`/`ImagerPixelSpacing` | **keep, reduced** | Real need: DS strings like `"['0.07', '0.07']"` are not directly usable, and both curation (`export.py:51-55`, its own spacing loader) and resampling consumers need them. As a `dicom_multi(2)` parser in CORE2-8, it needs no raw-sibling fields. | — |
| ALIGN-2c | Bind source `ImageLaterality`/`Laterality` | **drop** | Its only stated use is as the aligner's fallback, and the alignment view reads it from the raw store. An "upper-cased text" view adds nothing over `source_values`. | — |
| ALIGN-3 | Project the new columns | **keep, reduced** | Project only the parsed views that remain: `alignment_chest_wall`/`alignment_superior`, spacing, and orientation and FOV if kept. Other raw columns come through `source_columns=` (CORE2-9). | Smaller schema migration |
| ALIGN-4 | Document `source_view_position` and the stored-frame `height`/`width` | **keep** | Cheap, and it prevents real errors: the collapsed `view_position` loses LMO, FB and SIO. | — |
| ALIGN-5 | `IMAGE_DICOM_KEYWORDS`, `dicom_attributes()` | **drop** | Q-A6 dropped it, but **CORE2-9 still lists both**: strike them there. | CORE2-9 shrinks |
| ALIGN-6 | `Box.inclusive()`, `from_inclusive`, `inclusive_coordinates` | **keep, reduced** | It becomes the single Q8 covering function (§4). `inclusive_coordinates` repeats `source_coordinates` for loaded ROIs, and `from_inclusive` repeats `from_embed_coordinates`, so drop both. | Feeds Q8 and `realigned()` |
| ALIGN-7 | Deprecate `realign`/`resize` | **superseded by ALIGN-8** | No-stub policy. | — |
| ALIGN-8 | Remove `realign`/`resize`; frame convention | **keep, reduced** | Removal: no callers. A grep of cur. and the label pipeline finds no library `realign` or `resize` calls; cur.'s `.resize` is `cv2.resize`. Keep the convention "`None` = the image's stored pixel frame". Drop the `"dicom-pixel"` alternative (see §2.4). | — |
| ALIGN-9 | Recipe | **keep, reduced** | Two short snippets: `image.alignment.realign_image`/`realign_box`, and the scale/offset replacement that the migration row points to. No enum warning is needed: the library no longer hands its enums to MA. | — |
| ALIGN-10 | Optional interop test | **superseded by CORE2-10** | MA is a hard dependency, so this is an ordinary test. | — |
| ALIGN-11 | Move the matching metrics out | **superseded by ALIGN-8 (Q5)** | The "reference snippets downstream" half: **drop**. Cur. already owns `CanvasRoi.iou`/`containment`/`center_distance` with its own thresholds (`docs/architecture.md:107,117`), so snippets would be a third copy. | — |

### 2.3 Decisions in this area

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| D3 | Move landmarks and localization | **move → mammo-landmark-pipeline** | Out of scope by §0. The target directory exists and is empty. | Phase 0 step 3 as planned |
| D9 | Bind orientation and FOV | **superseded by CORE2-8** | Preserving the data is automatic under Q4. The typed views are ALIGN-2 (reduced). | — |
| Q5 | Remove `realign`, `resize` and the matching metrics; keep `centroid` | **keep** | Decided. `centroid` has no caller outside its own test (cur.'s `visualization.py:363` uses its own canvas ROI), but it is trivial and was decided. | — |
| Q8 | Shared ROI convention | **keep (decided 2026-11-24)** | The maintainer accepted the proposal in §4, answer 1. The canonical form is effectively settled already: cur. builds its geometry on lib `Box` (half-open floats; `geometry.py:43-136`) and labels its outputs `"half-open-v1"` (`export.py:127`). | I-9, ALIGN-6, CORE2-10 `realigned()` |
| `coordinate_frame_id` | Library field: unbound by default, projected, used internally only by D3 code | **keep, reduced** | Cur. needs it: it stamps `"image:<id>"` (`stages.py:373`, `transfer.py:244`), checks it (`stages.py:199,345`, `transfer.py:186`) and persists it (`persistence.py:34`). Q-A4's note is slightly off: the field is also bindable through `columns=` (`sources/embed/columns.py:108,126`, `imaging.py:298`) and appears in both tables. Keep it as a caller-defined label, documented as "None = stored pixel frame; the loader never sets it". **Settled internally:** the maintainer has no preference as long as it serves the systems. `realigned()` copies carry the target label. | Never stamp at load |

### 2.4 Core redesign items

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| CORE2-2 | Source-value store | **keep, reduced** | This is Q4 itself. Trim: drop `source_status()`, whose five states have no named consumer. Keep `raw`, `where` (identity spaces need it) and `by_segment` (conflicts). | — |
| CORE2-4 | Parser registry and scalar parsers | **keep** | Needed for views, and it absorbs D2 and LOAD-3. | — |
| CORE2-7 | Views materialized onto existing attributes | **keep** | Replaces MODEL-5 and LOAD-9 and keeps the constructors frozen for cur. | — |
| CORE2-8 | New parsers and views | **keep, reduced** | Parse only values that are not directly usable: `PixelSpacing`/`ImagerPixelSpacing`; orientation and FOV (MA types, O-5); `BreastImplantPresent` (YES/NO flag); and numeric `BodyPartThickness`, `CompressionForce`, `BitsStored`, `SeriesNumber` and `InstanceNumber`. **No parser** for `ProtocolName`, photometric interpretation, presentation intent, detector or device, source laterality, `FieldOfViewOrigin`, or `ContentTime`. `ContentTime` "lossless" is a reader issue: if pandas read it as a float, the padding is gone before the library sees it. Document `dtype=str` instead. MagView `loc`: parse only if the catalog codes it; otherwise it stays raw. | Fewer appended columns and migration rows |
| CORE2-10 | MA dependency, alignment view and columns, `ImageFrame`, `frame()`, `realign_pixels()`, `realigned()`, `"dicom-pixel"` | **keep, reduced (reshaped)** | Keep the dependency, `image.alignment`, the two projected columns and the INFO summary issue. Replace `ImageFrame`, `frame()` and `realign_pixels()` with **one** call that does the user's whole task: `image.realigned(pixels=None, target=None)` (API in §4, answer 3). Keep `roi.realigned(target)` for single ROIs. Drop `"dicom-pixel"` (Q-A4 withdrawn; it breaks the cur. check at `stages.py:199`). Drop the dependency on I-10 lineage. ROI geometry needs MA A6 (half-open boxes) or A4 (a public transform), so fractional ROIs realign exactly. | Unblocks CORE2-10 from I-10; needs MA A4 or A6 |
| CORE2-13 | `ImageStack`, `StackRule`, `FrameRef`, `locate_frame`, `Image` hierarchy, MR and US | **keep, reduced (V2 only)** | **Maintainer:** V1c has no multi-file images; its only multi-frame images are single-file DBTs. Siemens DBT appears only in the WIP V2 MG metadata, and MR only in the WIP V2 MRI metadata. So 0.4.0 needs no stacks. Design against the V2 column lists, which **the audit script prints** (a CORE2-0 extension). Smallest version: `ImageStack` = series-UID membership + `InstanceNumber` source order + `stack_id`, plus `locate_frame(sop_uid)` when a per-frame GSPS reference needs it. Defer the subclasses, `groups()`, `frame_index_space` and spill-down until the V2 columns show a need. | Post-0.4.0. CORE2-0 gains "print V2 MG and MRI columns" |

### 2.5 Phase and workstream steps about images and ROIs

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| Ph0 #15 / I-7 | ROI `source_path` ignores the image binding | **keep** | A real bug, reproduced by the lead. Fixing it at the source lets cur. drop its `rois.source_path` override (`loading.py:147`). | — |
| Ph1 UX-9 | Add `y_stop`/`x_stop` | **keep** | Removes the `y_max` meaning exclusive-stop trap (the CONTRIBUTING risk). | — |
| Ph1 I-8 | `load_embed(image_rois=False)` | **keep** | ROI regeneration makes this more important: cur. needs images without EMBED's old ROI collections. Under CORE2 the raw `ROI_coords` stays in the store anyway. | — |
| I-9 | EMBED image-row writer | **move → embed-roi-curation (stays there)** | `export.embed_record` already exists in cur. Only the covering rule moves here (Q8, §4). | — |
| I-10 | Typed ROI lineage `derived_from` | **move → embed-roi-curation** | Lineage describes curation's own outputs, not EMBED data. Cur. records it in `metadata` and in its versioned result document. Revisit only if the regenerated EMBED tables carry a lineage column; then it is a store column plus a parser. | Frees CORE2-10 |
| I-11 | `FrameProvenance` vocabulary | **keep, reduced** | A `Literal` annotation plus documentation is enough. A `str` enum would also work with cur.'s string comparisons, but there is no need for a class. | — |
| C-CURATION text | `ProtocolName`/`ContentTime` lossless | **drop** | Preserved by the store (Q4). See CORE2-8 on the reader-side caveat. | — |
| C-CURATION | Label `acquisition_group_id` as derived output | **drop** | Under Q4 it is just a stored raw V1c column with no parser and no view, so there is nothing to label. Add a one-line note in the column reference. | — |
| Ph2.6 UX-6 (images) | `dbt_form`, `view_modification`, `recovered_*` columns | **keep** | These parse EMBED codes (Q5 lead view). The label pipeline already relies on the exam-level `imaged_laterality`. | — |
| Interop §7.3 guard | Smoke test of the curation surface | **keep** | Cheap, and it catches real hazards: cur. persists `Box` by module path (`persistence.py:81`) and rebuilds ROIs with `RegionOfInterest(**doc)` over 14 named fields (`persistence.py:25-53`). | Guards MODEL-11/15 |
| MA suggestions A1–A5 | Changes for mammo-aligner | **move → mammo-aligner (reduced)** | A1 and A2 (unwrapping foreign enums, NA handling) are moot: the library feeds raw store values. A3 (clip) is moot: clipping stays in cur. (Q-A2). Keep A4 (public `transform`) and A5 (tags or PyPI). **Add A6:** support half-open float boxes in `realign_box`, so neither `realigned()` nor cur. needs an inclusive round trip for fractional ROIs. | `realigned()` can drop its "fractional raises" limit |

## 3. Move items (for the lead)

| Item | Destination | What moves |
|---|---|---|
| D3 | mammo-landmark-pipeline | `imaging/landmarks.py` in full; continuous anatomy and the quantizers; the image `landmarks` field, `add_landmark` and `breast_geometry`; the coordinate-system doc |
| I-9 | embed-roi-curation (already there) | The row writer `export.embed_record`. Only the covering function comes here (Q8). |
| I-10 | embed-roi-curation | ROI lineage stays in cur.'s metadata and result documents |
| MA A4, A5, new A6 | mammo-aligner | A public `transform`; stable tags or PyPI; half-open float boxes in `realign_box` |

## 4. Maintainer answers (2026-11-24) and resulting decisions

1. **Q8: accepted.**
   - **Canonical form:** a continuous half-open `Box` in the image's stored
     pixel frame, in both libraries. This was already true in practice:
     cur. uses lib `Box` for all its geometry and labels its outputs
     `half-open-v1`.
   - **Conversion:** one function converts to EMBED's inclusive integers. It
     uses cur.'s `export.inclusive_box` rule:
     - snap values within 1e-9 of an integer;
     - floor the starts, and take ceil(stop) − 1 for the stops;
     - clamp to the image;
     - raise on empty or outside boxes.
   - **Placement:** the function lives next to `from_embed_coordinates`, and
     cur. imports it.
   - **Test:** load → write round-trips every integer EMBED box.
   - **Clamping:** happens only in this export function, as format
     conformance.
   - There is no row writer here.
2. **`coordinate_frame_id`: settled internally.** The maintainer has no
   preference as long as it serves the systems. Keep it, because cur.
   depends on it:
   - `None` means the stored pixel frame;
   - the loader never stamps it;
   - `realigned()` copies carry the target frame's label.
3. **Re-align for images.** The goal is that a user can see an image's
   alignment and then put the image and its annotations into a chosen
   orientation easily.
   - **The earlier recommendation fell short of that goal.** It exposed
     `image.alignment` plus `roi.realigned()` and left three gaps:
     - the user had to call the aligner object for the pixels;
     - they had to loop over the ROIs themselves;
     - they had to work out the target-frame shape and pixel spacing (a
       quarter turn swaps both).
   - **Revised API (CORE2-10):**

   ```python
   image.alignment             # mammo_aligner.Alignment; str() reads "chest wall left, superior top"
   image.alignment.is_known    # False -> realigned() raises AlignmentUnknownError (ValueError)

   view = image.realigned(pixels, target=None)   # target defaults to the reference alignment
   view.pixels         # NumPy view (2D, or DBT (frames, rows, cols)); None if pixels not given
   view.rois           # tuple of unregistered RegionOfInterest copies, half-open, in the target frame,
                       # coordinate_frame_id = target label, frame indices unchanged
   view.shape          # (height, width) in the target frame
   view.pixel_spacing  # spacing in the target frame (swapped on a quarter turn), or None
   view.alignment      # the target

   roi.realigned(target=None)   # one ROI, same rules
   ```

   - **The library computes no transform itself.**
     - Pixels go through `Alignment.realign_image`.
     - Boxes go through mammo-aligner, using new suggestion A6 (half-open
       float boxes in `realign_box`) or A4 (a public `transform`).
     - Without either, fractional ROIs would need an inclusive round trip,
       which is lossy.
   - **Error handling:** an unknown alignment raises one error that names
     the image and the inputs it lacked. The library does not guess.
   - **Projection:** `alignment_chest_wall` and `alignment_superior` let
     table users filter images by orientation.
4. **O-5: accepted.**
   - Drop the library's `PatientOrientation`, `OrientationDirection`,
     `FovRotation` and `FovHorizontalFlip`.
   - Typed views use mammo-aligner's types, and raw values stay in the
     store.
   - Sequence it after cur.'s cutover. Cur. still imports these types
     (`translation/alignment.py:7-11`).
5. **Stacks and multi-file images.** V1c has no multi-file images. Its only
   multi-frame images are single-file DBTs. Siemens per-frame DBT is only in
   the WIP V2 MG metadata, and MR only in the WIP V2 MRI metadata.
   - **Consequence:** 0.4.0 needs no `ImageStack`.
   - **New CORE2-0 task:** the audit script prints the V2 MG and MRI column
     lists.
   - CORE2-13 is then designed against those lists.
6. **The `frame_indices` alias: settled internally.** Remove it in Phase 3
   with no stub. The curation session renames its 9 uses and its loader key
   to `source_frame_indices` first. This goes on the curation hand-off list.

**Remaining for the lead:**
- Add the V2 column-list step to CORE2-0.
- Add A6 (half-open boxes) to the mammo-aligner suggestions.
- Relay the `frame_indices` rename and the O-5 type removal to the curation
  session.
