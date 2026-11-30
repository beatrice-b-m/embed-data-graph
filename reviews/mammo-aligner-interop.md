# Interop assessment: embed-data-graph ↔ mammo-aligner

Read-only assessment of `main` at `0b2a84f` against
[`mammo-aligner`](https://github.com/beatrice-b-m/mammo-aligner) v0.3.0
(`a6f154e`), written 2026-11-23. It extends roadmap §0, D9 and workstream C in
[README.md](README.md). Probes ran on synthetic rows with
`uv run --frozen python` (Python 3.13), with mammo-aligner imported from a
scratch clone. No source, test or plan file was changed.

**Revision 2.** This revision applies the maintainer's scope definition, now
§0 of the plan:

- **In scope:** presenting what EMBED contains. That means loading it,
  parsing values into cleaner types and linking objects.
- **Out of scope:** processing that derives new features from EMBED content,
  including alignment and transforms.

The changes from revision 1:

- the affine `realign`/`resize` and the ROI matching helpers are classified
  and moved out (§5.4);
- the bindings now explicitly cover pixel spacing and the source laterality
  attributes;
- ALIGN-7 and ALIGN-8 were rewritten, and ALIGN-11 was added.

**Revision 3 (maintainer direction).** `embed-roi-curation` is being refactored
on its `minimal-refactor` branch. Until that refactor is done, **nothing this
library exposes to it may break.**

- **Deferred:** ALIGN-7, ALIGN-8, ALIGN-11, the §5.4 classification, and
  ALIGN-1's change to `PatientOrientation.coerce`. They will be revisited
  afterwards, together with the question of what belongs here and what belongs
  downstream.
- **Constrained:** ALIGN-1 is now additive only.
- **New:** §7 lists the surface that the curation notebooks use, and the plan
  items that touch it.

## 1. Summary and recommendation

**What mammo-aligner needs.** For one image, it needs six metadata values and
the stored image size:

- `PatientOrientation`
- `ImageLateralityFinal`
- `ViewPosition` (as source text)
- `Manufacturer`
- `FieldOfViewRotation`
- `FieldOfViewHorizontalFlip`
- `Rows` and `Columns`, for boxes in pixel coordinates

From these it computes an `Alignment`, which says which edge holds the chest
wall and which holds the superior side. It then flips or transposes pixel
arrays, points and inclusive boxes into a reference frame.

**What the library supplies today.** It binds laterality, the source view
text, manufacturer, `Rows` and `Columns`. It does not bind
`PatientOrientation` or the FOV columns. The image adapter drops them without
an issue (probe A), so a consumer cannot feed the aligner from a graph today.

**The real risks are silent wrong answers, not missing columns.** The
probes found four:

1. Passing the library's enum objects (`Laterality.RIGHT`, `FovRotation.NONE`,
   a `PatientOrientation` instance) into mammo-aligner gives **UNKNOWN or a
   half-known alignment, with no error** (probe B1).
2. Passing the library's canonical **exclusive-stop** ROI coordinates where
   mammo-aligner expects **inclusive** maxima shifts a flipped box by one pixel,
   again with no error (probe B3).
3. The coerced `view_position` collapses `LMO`, `FB`, `SIO`, `CV`, `XCCM` and
   other views to `UNKNOWN`. The FOV fallback then fails (probe B1).
4. The library's own `RegionOfInterest.realign(scale_x=-1, offset_x=W)` returns
   an inverted box with negative width and area (probe A).

**Recommendation: plain values at the boundary, no shared types and no
dependency in either direction.**

- **Bind and keep raw values.** Bind the four D9 columns with **lossless
  raw-value fields** next to the typed ones. Project them into
  `graph.table("images")` as plain DICOM-encoded values (ALIGN-1 to ALIGN-4).
- **Publish a mapping to DICOM keywords.** Add one dependency-free mapping
  from `images` table columns and image fields to DICOM keywords, plus
  `MammogramImage.dicom_attributes()`. Then
  `Alignment.from_metadata(image.dicom_attributes())` works, and so does
  `from_metadata` on a renamed table row (ALIGN-5).
- **Make the inclusive ROI form explicit** on `Box` and `RegionOfInterest`
  (ALIGN-6).
- **Bind pixel spacing and the source laterality attributes** with raw and
  parsed values, so that every attribute an orientation tool or its consumer
  needs is on the graph (ALIGN-2b, ALIGN-2c).
- **Coordinate transforms and ROI matching metrics (deferred).** Under §0,
  `RegionOfInterest.realign`/`resize` are transforms, and `iou`,
  `intersection_area`, `containment_ratio` and `center_distance` derive
  relations between ROIs, so they read as downstream processing (§5.4). The
  maintainer will decide where they belong after the `embed-roi-curation`
  refactor. Until then they stay unchanged (§7; ALIGN-7, ALIGN-8 and ALIGN-11
  are deferred).
- **Freeze the surface `embed-roi-curation` uses** until its refactor lands.
  §7 lists that surface and the plan items that touch it, notably MODEL-15
  (the ROI constructor is called positionally) and MODEL-12 (imports from
  `core.primitives`).
- **Keep the presentation of a single box.** The coordinates,
  inclusive/exclusive forms, `height`, `width` and `area` stay in scope
  (ALIGN-6).
- **Leave orientation logic in mammo-aligner.** The library should not compute
  alignments or transform ROIs into the aligned frame (§5.2). The worked
  example lives in docs, and an optional interop test guards it (ALIGN-9,
  ALIGN-10).

**Do not add an `embed-data-graph[aligner]` extra.**

- mammo-aligner requires Python ≥3.10, and this library supports 3.9.
- Neither package is on PyPI, so an extra would carry a git direct reference.
- An extra would buy only an import, because the contract is plain values.

## 2. mammo-aligner API summary

**Packaging.** `mammo-aligner` 0.3.0 is Apache-2.0, built with `uv_build`, and
requires Python ≥3.10. It has **no runtime dependencies**. NumPy is used only
in tests and as the expected array type. pandas and pydicom are only in the
`validation` group. It is installed from git (`@v0.3.0`) and is not on PyPI. It
ships `py.typed`. The root exports are `Alignment` and `Edge`.
`mammo_aligner.metadata` holds the parsers, which are public by path but not
exported.

**Scope.** It works on metadata, pixel arrays and coordinates. It infers
orientation from metadata and realigns arrays (`realign_image`, which returns
a view and does no copying or resampling), points and boxes. It does no
loading, spacing, cropping, intensity work or windowing. Its AGENTS.md
excludes dataset loaders.

### Inputs

