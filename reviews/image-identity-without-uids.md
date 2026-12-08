# Image identity without UID columns

Status: proposal, 2026-12-08, against `claude/post-041` (PR #67, at `7eb2a43`).
Nothing here is implemented yet.

## Problem

Since #63, an image row is keyed by an explicit `image_id` column or by its
SOP Instance UID column (default `SOPInstanceUID_anon`). A row with neither is
reported as `unresolved_image_identity` (ERROR) and not loaded
(`imaging._observation`). Paths are never parsed.

The internal V1c image-metadata table (`metadata_all_cohorts_v1c`) has **no**
SOP, Study or Series Instance UID columns. Its only per-image locator is
`anon_dicom_path`, which the EMBED reference records as unique but
*incomplete*: a missing value means anonymization failed before the file was
saved. So today every V1c image is dropped, along with its laterality, view,
exam link and ROIs.

The maintainer's principle is that a missing UID must never exclude an image
or a table. The gap must be reported clearly, and the image must upgrade
cleanly once a UID arrives.

V1c itself will be used going forward in a version that carries the UIDs. V1c
is the example, not the target. The target is the fragility: a real-world
extract can lack an identifier column, or have nulls in it, and still
describe useful images. The library should load them and say what is
missing, not reject them.

## Where the code assumes a SOP UID

| Place | Assumption | Effect without a SOP column |
|---|---|---|
| `imaging._observation` | key = explicit ID, else SOP | row dropped, one ERROR per row |
| `imaging._load_imaging` grouping | originals grouped by SOP, looked up with `source_image` | n/a (never reached) |
| `imaging._row_image` | finds an original by SOP | ROIs on the row are lost with it |
| `imaging._roi_image` | finds an image by ID, SOP or recorded path, but **registers** one only from an ID or SOP | a path-only ROI row on a new image gives `unresolved_roi_identity` |
| `_router` image lookup (l. 197–212) | ID → SOP → recorded path | already path-tolerant; needs the image to exist |
| `_identity._IDENTITY_KINDS`, `_learn`, `SpacePlan.image_*` | image facts and pairs keyed by **primary SOP** | secondary path, study, series, patient and accession are never learned |
| `_identity._apply_image_pairs` | finds the image by `graph.source_image(primary_sop)` | as above |
| `_identity._graph_partners` | partner = `holder.source_sop_instance_uid` | a SOP-less holder pairs nothing (correct; keep) |
| `loader._report_patient_conflicts` | touched images found by ID or SOP; checks series | SOP-less images are skipped; with no series column the check never runs, silently |
| `MammogramImage` | `image_id` is already independent of `source_sop_instance_uid` (optional) | **no change needed** to the key model |
| `MammogramImage._source_aliases` | `sop` alias unique; `path` alias **non-unique** | fine for lookups, but see below |
| `DatasetGraph._index` / `image_at_path` | non-unique `path` index is last-writer-wins | two images that share a path silently shadow each other: a latent bug today, and a real risk once paths are used to find images |
| `core/tabular.py` images and ROIs tables | `source_sop_instance_uid` is already a nullable column | nothing records how the key was formed |
| Study and series columns | read like any other bound column | an absent column is silent; a null value is silent |

The entity model is ready: `image_id` is the key and `source_sop_instance_uid`
is an optional alias. The gap is in the loader, which uses "SOP present" both
as the identity rule and as the pairing handle.

### Why image lookups don't share one pathway

There is no structural reason. Each lookup was written separately:

- the router's lookup came with level routing (C6, `82d8b1d`);
- the series-conflict check came with K17 (`d1cbdff`);
- the imaging and ROI helpers were rewritten in #63.

Each copied the order it needed at the time, and they now disagree:

| Lookup | Order |
|---|---|
| `_load_imaging` grouping, `_row_image` | SOP first, then explicit ID; never path |
| `_roi_image`, router | explicit ID → SOP → recorded path |
| `_report_patient_conflicts` | explicit ID → SOP; no path |

This is a live bug, not just a style problem. If the graph holds image `X`
(no SOP) and image `S1` (SOP `S1`), a merged row with `image_id=X` and
`SOPInstanceUID_anon=S1` is split across both. The imaging adapter finds
`S1` by SOP, so `S1` gets the accession and patient. The router finds `X` by
ID, so `X` gets the laterality and view. No issue is reported. This was
reproduced on `7eb2a43`:

```
X   sop=None  accession=None  laterality=LEFT     view=CC
S1  sop=S1    accession=A1    laterality=UNKNOWN  view=UNKNOWN
```

The fix is the single resolver in §1. Each image row is resolved once to one
image, and every consumer reads that result. When a row's evidence points to
two different images (its ID names `X`, its SOP names `S1`), the explicit ID
wins, the SOP is not attached, and `conflicting_image_identity` (WARNING)
reports both candidates. The fact is never split silently.

## Options

### A. Key by the whole recorded path (raw path as `image_id`)

This reads the path as one opaque value, so it is not parsing.

- *Stability:* only as stable as the path string. It holds across reloads of
  one release. It breaks when the mount root or layout changes between
  releases, which gives a duplicate image.
- *Pairing:* through the partner path column (`orig_dicom_path`) when present.
- *Collisions:* none within V1c (paths are unique), but nothing guards against
  two different SOPs at one path in a later table.
- *Upgrade:* requires a rekey to the SOP. Without one, the same image has a
  different `image_id` depending on load order.
- *Objection:* this is exactly what the maintainer rejects. In V1c the
  filename *is* the anonymized SOP UID, so an `image_id` equal to the path
  invites every consumer to split it and recover a "UID". That reintroduces
  #63 downstream. It also puts path layout into keys that flow into ROIs,
  tabular output and curation files. **Rejected as the key.** It is already
  possible as an explicit escape, `columns={"images": {"image_id":
  "anon_dicom_path"}}`, but that path is a trap: an explicit ID is never
  upgraded, so those images stay path-keyed forever.

### B. Row-derived or synthetic ID only

- *Ordinal (`table`, row number):* unstable under any reorder, filter or
  chunking, and merges create duplicates. **Rejected as a durable key.** It
  is used only as provenance for the `row` rung, where its images are
  replaced as a set (§1).
- *Fingerprint of the row's content:* stable under reorder and an identical
  reload. It changes when any cell changes (a re-derived `FinalImageType`, an
  updated `ROI_coords`), so a later release duplicates the image. Identical
  rows collapse into one image, which is correct because they are
  indistinguishable. It is also sensitive to how values are represented
  (`3328.0` versus `3328`). **Rejected**: see §1, the `row` rung.
- *Caller source key* (`source_keys={"images": ...}`, which already exists for
  row provenance): as stable as the caller makes it. This is the best last
  resort when the caller has one.

### C. Keep `image_id` as the key, make `source_sop_instance_uid` optional, and record how the key was formed (recommended)

This is A and B used as evidence on a ladder, never as the identity concept.
Every image row resolves to an image, keyed by the strongest evidence it
carries. The image records which rung that was. Stronger evidence arriving
later **rekeys** the image instead of duplicating it.

### D. Lazy DICOM header read (#66)

This reads SOP, study and series UIDs from the file header. It is
authoritative and needs no parsing. But it is an optional extra, needs file
access, and cannot help rows whose file was never saved. **It complements C
and does not replace it:** in C it becomes one more upgrade source for
locator-keyed images.

## Recommendation (option C)

### 1. One identity ladder, resolved once per image row

| Basis | Evidence | `image_id` | Stable across |
|---|---|---|---|
| `explicit` | caller `image_id` column (required for derivatives) | the value | whatever the caller guarantees; never rekeyed |
| `sop` | SOP column value in the primary space | the SOP UID (unchanged, so existing keys are kept) | reloads and merges; durable within one dataset version (maintainer-confirmed), unconfirmed across versions |
| `locator` | whole recorded path value, never parsed | `"loc-" + sha256(path)[:32]` (opaque) | any table, release or load that records the same path string |
| `row` | none of the above | `"row-" + sha256(table, caller source key)` if `source_keys["images"]` is set, else `"row-" + sha256(table, release, ordinal)` | only the source row it came from (see below) |

**What the locator key is derived from.** One input: the row's source-path
value in the graph's primary space (default `anon_dicom_path`), after the
same `identifier()` normalization every identifier gets (converted to text and
stripped). Nothing else goes into it: not the table, release, row or any
other column. So the same path string gives the same key in the images
table, the ROI table, a later release, or a merge.

- The path is **hashed**, not used raw. This keeps the key opaque, so nobody
  can split a SOP out of it, and keeps it fixed-length. The raw path stays
  where it is today, in `source_paths`, as a location alias.
- The path is **not normalized** beyond that. A different mount root,
  relative versus absolute form, separators or case give a different key.
  Normalizing would mean interpreting the path, which is the thing we refuse
  to do. The cost is false distinctness: one file recorded under two
  spellings becomes two `locator` images. §3 covers how they converge once a
  SOP arrives.
- Space rule: use the primary-space path. Fall back to the `anon` path when
  the graph is `orig`-primary; that hash input also carries a space tag. Never
  key an anon-primary graph by an `orig` path, because a hash of a PHI value
  is still linkable; that case falls to `row`.
- Collision risk: a 128-bit truncated SHA-256 is negligible. Two images can
  still claim one *path* (a later table with two SOPs at the same path). See
  §3.

**Why the `row` rung is scoped to provenance, not to content.** An earlier
draft hashed all of the row's columns. That fails in the way the maintainer
pointed out, and in more ways besides:

- *Representation differences:* `Rows` read as `3328.0` from a pandas float
  column and as `3328` from parquet, a date formatted differently, a
  trailing space, a column added to a later extract, or a re-derived column
  (`FinalImageType`, `ROI_coords`). Each changes the hash, so one image
  becomes two.
- *No cross-table use:* an ROI table and an image table never hash the same
  columns, so an ROI row can never find a fingerprinted image.
- *Narrowing it doesn't fix it:* restricting the hash to typed acquisition
  fields removes the formatting noise. But it trades false distinctness for
  false identity: the EMBED reference records that accession + SeriesNumber
  + InstanceNumber do not distinguish images. Merging two real images is
  worse than splitting one.

The underlying point is that a row with no ID, SOP or path carries **no
evidence** that it describes the same image as any other row. Any content
match is a guess. So the `row` rung claims only what is known: this image is
the one described by row *n* of table *t*, release *r*.

- A caller who has a stable per-row key (`source_keys={"images": ...}`)
  makes it stable across reorders and releases; the release is then left out
  of the hash.
- Without a key, the ordinal-scoped images of one `(table, release)` are
  **replaced as a set** when that `(table, release)` is reloaded, in refresh
  and merge alike, instead of being updated in place. A reordered file
  therefore never attaches one image's facts to another image's ID.
- These IDs are documented as not persistable.
- A `row` image cannot be upgraded by a later SOP. There is nothing to
  match it to, and the design says so instead of guessing.

Implementation: a single pass, `_image_identity.resolve(rows, columns, plan,
graph) -> dict[ordinal, ImageHandle]`, run after `resolve_spaces`. An
`ImageHandle` holds `basis`, `image_id`, `sop`, `paths`, and the row's table, release and ordinal or source key.
`imaging._observation`, `_row_image`, `_roi_image` registration, the router's
image lookup, `_report_patient_conflicts` and `_apply_image_pairs` all
consume the same handles. This removes the four slightly different
ID → SOP → path orders the code has today.

### 2. Model and API changes

- `MammogramImage.identity_basis: ImageIdentityBasis`, where
  `ImageIdentityBasis = Literal["explicit", "sop", "locator", "row"]`. It is a
  non-key field. The constructor default is `"explicit"`, so hand-built images
  are unchanged. The loader sets it. Export the type from `imaging`. Add
  NumPy docstrings and a `docs/api.md` entry.
- Tabular `images` table: add an `identity_basis` column next to
  `source_sop_instance_uid`. `docs/tabular.md` and the golden files change,
  which is additive.
- `DatasetGraph.image_at_path` (primary index): track every holder, like the
  secondary-space index already does. Raise `AmbiguousLookupError` when a path
  names several images, instead of returning the last one registered. This is
  a root-cause fix for the existing last-writer-wins behaviour.
- `docs/contract.md` §images: replace "a row without an image ID or SOP UID
  value is reported (`unresolved_image_identity`)" with the ladder, the
  upgrade rule, and "an image row always loads".

### 3. Upgrade: rekey, never duplicate

To resolve a row against the graph, try lookups in ladder order: explicit ID,
then SOP (`source_image`), then recorded path (`image_at_path`, whole value),
then `row` key (`graph.image`). When an image is found by weaker evidence
than the row carries:

- A `locator` or `row` image, and the row has a SOP: run
  `graph.rekey(image, image_id=sop)`, then set `source_sop_instance_uid` and
  `identity_basis="sop"`. `rekey` already cascades the key to ROIs and other
  referrers (`DatasetGraph._plan`). Report `image_identity_upgraded` (INFO,
  once per load) with a `{old_id: new_id}` mapping, so downstream code that
  stored provisional IDs can follow them.
- An `explicit` image is never rekeyed. A SOP arriving later is attached as an
  alias only, exactly as today.
- A `sop` image found by path from a path-only row gets nothing new, and it is
  never downgraded.
- A path held by an image with a **different** SOP: do not merge. Register a
  separate SOP image and report `ambiguous_image_locator` (WARNING). Lookups
  by that path then decline (§2).
- Two `locator` images that turn out to be one file (two spellings of one
  path) both rekey to the same SOP. The second rekey **merges** into the
  first instead of raising a key collision:
  - path aliases are unioned;
  - ROI collections follow the existing rules (identical ones are kept, and
    different ones give `conflicting_roi_collections`);
  - scalar fields that disagree give `conflicting_value`.

  The graph has no entity-merge primitive today, so this is the main new
  piece of core work.
- A `row` image upgrades only through an explicit ID or the same
  `source_keys["images"]` value. Otherwise it stays a `row` image, visible as
  `identity_basis == "row"`.

The rekey makes the result independent of load order. V1c then a SOP table
ends with SOP keys. A SOP table then V1c finds the SOP images by their
recorded paths and attaches, also ending with SOP keys. #66, once it lands,
is just another source of the SOP for the same rekey.

### 4. Cross-space pairing

`_learn` today records image facts under the primary SOP. Instead, record
them per row ordinal: the partner SOP, path, study, series, patient and
accession. `_apply_image_pairs` then groups the ordinals by their resolved
image handle. Images of any basis receive their secondary-space facts from
their own rows. `ambiguous_phi_pair` and `conflicting_value` keep working per
role. `_IDENTITY_KINDS` keeps only the SOP as a *translatable* image
identifier. Paths and row provenance are never translated between spaces; they
only find an image's own rows. V1c has no original-space partners, so this
matters for later tables, not for V1c.

### 5. Reporting: once per table, never fatal

All of these are new codes. Each must also get a row in the `docs/api.md`
table, which a test checks.

| Code | Severity | Emitted | Context |
|---|---|---|---|
| `missing_image_identity_columns` | WARNING | once per images (or rois) table whose SOP, study or series field has no column, either because the default column is absent or the field is unbound | `table`, `fields: {field: column or None}`, `reason: absent/unbound`, `rows` |
| `incomplete_image_identity` | WARNING | once per table and field when the column exists but some rows are null | `table`, `field`, `column`, `rows` (count), `ordinals` (first 10) |
| `image_identity_upgraded` | INFO | once per load when any image was rekeyed | `rekeyed: {old: new}`, `basis` before and after |
| `ambiguous_image_locator` | WARNING | once per path that names several images | `path`, `image_ids` |
| `conflicting_image_identity` | WARNING | once per row whose ID, SOP or path names different images | `table`, `ordinal`, `candidates` by basis |

The SOP-field issues also carry `keyed_by: {"locator": n, "row": m}`, so one
issue says how many images loaded with a provisional key. Per image, the fact
is queryable as `image.identity_basis`.

`unresolved_image_identity` stops being emitted for image rows, because every
row now resolves. Retire it the way `source_sop_path_mismatch` was retired
(keep it registered and mark it retired in `docs/api.md`).
`unresolved_roi_identity` stays only for an explicit ROI row that names no
image by any rung.

`_report_patient_conflicts` then finds images through the handles. With no
series column it says so in `missing_image_identity_columns` instead of
skipping silently.

### What V1c looks like afterwards

Every row loads. Rows with a path become `locator` images, holding their
`source_paths`, exam, patient, typed fields and image-row ROIs. Rows without
a path become `row` images. One `missing_image_identity_columns` warning per
load names `SOPInstanceUID_anon`, `StudyInstanceUID_anon` and
`SeriesInstanceUID_anon`, with counts by basis. If the maintainer adds
`SOPInstanceUID_anon` to V1c, a merge or refresh rekeys every `locator`
image to its SOP, and `image_identity_upgraded` lists the mapping.

## Downstream migration

- **Nothing changes for images keyed by SOP**: their `image_id` is still the
  SOP UID. This respects the `embed-roi-curation` compatibility freeze. Images
  that newly load (V1c) did not exist before, so no existing key changes.
- Code that assumed `image_id` *is* a SOP UID must read
  `source_sop_instance_uid` (which may be None) or check
  `identity_basis == "sop"`.
- Anything that **persists** image IDs across loads (curation files, aligner
  caches) should persist only `sop` and `explicit` IDs. Otherwise it must
  follow `image_identity_upgraded` mappings. The curation remap should key
  on `source_sop_instance_uid` when present.
- Callers using `columns={"images": {"image_id": "anon_dicom_path"}}` as a
  workaround should drop it. The locator rung gives the same coverage and
  upgrades cleanly.

## Decisions

1. Locator key: a hash of the primary-space path string alone (above).
   *Open: confirm hashed over raw.*
2. `row` rung: the content fingerprint is withdrawn in favour of provenance
   scoping (above), after the maintainer's point about representation
   differences.
3. Derivatives get no special identity rule. *Decided.* No observed data
   pattern needs one:
   - The `derived_from` concept came from the mutable-scaffold API design
     (`34aecac`, 2026-09-09). It was specified up front, not from data.
   - No EMBED table has a `derived_from` column, and the default leaves it
     unbound.
   - No downstream consumer binds it.
   - The "a derivative row carries its parent's SOP" case exists only in
     synthetic tests (`tests/graph/test_relationships.py`).

   The EMBED images that people and radiologists use (processed DBT,
   synthetic 2D) are derived in the imaging sense. They have their own UIDs
   and load like any image.

   So a row with `derived_from` resolves through the same ladder as every
   other row. `derived_from` is only a reference to another image, never an
   input to the key. `derivative_requires_image_id` is retired. If a
   derivative's SOP or path really did belong to its parent, the general
   rules already cover it: `conflicting_image_identity` and
   `ambiguous_image_locator` report it, and nothing is dropped.

   Separately, the graph model also exempts derivatives from the SOP and path
   indexes (`MammogramImage._source_aliases`), and has rules about a
   derivative "becoming an original". That exemption has the same scaffold
   origin and no observed need. Removing it touches a public field's
   semantics, so it is listed under *open questions* rather than decided
   here.
4. `missing_image_identity_columns` is a WARNING. *Decided.*

## Open questions

- Whether to drop the derivative exemption from the graph's SOP and path
  indexes, or the `derived_from` field itself. Nothing observed uses either.
  Both are public, and the `embed-roi-curation` freeze needs a check first.

## Suggested implementation order (one commit each)

1. `fix(imaging)`: one image resolver consumed by the imaging adapter, the
   ROI lookup, the router and the series-conflict check;
   `conflicting_image_identity`. This fixes the split above on its own and
   does not wait for the rest.
2. `fix(graph)`: the primary path index tracks every holder;
   `image_at_path` declines when a path is ambiguous.
3. `feat(images)`: `identity_basis` field and type, with docstrings and
   tabular column.
4. `feat(imaging)`: the identity ladder in the resolver (derivatives
   included, with no special case),
   `_observation`, `_roi_image` and the router. Issue codes and the api table
   rows.
5. `feat(imaging)`: rekey on upgrade and `image_identity_upgraded`.
6. `refactor(identity)`: per-ordinal image facts, `_apply_image_pairs` by
   handle.
7. `fix(loader)`: series-conflict check by handle, plus table-level study and
   series reporting.
8. `docs`: contract, api, user guide, and the V1c note in `docs/api.md`.