| Input (attribute name read by `from_metadata`) | Accepted forms | Parsed to | Malformed or missing |
|---|---|---|---|
| `PatientOrientation` | DICOM multi-value `"A\\R"`, EMBED literal `"['A', 'R']"`, a list or tuple of two strings, pydicom `MultiValue` | `metadata.PatientOrientation(row: str, column: str)`. Each component must match `[APRLHF]{1,3}`, else `""`. Only the **first letter** is used. | `("", "")` → unknown. Never raises. |
| `ImageLateralityFinal`, then `ImageLaterality`, then `Laterality` | `"L"`/`"R"`/`"LEFT"`/`"RIGHT"`, any case | `Laterality` {LEFT, RIGHT, UNKNOWN} | UNKNOWN, which is needed only for plain L/R orientation components (CC-type views) |
| `ViewPosition` | free text, stripped and upper-cased | `ProjectionSide`: STANDARD for {CC, XCCL, XCCM, CV, CCID, RL, RM, MLO, MLOID, ML, MLID, AT, TAN, ISO}, REVERSE for {LM, LMO, LMID, FB, SIO} | UNKNOWN → FOV path unknown |
| `Manufacturer` | free text; substring `HOLOGIC`/`LORAD`, or `GE`, `GE …` | `Manufacturer` {HOLOGIC, GE, UNKNOWN} | UNKNOWN → FOV path unknown |
| `FieldOfViewRotation` | number or numeric text | `FovRotation` {NONE=0.0, FULL=180.0, UNKNOWN}. 90 and 270 → UNKNOWN. | unknown |
| `FieldOfViewHorizontalFlip` | `YES`/`NO`/`Y`/`N`/`TRUE`/`FALSE`/`1`/`0` | `FovHorizontalFlip` {YES, NO, UNKNOWN} | unknown |
| `ImageOrientationPatient` and functional groups (`SharedFunctionalGroupsSequence`, `PerFrameFunctionalGroupsSequence`, `FrameLaterality`, …) | pydicom sequences or dicts | fallback for DBT objects that lack top-level orientation | — |
| `size=(height, width)` on `realign_point` and `realign_box` | two positive integers (numpy ints pass) | pixel-index mode | `None` means proportional mode (0–1, measured to pixel centres) |

`from_metadata(record)` accepts anything with `.get` (a dict or pandas row) or
attributes (a pydicom `Dataset`). It skips `None`, NaN and blank strings when
it looks for a value. It does **not** skip `pd.NA` or the text `"UNKNOWN"`.
The fallback order is:

1. Patient Orientation, from the top level, the frame groups, or direction
   cosines;
2. FOV.

### Outputs

- `Alignment(chest_wall: Edge, superior: Edge)`. `Edge` is one of `left`,
  `right`, `top`, `bottom` or `unknown`. For CC-type views, `superior` holds the
  **lateral** edge.
- `Alignment.reference()` is chest wall left, superior top. `is_known` and
  `is_reference` are flags.
- `_transform(target)` returns `(transpose, flip_x, flip_y)`, applied in that
  order. It is private.
- `realign_image(arr, target=None)` works on the last two axes, so it handles
  DBT `(frames, rows, cols)`. A quarter turn swaps the shape.
- `realign_point((y, x) | seq, size=…, target=…)` and
  `realign_box((y_min, x_min, y_max, x_max) | seq, size=…, target=…)`:
  - boxes are **inclusive**;
  - coordinates are `(y, x)`;
  - in pixel mode, values must be whole numbers in `[0, n-1]`, else
    `ValueError`, and a flip maps `v → n-1-v`;
  - in proportional mode, a flip maps `v → 1-v`.
- Every inverse is the same call made from the reference side with
  `target=alignment`.
- Unknown alignments raise only when you try to realign.

## 3. Attribute mapping

"Current" is what loads today. "Proposed" is the binding below (ALIGN-n).
Field and column names are suggestions.

| EMBED V1c column (DICOM keyword) | EMBED value form | Library today | Proposed field / `images` column | mammo-aligner input |
|---|---|---|---|---|
| `PatientOrientation` (0020,0020) | string; Python-literal list such as `"['A', 'L']"`. The aligner's tests list observed components such as `A R P F FL H`. The catalog leaves it unmapped and unannotated. | **dropped.** The field `patient_orientation` exists but has no semantic binding in `DEFAULT_COLUMNS["images"]`. `PatientOrientation.coerce` raises on `"A\\R"`, NaN, `[]` and one-element values, and maps unknown codes like `PL` to UNKNOWN. | `source_patient_orientation: Optional[str]` (raw text, stripped) + `patient_orientation: Optional[PatientOrientation]` (typed; None when unparseable, with a `value_parse` issue). Columns: `patient_orientation_row`, `patient_orientation_column` (DICOM codes as text), plus `source_patient_orientation`. | `PatientOrientation` (`from_orientation(orientation=…)`) |
| `ImageLateralityFinal` | `L`/`R`, or null | `laterality: Laterality` (B and UNKNOWN possible); projected as `"L"`/`"R"`/`"UNKNOWN"` | unchanged | `ImageLateralityFinal` (pass `.value`) |
| `ImageLaterality`, `Laterality` | DICOM source attributes, not reconciled with each other | **dropped** | **Bind (ALIGN-2c)** as `source_image_laterality: Optional[str]` and `source_series_laterality: Optional[str]`, raw text, with no precedence rule (EMBED asserts none). Columns of the same names. | aligner fallback (`ImageLaterality`, `Laterality`) |
| `ViewPosition` | free text (CC, MLO, XCCL, LMO, FB, SIO, CV, …, sometimes with trailing spaces) | `view_position` (collapsed to 6 members) + `source_view_position` (upper, stripped) | unchanged. Document `source_view_position` as **the** value to pass to orientation tools. | `ViewPosition` (**pass `source_view_position`**) |
| `Manufacturer` | free text (`HOLOGIC, Inc.`, `GE MEDICAL SYSTEMS`, …) | `manufacturer: str` | unchanged | `Manufacturer` |
| `FieldOfViewRotation` (0018,7032) | double (degrees) | **dropped** | `fov_rotation_degrees: Optional[float]` (raw, lossless: keeps 90/270) + `fov_rotation: Optional[FovRotation]` (derived property or field). Column `fov_rotation_degrees` (Float64). | `FieldOfViewRotation` (pass the float) |
| `FieldOfViewHorizontalFlip` (0018,7034) | string `YES`/`NO` | **dropped** | `fov_horizontal_flip: Optional[FovHorizontalFlip]`; the raw text is kept if it is not `YES`/`NO`. Column `fov_horizontal_flip` (`"YES"`/`"NO"`/`"UNKNOWN"`/NA). | `FieldOfViewHorizontalFlip` |
| `FieldOfViewOrigin` (0018,7030) | string (DS pair in detector coordinates) | **dropped**; no type in either library | `fov_origin: Optional[Tuple[float, float]]` with raw text `source_fov_origin`. Columns `fov_origin_row`, `fov_origin_column`. | not used (bind per §0) |
| `Rows`, `Columns` | double | `height`, `width` (Int64) | unchanged. Document them as the **stored-frame** shape. | `size=(height, width)` |
| `ImagesInAcquisition` | double (DBT frames) | `frame_count` (DBT only) | unchanged | not used; `realign_image` handles any leading axes |
| `ROI_coords` | nested list of **inclusive** `[y_min, x_min, y_max, x_max]` in stored-pixel coordinates; may be out of bounds (guardrail `roi-coordinate-bounds`) | `coordinates` (exclusive stops, +1) + `source_coordinates` (inclusive) + `source_coordinate_convention="inclusive_maxima"`; projected as `y_stop`/`x_stop` and `source_y_max`/`source_x_max` | add `Box.inclusive()` / `RegionOfInterest.inclusive_coordinates` (ALIGN-6) | `realign_box(box, size=…)`, inclusive |
| `ROI_frames` | frame-index list | `source_frame_indices` | unchanged; realignment leaves frame order alone | — |
| `PixelSpacing`, `ImagerPixelSpacing` | DS pair (row spacing, column spacing in mm); the catalog maps both directly to `image.pixel_spacing` | **dropped** | **Bind (ALIGN-2b):** `pixel_spacing: Optional[Tuple[float, float]]` and `imager_pixel_spacing: Optional[Tuple[float, float]]`, kept as two separate fields because their DICOM meanings differ, plus raw text siblings. Columns `pixel_spacing_row`, `pixel_spacing_column`, `imager_pixel_spacing_row`, `imager_pixel_spacing_column` (Float64, mm). Values are in the **stored frame**; a transpose by the consumer swaps them. | not used ("left to your pipeline"), but consumers of the aligner need it |
| `ImageOrientationPatient`, functional groups | not in V1c | — | out of scope (no EMBED column) | DBT fallback when reading DICOM directly |

## 4. Mismatches and risks

### 4.1 Duplicated types (same values, different classes)

| Concept | embed-data-graph | mammo-aligner | Agreement |
|---|---|---|---|
| Laterality | `core.primitives.Laterality` {L, R, B, UNKNOWN}; accepts `LT`/`RT`/`BOTH` | `metadata.Laterality` {L, R, UNKNOWN} | Values agree. `B` becomes UNKNOWN in the aligner, which is correct. |
| Patient orientation | `PatientOrientation(row: OrientationDirection, column: OrientationDirection)`. Closed enum of 10 codes. **Raises** on bad syntax or arity. Parses literal strings only. | `PatientOrientation(row: str, column: str)`. Any `[APRLHF]{1,3}`. Never raises. Parses backslash, literal and sequences, and derives from cosines. | **Same axis semantics**: `row` is the +x (increasing column index) direction and `column` is +y. Parsing and value sets **disagree**. |
| FOV rotation | `FovRotation` {0.0, 180.0, UNKNOWN} | identical | Agree. Both are lossy for 90/270. |
| FOV flip | `FovHorizontalFlip` {YES, NO, UNKNOWN} with the same aliases | identical | Agree |
| View | `ViewPosition`, 6 members, regex on word boundaries | `ProjectionSide` (standard/reverse) over 19 view codes | Different purposes. The library's coerced value **loses** what the aligner needs. |
| Box | `Box(y_min, x_min, y_stop, x_stop)`, **exclusive**, float | `Box = Tuple[4]`, **inclusive**, `(y, x)` | Same axis order. **Bounds disagree by one.** |

The aligner's metadata types are close copies of this library's. They drifted
in the useful direction: the aligner parses DICOM backslash values and never
raises. Neither side imports the other.

### 4.2 Silent failures at the boundary (probe B)

| Call | Result | Expected |
|---|---|---|
| `from_orientation(PatientOrientation.coerce("['A','L']"), Laterality.RIGHT)` | unknown/unknown | reference |
| `from_orientation(po.as_tuple(), Laterality.RIGHT)` | **chest wall left, superior unknown** (half-known) | reference |
| `from_orientation(po.as_tuple(), Laterality.RIGHT.value)` | reference ✓ | |
| `from_fov(FovRotation.NONE, FovHorizontalFlip.YES, Laterality.RIGHT, "CC", "HOLOGIC, Inc.")` | unknown | left/top |
| `from_fov(…, ViewPosition.coerce("LMO").value, …)` | unknown | `"LMO"` gives right/top |
| `from_orientation(("P", "UNKNOWN"), "L")`: the library's `as_tuple()` with an unknown component | chest wall right, superior unknown (the `"UNKNOWN"` text is read as ""; correct by accident) | — |
| `Alignment.from_metadata(images_table_row)` (snake_case) | unknown | needs DICOM keywords |
| `realign_box(roi.coordinates, size)` (exclusive fed as inclusive) | `(10, 3286, 31, 3307)` | `(10, 3287, 30, 3307)` |

**Why.** mammo-aligner's `coerce` tries `cls(value)` and then
`str(value).upper()`. A foreign enum member stringifies to `"LATERALITY.RIGHT"`,
so it becomes UNKNOWN. This is the main argument for exchanging **plain
values** and for an explicit adapter surface (ALIGN-5). A mammo-aligner change
that accepts any `Enum` by its `.value` would also close it (§6 Q-A3).

### 4.3 Data the library would lose if it bound the columns with today's types

- **`PatientOrientation.coerce` raises.** The adapter would have to catch the
  error, and the raw value would be lost. DICOM `A\R` (pydicom and DICOM-sourced
  CSVs), NaN and malformed arity all raise.
- **`OrientationDirection` is closed.** Valid DICOM codes outside its 10
  members (for example `AL`, `PR`, and 3-letter oblique codes) become UNKNOWN,
  but mammo-aligner can use them because it reads the first letter.
- **`FovRotation` drops 90 and 270.** DICOM allows 0/90/180/270. Neither
  library handles a quarter turn from FOV today, but §0 says the value must
  not be lost.
- **`ViewPosition` collapses** 10+ EMBED view codes to UNKNOWN. This is
  mitigated, because `source_view_position` is kept.
- **Missing values project as `"UNKNOWN"`.** The `images` table projects a
  missing laterality as the text `"UNKNOWN"`, not NA (probe C), and the
  aligner's `_field` treats that as present. Today it is harmless, because
  the source laterality columns are not bound, so there is nothing to fall back
  to. It matters if ALIGN-5's keyword mapping emits `UNKNOWN` values: the
  mapping should **emit `None`** for UNKNOWN.

### 4.4 ROI geometry

- **Inclusive vs exclusive.**
  - EMBED and the aligner use inclusive maxima.
  - The library's canonical form, `Box`, the `rois` table `y_stop`/`x_stop`
    columns and `RegionOfInterest.coordinates` use exclusive stops.
  - `source_coordinates` keeps the inclusive EMBED form, but only for ROIs
    built by `from_embed_coordinates`. Hand-built ROIs have no inclusive form,
    and `y_stop - 1` is valid only for integer stops.
  - Exclusive half-open boxes flip with `n - v` (swap min and stop). Inclusive
    boxes flip with `n - 1 - v`. Both are correct in their own convention, and
    mixing them is a silent off-by-one.
- **Out-of-bounds boxes.**
  - The EMBED guardrail says residual out-of-bounds boxes exist and may be
    clipped.
  - mammo-aligner raises `ValueError` on any of them, and on a whole-image
    exclusive box such as `(0, 0, 4096, 3328)`.
  - The library's `validate` already reports `roi_bounds`.
  - Clipping is a consumer decision. A `clip=` option could live in the
    aligner (§6 Q-A2), but not in this library's loader: loading keeps source
    values.
- **The affine `realign`/`resize` is unsafe for flips (probe A).**
  `realign(scale_x=-1, offset_x=W)` returns `(10, 3308, 31, 3287)`, with width
  −21 and area −441. If the coordinates were normalized (min/stop swapped),
  they would equal the aligner's exclusive result exactly: `(10, 3287, 31,
  3308)`. Transposes cannot be expressed at all.
- **Name collision.** In mammo-aligner, "realign" means reorienting by
  flip/transpose. Here it means scale plus translate. MODEL-11 plans to "fold
  `resize` into `realign`", which would fix the confusing name as the canonical
  verb. Under §0 the question goes away: both methods are transforms, which
  are out of scope, and they move out (§5.4).
- **Frame labels.** `coordinate_frame_id` exists on both `MammogramImage` and
  `RegionOfInterest` and is "caller-defined". No convention says that loaded
  EMBED ROIs are in the **stored DICOM pixel frame**. Without one, a consumer
  who stores aligned boxes back on the graph cannot tell the two frames apart.
- **Image size in the new frame.** After a quarter turn, `(height, width)`
  swaps. The library's `height`/`width` describe the stored frame. That is
  correct, but it should be documented, along with the fact that `PixelSpacing`
  swaps too.

### 4.5 Roadmap interactions

| Plan item | Interaction | Verdict |
|---|---|---|
| D9 / C1 | These are the alignment inputs. Today's D9 text says "coerce the values with the existing `PatientOrientation`, `FovRotation` and `FovHorizontalFlip` types". Done literally, that loses data (§4.3) and makes the adapter raise. | **Amend:** keep raw values, and make orientation parsing non-throwing (ALIGN-1, ALIGN-2). |
| C2 (open, Q4) | If the decision is an opt-in passthrough into `metadata`, consumers could reach `PatientOrientation` through it. But they would get raw text under EMBED column names, with no types, and that is not a substitute for D9. | Independent. D9 binds regardless of the C2 decision. |
| MODEL-2 (reversed) | Consistent | — |
| MODEL-12 (image enums → `imaging/values.py`) | No conflict: the aligner imports nothing from here. Move `PatientOrientation`, `OrientationDirection`, `FovRotation` and `FovHorizontalFlip` with the other image enums, keeping re-exports. Do it **before** ALIGN-1/2 add fields, so the bindings import from the final home. | Compatible. Order MODEL-12 before ALIGN-2 if both are in Phase 2; otherwise ALIGN lands in Phase 1 against `core/primitives.py` and MODEL-12 moves it. |
| MODEL-11 (store a `Box`, geometry on `Box`, fold `resize` into `realign`) | Under §0, `realign`/`resize` are transforms and the matching helpers are derived features. Moving them onto `Box` would re-home out-of-scope code. Folding into a verb named `realign` would also cement the collision. | **Amend:** `Box` gets only single-box presentation (coordinates, inclusive/exclusive forms, `height`, `width`, `area`). Transforms and matching metrics are deprecated and moved out (§5.4, ALIGN-7, ALIGN-8, ALIGN-11). |
| UX-9 (`y_stop`/`x_stop`; remove `y_max`/`x_max`) | Good for interop: it removes the misleading "max". The inclusive accessor in ALIGN-6 must not reintroduce `y_max` with a new meaning (the plan already forbids that). | Compatible; use the name `inclusive()`/`inclusive_coordinates`. |
| D3 (move landmarks and localization out) | Consistent. Orientation-dependent geometry belongs with consumers or mammo-aligner. The moved `docs/mammography-breast-coordinate-system.md` refers to "resolve from image-orientation metadata". Point that sentence at mammo-aligner in the moved copy. | Compatible. |
| TAB-5 (declarative column spec, generated docs) | The DICOM-keyword mapping (ALIGN-5) belongs in the column spec as a `dicom_keyword` attribute, so the docs and the mapping cannot drift. | Prefer ALIGN-5 after TAB-5, with an interim constant if needed. |
| UX-8a (JSON-safe `to_dict`) | New tuple and enum fields must go through `plain_value`. | Follow the existing pattern. |
| Python 3.9 floor | Rules out a hard or extra dependency on the aligner (≥3.10). | Plain-value contract. |

## 5. Proposed design

### 5.1 Principles

1. **Plain values are the contract.** The library exposes DICOM-encoded plain
   values: `"L"`, `("A", "FL")`, `180.0`, `"YES"`, the source view text, and
   integer sizes. Every typed field has a lossless raw sibling, or the typed
   value can be rebuilt exactly. mammo-aligner keeps accepting plain values.
   Neither library imports the other.
2. **Expose every alignment-relevant attribute EMBED has, raw and parsed.**
   That covers orientation, FOV, laterality (final and source), view (typed
   and source text), size, and pixel spacing. Parsing into types is in scope;
   deriving an alignment from them is not.
3. **Each side owns its types.** The library's orientation and FOV types are
   for representation, validation and projection. The aligner's types are for
   inference. Sharing them would force a dependency across the 3.9/3.10 split
   and couple two release cycles to save about 60 lines. The interop test in
   ALIGN-10 replaces sharing as the guard against drift.
4. **No orientation computation or coordinate transforms here** (§0 out of
   scope). The library does not compute an `Alignment`, does not store an
   "aligned" image, and does not transform ROIs into any other frame: not
   aligned, not resized, not cropped. The library can still carry ROIs that a
   consumer supplies in another frame, labeled through `coordinate_frame_id`.
   Carrying them is representation, not processing.
5. **Bounds are explicit at every exit.** Any API that hands out four ROI
   numbers says whether they are inclusive or exclusive in its name.

### 5.2 Answers to the specific questions

- **Which columns, types and table columns:** see §3. The minimum to feed the
  aligner entirely from a graph is `PatientOrientation`, `FieldOfViewRotation`
  and `FieldOfViewHorizontalFlip` (new), plus the existing `laterality`,
  `source_view_position`, `manufacturer`, `height` and `width`. Under the
  "load everything" scope, also bind:
  - `FieldOfViewOrigin`;
  - `PixelSpacing` and `ImagerPixelSpacing`, which consumers need once they
    resample;
  - the source `ImageLaterality` and `Laterality`, which are the aligner's
    fallback. Probe D (below) shows that after ALIGN-1 to
  ALIGN-5 both the object path and the table path reach the aligner with no
  table reload and no DICOM read.
- **Shared types:** none (principle 2).
  - **Rejected `[aligner]` extra:** the Python floor conflicts, the git direct
    reference would block a future PyPI release, and it would only provide an
    import.
  - **Rejected adapter module in this library** (`embed_data_graph.interop.aligner`
    importing mammo-aligner): it is the same dependency problem.
  - **Rejected aligner-side EMBED adapter:** it is out of the aligner's stated
    scope.
  - **Chosen:** a dependency-free keyword mapping plus a documented recipe
    (ALIGN-5, ALIGN-9).
- **An alignment-aware ROI path:**
  - **not in this library.** mammo-aligner's `realign_box` already does it
    with the right bounds.
  - **This library's part** is to hand out boxes in the convention the aligner
    expects (ALIGN-6) and to define how an aligned-frame ROI is labeled
    (ALIGN-8).
  - **Batch helpers** that realign every ROI in a `Selection` belong in a
    consumer, such as the label pipeline.
- **`realign` and `resize`:** these are out of scope under §0. They transform
  EMBED coordinates into a frame that EMBED does not describe. §5.4 classifies
  them, with the ROI matching helpers, and says where each should live.

### 5.3 Roadmap additions

◆ marks an observable change (migration row and golden-test diff), as in §5.
Effort: S < ½ day, M ≈ 1–2 days.

| ID | Phase | ◆ | Effort | Change |
|---|---|---|---|---|
| **ALIGN-1** | 1 (with C1, before ALIGN-2) | ◆ additive | S | **Add DICOM-aware orientation parsing without changing `coerce`.** `embed-roi-curation` catches `coerce`'s `ValueError` to report "Missing or malformed PatientOrientation" (§7), so `coerce` keeps raising. Add a non-throwing `PatientOrientation.parse(value) -> Optional[PatientOrientation]` for the loader. It accepts DICOM backslash text (`"A\\FL"`), literal lists and sequences. Missing values and NaN return `None`. Malformed input returns `None`, and the raw text is kept in `source_patient_orientation`. Teaching `coerce` the backslash form only accepts input that it rejects today, so it is additive. Making `coerce` non-throwing is **deferred** (§7). Widen `OrientationDirection` from a closed 10-member enum to a validated code: keep the members, add `PatientOrientation.row_code`/`column_code: str` that keep any `[APRLHF]{1,3}` code, and project those. The behavior change is that inputs which used to raise now coerce. Update `tests/model/test_primitives.py:84`. |
| **ALIGN-2** | 1 (C1) | ◆ additive | M | **Bind D9's four columns** in `DEFAULT_COLUMNS["images"]` with the semantic names `patient_orientation`, `fov_rotation`, `fov_horizontal_flip` and `fov_origin`. New `MammogramImage` fields:<br>• `source_patient_orientation: Optional[str]`<br>• `fov_rotation_degrees: Optional[float]`<br>• `fov_horizontal_flip: Optional[FovHorizontalFlip]`<br>• `fov_origin: Optional[Tuple[float, float]]`<br>Typed accessors:<br>• `patient_orientation` (an existing field, now populated);<br>• `fov_rotation -> FovRotation`, derived from degrees, so 90 and 270 survive as raw values.<br>On parse failure, emit a `value_parse` WARNING (LOAD-3 shape) and keep the raw value. NumPy-style docstrings, `to_dict` keys, and tests through `load_embed` for every value form in §3 (literal, backslash, NaN, 90°, `"YES"`/`"NO"`). |
| **ALIGN-2b** | 1 (C1) | ◆ additive | S | **Bind pixel spacing.** `PixelSpacing` → `pixel_spacing` and `ImagerPixelSpacing` → `imager_pixel_spacing`, each an `Optional[Tuple[float, float]]` of (row, column) spacing in mm. Each parser accepts the literal-list and backslash DS forms. Raw text siblings are kept when parsing fails, with a `value_parse` WARNING. Keep the two fields separate, because the catalog maps both and DICOM gives them different meanings (calibrated at the patient versus at the detector). The library does not choose between them. Project both as row/column Float64 columns. Docstring: values describe the stored frame. |
| **ALIGN-2c** | 1 (C1) | ◆ additive | S | **Bind the source laterality attributes.** `ImageLaterality` → `source_image_laterality` and `Laterality` → `source_series_laterality`, as raw upper-cased text. Do not coerce them into `laterality`, and do not reconcile them with it, because EMBED asserts no precedence. Projected as text columns. |
| **ALIGN-3** | 1 (with ALIGN-2) | ◆ additive | S | **Project into `images`:**<br>• `patient_orientation_row`, `patient_orientation_column`, `source_patient_orientation` (string);<br>• `fov_rotation_degrees` (Float64);<br>• `fov_horizontal_flip` (string);<br>• `fov_origin_row`, `fov_origin_column` (Float64).<br>Missing values are NA, not `"UNKNOWN"`, for the raw columns. Add them to `docs/tabular.md` and the schema golden. |
| **ALIGN-4** | 1 | — | S | **Docs:** document `source_view_position` as the value to give orientation tools, and `height`/`width` as the stored-frame `(Rows, Columns)`, with "not the aligned shape". Note in `docs/contract.md` that the library never reorients. |
| **ALIGN-5** | 2.6 (after TAB-5); interim constant allowed in Phase 1 | ◆ additive | S–M | **DICOM keyword mapping:**<br>• a public read-only `IMAGE_DICOM_KEYWORDS: Mapping[str, str]` from `images` column to keyword (`laterality→ImageLateralityFinal`, `source_view_position→ViewPosition`, `manufacturer→Manufacturer`, `height→Rows`, `width→Columns`, `fov_rotation_degrees→FieldOfViewRotation`, `fov_horizontal_flip→FieldOfViewHorizontalFlip`, …), generated from the TAB-5 column spec;<br>• `MammogramImage.dicom_attributes() -> Dict[str, Any]`, which returns plain values only (enums as `.value`, orientation as a 2-list), emits **`None` for missing and UNKNOWN**, and recombines `PatientOrientation` from the parts.<br>After this, `Alignment.from_metadata(image.dicom_attributes())` and `from_metadata(row.rename(IMAGE_DICOM_KEYWORDS))` both work. The mapping is useful beyond the aligner, for pydicom cross-checks and other DICOM tools. |
| **ALIGN-6** | 2.7 (with MODEL-11) | ◆ additive | S | **Single-box presentation on `Box`.** `Box` holds only `y_min`, `x_min`, `y_stop` and `x_stop` and the descriptive properties `height`, `width` and `area`, which `RegionOfInterest` delegates to. `centroid` is a Q5 maintainer call (§5.4). **Inclusive accessors:** `Box.inclusive() -> Tuple[float, float, float, float]`, which requires integral stops and raises otherwise, plus `Box.from_inclusive(...)`. `RegionOfInterest.inclusive_coordinates` returns `source_coordinates` when the convention is `inclusive_maxima`, and otherwise `box.inclusive()`. The docstring says "pass this to inclusive-box tools such as mammo-aligner `realign_box`". No `y_max` name is reintroduced (UX-9). |
| **ALIGN-7** | **deferred** (§7) | ◆ | S | **Deprecate `RegionOfInterest.realign` and `resize`** with a `DeprecationWarning`. The message points to mammo-aligner for flips and transposes, and to the consumer recipe (ALIGN-9) for scale and offset. During the deprecation window, **reject zero and negative scales** with `ValueError`. Today a negative scale silently produces an inverted box with negative area (probe A), and a fence costs one line. Do **not** move these methods onto `Box` (amends MODEL-11). Add migration rows. |
| **ALIGN-8** | **deferred** (§7) | ◆ | S | **Remove `realign` and `resize`** and their `_geometry_copy` helper. Remove the matching `tests/model/test_roi_geometry.py:57-58` cases, the `tests/typing/public_api.py:60` assertion and `docs/api.md:379`. MODEL-11's "fold `resize` into `realign`" is withdrawn. Document the **frame convention** that stays: loaded EMBED ROIs and images have `coordinate_frame_id=None`, which means the stored DICOM pixel frame. A consumer who stores transformed ROIs back on the graph sets a non-None label, such as `"mammo-aligner:reference"`. Q-A4 decides whether the loader stamps an explicit `"dicom-pixel"` label instead. |
| **ALIGN-11** | **deferred** (§7) | ◆ | S | **Move the ROI matching metrics out:** `iou`, `intersection_area`, `containment_ratio` and `center_distance` (§5.4). Deprecate them in 0.4 with a pointer to the consumer recipe, and remove them in Phase 3 with their tests (`tests/model/test_roi_geometry.py:28-42`). Following the D3 precedent, keep them as provenance-noted reference snippets in a downstream repo, such as the label or evaluation pipeline that matches ROIs to findings or predictions. No library code calls them (grep: only their own module and tests). Withdraw MODEL-11's "move … onto `Box`" for these four. **Maintainer call (Q5 in the plan).** |
| **ALIGN-9** | 1 (docs; with UX-7 task index) | — | S | **Recipe in `docs/user-guide.md` and `examples/`:** graph → `dicom_attributes()` → `Alignment.from_metadata` → `realign_box(roi.inclusive_coordinates, size=image.image_shape)`, and the table path with `rename(IMAGE_DICOM_KEYWORDS)`. Include a warning against passing library enum objects (§4.2) and a note on out-of-bounds ROIs and clipping. The recipe also gives consumer replacements for the removed members: scale and offset on exclusive stops (`resize`/`realign`), and IoU and containment from `Box` fields (ALIGN-11). It is a few lines each, and it states the bounds convention. Executed by REPO-6 docs tests, skipped when mammo-aligner is not importable. |
| **ALIGN-10** | S (test scaffolding) | — | S | **Optional interop test:** a `tests/interop/test_mammo_aligner.py` guarded by `pytest.importorskip("mammo_aligner")` and Python ≥3.10. Builds synthetic V1c rows (the seven observed tuples in the aligner's `test_fov_matches_orientation_on_observed_metadata`), loads them, and asserts that the object path and the table path give the same known `Alignment`, and that ROI round trips restore `inclusive_coordinates`. Add an `interop` dependency group pinning the aligner by tag. CI runs it on one ≥3.10 job. This replaces type sharing as the guard against drift. |

**Sequencing.**

- ALIGN-1 → 2 → 2b → 2c → 3 → 4 are the D9 slice of C1 and are additive.
- ALIGN-5 has an interim constant in Phase 1, which moves into the TAB-5 spec.
- ALIGN-6 rides with MODEL-11.
- The ALIGN-7 and ALIGN-11 deprecations land in Phase 1; ALIGN-8 and the
  ALIGN-11 removal land in Phase 3.
- ALIGN-9 and ALIGN-10 follow ALIGN-5 and ALIGN-6.

### 5.4 Classifying the ROI geometry under §0

> **Deferred.** The maintainer will revisit this classification after the
> `embed-roi-curation` refactor. It is kept here as input to that review, not
> as a plan (§7).

The test is whether a member presents what EMBED states about one ROI, or
derives something new: a transformed coordinate, or a relation between ROIs.

| Member | What it does | Classification | Where it should live |
|---|---|---|---|
| `coordinates`, `source_coordinates`, `source_coordinate_convention`, `from_embed_coordinates`, `Box` | Parse `ROI_coords` into a typed box and keep the source form | **In scope** (parsing into a cleaner type; §0 names ROI boxes) | Here |
| `y_min`, `x_min`, `y_stop`, `x_stop` (UX-9), `inclusive_coordinates` (ALIGN-6) | Read the box in a stated bounds convention | **In scope** (presentation) | Here, on `Box`, with ROI delegating |
| `height`, `width`, `area` | Size of the one box EMBED gives | **In scope.** These are descriptive properties of a represented value, like `image_shape`. No second object or frame is involved, and the CONTRIBUTING risk list depends on bounds being unambiguous here. | Here, on `Box` |
| `centroid` | Midpoint of one box | **Borderline.** It is the first step toward localization (§0's out-of-scope example), but it describes a single represented box. | Recommend keeping it, because it is trivially derivable and has no external input. Move it out if the maintainer reads it as localization. Maintainer call (Q5). |
| `resize(scale_y, scale_x)` | Maps the box into a resampled frame | **Out of scope** (coordinate transform) | A consumer. This is preprocessing, which mammo-aligner's AGENTS.md also excludes. Recipe: `(y0*sy, x0*sx, ys*sy, xs*sx)` on exclusive stops. |
| `realign(offset, scale)` | Maps the box into a scaled and translated frame (crop or pad) | **Out of scope** (coordinate transform) | Flips and transposes are already in mammo-aligner (`realign_box`). Scale, crop and pad belong to a consumer preprocessing step. Do not add them to mammo-aligner, because its scope excludes cropping and spacing. |
| `intersection_area`, `iou`, `containment_ratio` | Relations between two ROIs | **Out of scope** (derived features used for matching and evaluation) | A consumer, such as a label, evaluation or matching pipeline. Keep reference snippets as under D3. |
| `center_distance` | Distance between two centroids | **Out of scope** (derived relation; localization-adjacent) | A consumer, as above |
| `coordinate_frame_id` (image and ROI) | Labels which frame a box is in | **In scope.** It represents a fact about supplied data and does not transform anything. | Here; convention in ALIGN-8 |
| `validate` `roi_bounds` and `roi_frame_bounds` | Checks EMBED boxes against EMBED `Rows`, `Columns` and frame count | **In scope** (data-quality presentation of EMBED content) | Here. It reports and does not clip, matching the guardrail: clipping is a consumer recovery step. |

**What is lost by moving them out:** no EMBED data. Every input the moved
methods use stays on the graph: the coordinates in both conventions, and the
image size. Grep finds no internal callers outside their own module, tests and
the typing fixture.

### 5.5 Suggested mammo-aligner changes (for its maintainer; not this roadmap)

- **A1.** In `_CoercibleEnum.coerce`, unwrap a foreign `Enum` to its `.value`
  before coercing, so `Laterality.RIGHT` from any library works. In
  `PatientOrientation.coerce`, accept objects with `as_tuple()` or
  `row`/`column`. This removes the class of failure in §4.2.
- **A2.** In `_field`, also skip `pd.NA` (`value is pd.NA` without importing
  pandas: check `type(value).__name__ == "NAType"`) and, optionally, the
  literal `"UNKNOWN"`.
- **A3.** Add an optional `clip=True` on `realign_box` (and `realign_point`),
  matching the EMBED guardrail that allows clipping residual out-of-bounds
  boxes, so EMBED users do not need a pre-pass.
- **A4.** Consider exposing `Alignment.transform(target)` (today's
  `_transform`) publicly. Consumers that resample with other tools, such as
  torch or albumentations, need the `(transpose, flip_x, flip_y)` triple
  rather than a NumPy view.
- **A5.** Publish to PyPI, or at least keep tags stable, so downstream projects
  can pin both libraries normally.

### 5.6 Probes

Scripts are in the session scratchpad
(`/private/tmp/claude-501/-Users-beatrice-data-projects-embed-embed-data-graph/078ce88c-2d00-474a-bc4b-d250433ba429/scratchpad/probes/`).

- **A (`probe_today.py`):** loading a V1c-shaped row with
  `PatientOrientation`, `FieldOfView*`, `FieldOfViewOrigin` and `PixelSpacing`
  gives `issues: []`, `patient_orientation=None`, no FOV attributes, empty
  `metadata`, and none of these in `images`. `PatientOrientation.coerce` raises
  on `"A\\R"`, NaN, `[]` and `['A']`, and maps `PL` to UNKNOWN. `FovRotation` maps
  90 and 270 to UNKNOWN. `ViewPosition` maps XCCM, CV, LMO, FB, SIO, AT, RL,
  RM, MLOID, CCID and SPOT to UNKNOWN. `realign(scale_x=-1, offset_x=3328)`
  gives `(10, 3308, 31, 3287)`, width −21.
- **B (`probe_interop.py`):** the table in §4.2. The quarter-turn box
  `(10, 20, 30, 40)` → `(20, 10, 40, 30)` in a `(3328, 4096)` frame.
- **C (`probe_na.py`):** a missing `ImageLateralityFinal` projects as
  `"UNKNOWN"` (StringDtype). The aligner does not fall back to
  `ImageLaterality` past it. `height` projects as `np.int64`, which the
  aligner's `size` check accepts.
- **D (not run, because it needs ALIGN-1 to ALIGN-5):** after those land,
  ALIGN-10 is the probe.

## 6. Open questions for the maintainer

- **Q-A1. Value forms.** Can someone with V1c access confirm the observed
  forms? Specifically:
  - the distinct `PatientOrientation` texts (literal list only, or also
    backslash?);
  - `FieldOfViewRotation` values (any 90 or 270?);
  - `FieldOfViewHorizontalFlip` values;
  - the `FieldOfViewOrigin` format.

  The catalog leaves all four unmapped and unannotated
  (`support.v1c-dicom-attribute-interpretation` is "unresolved"), so ALIGN-1
  and ALIGN-2 rest on DICOM semantics and on mammo-aligner's validation
  fixtures. mammo-aligner's `validation/embed_metadata.py` can produce
  aggregate value counts.
- **Q-A2. Out-of-bounds ROIs.** Should clipping live in mammo-aligner (A3), or
  stay a consumer step, documented in ALIGN-9?
- **Q-A3. Changes in mammo-aligner.** Are you willing to take A1 (foreign-enum
  unwrapping) in mammo-aligner? If so, ALIGN-9's warning becomes a note.
- **Q-A4. Frame label.** Should loaded EMBED images and ROIs carry an explicit
  `coordinate_frame_id` (for example `"dicom-pixel"`) rather than `None`? An
  explicit label makes aligned-versus-stored unambiguous in tables. It is ◆ for
  the `coordinate_frame_id` column.
- **Q-A5. ROI geometry under §0** (the plan's Q5). Do you confirm the
  classification in §5.4: remove `realign`/`resize` and the four matching
  metrics, and keep `height`, `width` and `area`? Is `centroid` presentation or
  localization? Where should the reference snippets for the matching metrics
  live?
- **Q-A6. `dicom_attributes()`.** Should it cover only the alignment inputs, or
  every bound DICOM-sourced field? The second is the general form, and C1 makes
  it grow naturally.
- **Q-A7. Source laterality.** Resolved by the §0 scope ("load everything"):
  bind the source `ImageLaterality` and `Laterality` columns raw (ALIGN-2c).
  The only open detail is the field names.

## 7. Compatibility freeze for `embed-roi-curation` (revision 3)

The maintainer is refactoring
[`embed-roi-curation`](https://github.com/Emory-HITI/embed-roi-curation) on its
`minimal-refactor` branch. Its working logic is in `run-curation.ipynb` and
`run-mr-curation.ipynb`. **Until that refactor lands, no change here may break
the surface below.** After it lands, the deferred items are revisited together
with the question of what belongs here and what belongs downstream.

### 7.1 Surface the notebooks use

This list comes from a grep of both notebooks' code cells.

| Area | Used |
|---|---|
| Root imports | `DatasetGraph`, `ImageModality`, `Laterality`, `LoadReport`, `MammogramImage`, `RegionOfInterest`, `ViewPosition`, `load_embed` |
| Specialist imports | `embed_data_graph.core.primitives`: `FovHorizontalFlip`, `FovRotation`, `PatientOrientation` |
| Loading | `load_embed(images=…, columns=…, into=graph)`, with custom `columns` maps for `images` (`source_path`, `source_sop_instance_uid`, `patient_id`, `accession`) and `rois` (`source_path`); `report.issues` with `.code` |
| Graph | `DatasetGraph()`, `graph.register(image)`, `graph.update(image, source_paths=…)`, `graph.source_image(uid)`, `graph.images`, `graph.rois`, `graph.partition(level="image", key=…)`, which returns a dict of graphs |
| `MammogramImage` | Constructor with positional `image_id` and keywords `laterality`, `view_position`, `source_paths`, `modality`, `source_sop_instance_uid`, `source_modality`, `height`, `width`, `frame_count`, `accession_number`, `patient_id`, `study_instance_uid`, `series_instance_uid`. Reads `image_id`, `laterality`, `view_position`, `patient_orientation`, `height`, `width`, `frame_count`, `modality`, `source_modality`, `is_dbt`, `source_path`, `source_paths`, `rois`. Calls `add_roi(roi)` (it returns the ROI). |
| `RegionOfInterest` | Constructor with **positional `(coordinates, image_id, roi_key)`** and keywords `source_path`, `annotation_source`, `source_coordinates`, `source_coordinate_convention` (custom values such as `"dicom_pixel_edges"`), `source_frame_indices`, `frame_provenance`, `frame_derivation_method`, `metadata`. Reads `coordinates` as a 4-tuple of **exclusive** stops, plus `source_coordinates`, `source_coordinate_convention`, `source_frame_indices`, `frame_provenance`, `frame_derivation_method`, `annotation_source`, `roi_key`, `image_id` and `metadata`. Uses `copy.deepcopy(roi)`. |
| Primitives | `Laterality.LEFT/RIGHT/UNKNOWN`, `ViewPosition.UNKNOWN`, `ImageModality.DBT/UNKNOWN`, `FovRotation.coerce` / `.FULL` / `.UNKNOWN`, `FovHorizontalFlip.coerce` / `.YES` / `.UNKNOWN`, and `PatientOrientation.coerce`, **relying on it raising `TypeError`/`ValueError`** for missing or malformed values |

**Not used:** `RegionOfInterest.realign`, `resize`, `iou`,
`intersection_area`, `containment_ratio`, `center_distance`, `centroid`,
`area`, `Box`, `from_embed_coordinates`, `graph.table(…)`, and mammo-aligner.
The notebooks have their own `Box` tuple alias, their own `CanvasRoi` with
`iou`, `centroid` and `center_distance`, their own `Alignment` and
`to_canvas`/`from_canvas`, and their own `bound_box` clipping.

So the ROI members that §5.4 would move out have no caller there today. The
notebooks re-implement the same ideas on their own canvas type, which is the
evidence the maintainer will want when deciding where that logic lives. They
are deferred anyway, at the maintainer's direction.

### 7.2 How this constrains the ALIGN items

| Item | Status under the freeze |
|---|---|
| ALIGN-1 | **Additive only.** `coerce` keeps raising. A new non-throwing `parse` serves the loader (§5.3). |
| ALIGN-2, 2b, 2c, 3 | Additive, so they are allowed. One behavioral note: binding `PatientOrientation` by default means `load_embed` populates `image.patient_orientation` for the notebooks too, because `resolve_columns` merges their maps with the defaults. Their `resolve_alignment` then reads it before their own `AcquisitionFacts`. The value comes from the same column, so results should match. A malformed value becomes `None` plus a load issue, and their facts fallback then takes over as it does today. Check this with one notebook run before release. |
| ALIGN-4, 5, 9, 10 | Additive or docs, so they are allowed |
| ALIGN-6 | Additive, so it is allowed. `inclusive_coordinates` must not assume that every non-`inclusive_maxima` convention is exclusive-integral: `"dicom_pixel_edges"` boxes are fractional. Return `None` or raise for those, and do not guess. |
| ALIGN-7, 8, 11, §5.4 | **Deferred** until after the refactor |

### 7.3 Other plan items that touch the frozen surface

These come from the main plan, not from this report. They are flagged for the
lead.

| Plan item | Conflict |
|---|---|
| **MODEL-15** (keyword-only constructors after the key) | The notebooks call `RegionOfInterest(box, image_id, roi_key)`, with coordinates first and positional. If the key fields move first, or coordinates becomes keyword-only, every ROI construction breaks. `MammogramImage(uid, …keywords)` is safe. |
| **MODEL-11 / UX-9** (store a `Box`; remove `y_max`/`x_max`) | Safe if `coordinates` keeps returning a plain 4-tuple of exclusive stops (MODEL-11 already says it does), the constructor still accepts a tuple, and `deepcopy` still works. The notebooks never read `y_max`/`x_max`. |
| **MODEL-12** (move image enums to `imaging/values.py`) | The notebooks import `FovHorizontalFlip`, `FovRotation` and `PatientOrientation` from `core.primitives`. The planned re-exports must stay, without a deprecation warning, through the freeze. |
| **CORE-4** (Exam verbs move to `Exam`; graph methods removed) | `graph.update(image, …)`, `graph.register` and `graph.source_image` are image-level, not the Exam verbs, but confirm that none of them is in the removal list. |
| **D6** (`update()` with unknown field names warns, then raises) | The notebooks pass only `source_paths`, a declared field, so they are safe. |
| **CORE-7 / TAB-4, UX-10** (partition and subgraph rewrite) | `graph.partition(level="image", key=…)` returning `{key: DatasetGraph}`, with ROIs carried along, must keep its shape. Add it to the Phase S golden tests. |
| **LOAD-6 / D4** (issue-code registry; changed issue keys) | The notebooks only count `report.issues` by `.code` for display. Renamed codes change the printed counts but break nothing. |

**Suggested guard:** while the freeze holds, add a smoke test in this repo, for
example `tests/downstream/test_roi_curation_surface.py`, that exercises exactly
the calls in §7.1 on synthetic objects. Any roadmap commit that breaks the
curation notebooks then fails here first.
