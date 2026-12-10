# Audit: features no real EMBED data populates

Read-only audit, written 2026-12-09 on `claude/interesting-agnesi-2f831e`
(identical to `claude/post-041`, PR #67, at `7eb2a43`). No source, test or
other docs file was changed.

## Why this audit

In the image-identity design review the maintainer asked whether
`derived_from` came from any pattern in the data. It did not. The September
2026 API scaffold invented it, and nothing real fills it. This audit looks
for other features like that, so that complexity which serves no real data
can be found and judged.

## Method

For each candidate:

1. **Data.** Is there a real source column? Checked with the
   `embed-context-internal` catalog (`internal-v2.metadata_all_cohorts_v1c`,
   `internal-v2.magview_all_cohorts_pacs_v2_anon`, `internal-v2.roi-context`,
   `imaging.finding_number`) and `docs/columns.md`.
2. **Use.** `grep` across `src/`, `tests/`, `docs/` and `examples/`.
3. **Origin.** `git log -S` over the whole history, including the code from
   before the `29a5c48` move. Three design documents come up again and again:
   - `db8e590` (2026-07-03), `docs/unified-system-plan.md`, the original
     toolkit plan;
   - `617dea6` (2026-07-03), the first clinical aggregates;
   - `34aecac` (2026-09-09), `docs/mutable-scaffold-api.md`, the mutable
     scaffold.

   None of them came from observed data or a GitHub issue.
4. **Cost.** Special cases, issue codes, docs and tests.
5. **Downstream.** `grep` of `embed-roi-curation` (`minimal-refactor`),
   `embed-graph-vis`, `embed-label-pipeline` and `mammo-landmark-pipeline`,
   plus `docs/downstream-integration.md` and
   `reviews/mammo-aligner-interop.md`. The mammo-aligner source was not
   checked out locally, so its reliance comes from the interop review.

**Buckets.**

- **Invented:** EMBED has no source for it, it is not a documented hook that
  callers bind for their own data, and no downstream project uses it.
- **Extension point:** EMBED does not fill it, but it is a documented hook
  that callers or downstream projects fill with their own data.
- **Coverage gap:** EMBED does have the data, but the library never loads it
  into the field. That is a different problem from invention, and it is
  listed so that it is not mistaken for invention.

## Summary

**Status (2026-12-09):** the maintainer approved removing rows 1–5. They
are removed in the commits that follow this review on the same branch,
with `CHANGELOG.md` migration rows. Rows 6–16 are unchanged.

- **Invented, recommend removal (5):**
  - `MammogramImage.derived_from`, with its rules and issue code;
  - `RegionOfInterest.confidence`, with its validation rule;
  - the `rois.roi_key` column binding, which is accepted and then ignored;
  - the `FovRotation` and `FovHorizontalFlip` enums;
  - the `coordinate_frame_id` column bindings.
- **Invented, needs a maintainer call (3):**
  - `Pathology.diagnosis`, `result_category` and `malignant`, and the
    matching registry bindings;
  - `Finding.finding_type`;
  - `DatasetGraph.roi_at_source` and the `roi_source` index.
- **Keep as extension points (5):**
  - `annotation_source`;
  - entity `metadata`;
  - the `record_id` bindings;
  - the `image_id` bindings;
  - `coordinate_frame_id` as an entity field.
- **Coverage gaps, needs a maintainer call (3):**
  - `MammogramImage.patient_orientation`;
  - `Patient.birth_year`;
  - the `findings.record_type` binding.

`derived_from` costs by far the most. `confidence` and the `roi_key` binding
are the cheapest to remove. The `roi_key` binding also makes a silent promise
that the loader does not keep.

## Findings

Column bindings live in `src/embed_data_graph/sources/embed/columns.py`,
which this table abbreviates to `columns.py`.

| # | Item | Location | Evidence of no data | Origin | Complexity cost | Downstream use | Bucket → recommendation |
|---|---|---|---|---|---|---|---|
| 1 | `MammogramImage.derived_from` and the `images.derived_from` binding | `imaging/images.py:61,188,264,275,313,375`; `sources/embed/imaging.py:42-54,131-136,145,153`; `columns.py` (`None`) | No V1c column names a source image. Synthetic 2D images in V1c have their own SOP UID and are typed by `FinalImageType` (`derived_image_type`), so they load as ordinary images. A catalog search for a source-image or referenced-SOP column finds nothing. | `34aecac` (2026-09-09, scaffold doc: "source reload follows the original even after toolkit rekey"). Specified up front. | **High.** It drives many rules:<ul><li>exempt from the SOP and path indexes (`_source_aliases`);</li><li>listed in `_alias_fields`, so `update()` re-indexes it, and a derivative can become an original;</li><li>grouped by ID, not by SOP, in `_observation` and `_row_image`;</li><li>a separate lookup branch in `_load_imaging`;</li><li>the issue code `derivative_requires_image_id`;</li><li>a tabular column (`core/tabular.py:161`) and a golden-schema entry;</li><li>four docs (`api.md:547,691,694`, `contract.md:116`, `user-guide.md:679`, `columns.md:207`);</li><li>15 test references in 5 files (`test_relationships.py`, `test_roi_collections.py`, `test_typed_views.py`, the golden files).</li></ul>The issue code has no test, and the loader cannot emit it with default columns. | None. There are no hits in any downstream repo, and the interop review does not mention it. | **Invented → remove.** |
| 2 | `RegionOfInterest.confidence` and the `rois.confidence` binding | `imaging/rois.py` (field, docstring, `_coerce`); `sources/embed/imaging.py:207-211,248`; `core/validation.py:125-127` (`confidence_range`); `columns.py` (`None`) | The catalog says V1c ROIs are radiologist clinical annotations with no confidence or per-region score (`internal-v2.roi-context`, claim `roi-identity-and-provenance`). | `db8e590` (2026-07-03 plan: "confidence if available"). Specified up front. | **Low to medium:**<ul><li>a validation rule;</li><li>part of the ROI collection signature, which decides `conflicting_roi_collections`;</li><li>a tabular column;</li><li>17 test references in 5 files.</li></ul> | None. Curation never sets or reads it. The `mammo-landmark-pipeline` snippets have their own landmark `confidence`, not this one. | **Invented → remove** from the loader binding, the signature and validation. Keeping the bare field as caller data is possible, but `metadata` already covers that use. |
| 3 | `rois.roi_key` column binding | `columns.py` (`"roi_key": None`) | V1c has no ROI identifier. The catalog says position is the only address (`roi-identity-and-provenance`). The loader **never reads this binding**: `_collection` always uses `str(position)`. So `columns={"rois": {"roi_key": "x"}}` validates and is then silently ignored. | Binding from `0919e57` (2026-07-03 column config) and `6dd161f` (2026-08-24). Specified up front. | **Low.** The cost is one entry. The harm is a false promise, because the binding looks like a working hook. | None for the binding. Curation builds its own `roi_key` values on `RegionOfInterest` directly, so the **entity field** is a real extension point (see row 10). | **Invented → remove the binding,** or make the loader honour it. Keep the field. |
| 4 | `FovRotation`, `FovHorizontalFlip` | `core/primitives.py:293-335` | V1c has `FieldOfViewRotation` (double) and `FieldOfViewHorizontalFlip`, but no field, view or loader path uses these enums. They are referenced only by their own tests (`tests/model/test_primitives.py:92-118`). | `38ac099` (2026-07-02, "WIP embed_toolkit unified structure"). Specified up front. | **Low.** About 40 lines and two parametrized tests. | None. mammo-aligner parses FOV itself, and the necessity review (`reviews/necessity/model-imaging.md` §1, item 1) already decided that the library does not rebuild that parsing. | **Invented as library types (the data exists, but the aligner owns it) → remove.** Raw FOV text is kept in `source_values`. |
| 5 | `images.coordinate_frame_id` and `rois.coordinate_frame_id` column bindings | `columns.py` (`None`); `sources/embed/views.py:126`; `sources/embed/imaging.py:243` | No EMBED table has a coordinate-frame column. EMBED ROIs are always in the stored DICOM pixel frame (`roi-coordinate-geometry`). | `db8e590` (2026-07-03 plan). Specified up front. | **Low.** Two bindings, one view and one loader read. | None for the bindings. | **Invented → remove the bindings.** The entity field stays (row 13). |
| 6 | `Pathology.diagnosis`, `result_category`, `malignant`, and the matching `pathology.*` and `registry.*` bindings (`diagnosis`, `result_category`, `malignant`, `severity`, `report_documented_date`, `descriptor_1..10` on registry) | `clinical/pathology.py:115,191,217-243,363-365`; `sources/embed/_procedures_pathology.py:123,145-147`; `sources/embed/clinical.py:49`; `core/tabular.py:153`; `columns.py` (`None`) | MagView pathology is coded as `path1`..`path10` (bound as descriptors) and `path_severity` (bound as `severity`). No column holds a free-text diagnosis, a result category or a malignant flag. The registry has ICD-O-3 histology and behavior, which are bound separately. | `617dea6` (2026-07-03, first clinical aggregates). Specified up front. | **Low.** These are passive fields, but `_PATHOLOGY_FIELDS` counts them when deciding whether a row creates a pathology entity, and they are tabular columns and serialized fields. **Risk:** a `malignant` bool invites reading `None` as "not malignant", which goes against the catalog guardrail `guardrail.null-pathology-not-negative`. | None found. | **Invented → needs a maintainer call.** Recommendation: remove `malignant` and `result_category`. Remove `diagnosis` too, unless a known non-EMBED source binds it. |
| 7 | `Finding.finding_type` and the `findings.finding_type` binding | `clinical/findings.py`; `sources/embed/loader.py:1197,1243,1267,1289,1860`; `columns.py` (`None`) | MagView has no finding-type column. Type is implied by which descriptor columns are filled (`massshape`, `calcfind`, `otherfind`, …) and by the legacy flags. | `db8e590` (2026-07-03 plan). Specified up front. | **Low to medium.** It is one of two finding scalars that `_scalars` treats specially in merge (`loader.py:1267`), plus a tabular column and 15 test references. | None found. | **Invented → needs a maintainer call.** Either derive it honestly from the descriptor columns, as a derived value that is marked as derived, or remove it. |
| 8 | `DatasetGraph.roi_at_source(path, position)` and the `roi_source` alias index | `core/graph.py:683-695`; `imaging/rois.py:244-252` | The inputs do exist (`anon_dicom_path` and the collection position). But nothing in `src` calls the lookup. Every loader path finds ROIs by image, and path lookup is a fallback the identity rules discourage. | `0919e57`/`14a9192` (2026-09-09, mutable-membership refactor). Specified up front. | **Low to medium.** It is an index kept up to date on every ROI register, update and remove, and it is exercised only by `tests/graph/test_relationships.py` and one other test file. | None (curation, graph-vis). | **Invented as a lookup → needs a maintainer call.** Recommendation: remove it. `graph.roi(image_at_path(path).image_id, position)` gives the same answer for loaded EMBED ROIs, whose key is the position, without a dedicated index. |
| 9 | `annotation_source` (ROI field and `rois.annotation_source` binding) | `imaging/rois.py`; `sources/embed/imaging.py:242,248` | V1c exports no per-ROI source. The catalog names several workflows but no column for them. | `db8e590` (2026-07-03 plan). Specified up front. | Low. | **Yes.** Curation sets `annotation_source="annotation_dicom"` (`transfer.py:142`) and exports it as `ROI_sources` (`export.py:164`). It is frozen surface. | **Extension point → keep.** |
| 10 | Entity `metadata` dicts (`MammogramImage`, `RegionOfInterest`, `Pathology`, …) | throughout | Consumer data by design. EMBED never fills them. | Plan-era. | Low. Tabular and serialization skip them. | **Yes.** Curation reads `roi.metadata["extent"]` and the `"translation"` lineage. | **Extension point → keep.** |
| 11 | `record_id` bindings on `hormone_history`, `procedure_history`, `cancer_history`, `procedures` and `pathology` (defaults `None`) | `columns.py`; `sources/embed/_histories.py:380-387`; `sources/embed/loader.py:1403-1405` | The EMBED history and MagView tables have no record ID. The registry does (`TUMOR_RECORD_NUMBER`), and it is bound. | Histories `2fba117` (2026-11-03, CancerHist load). The scaffold `34aecac` set out the boundaries. | Medium. Because the binding is never filled, **every `mode="merge"` load of real history rows emits `history_merge_requires_record_id` and keeps the old facts.** The code is reachable on real input, and merge for histories does nothing on EMBED. | None found. | **Extension point → keep,** but the maintainer should know that history merge is unusable on EMBED as shipped. Fixing that would be a design change, not a removal. |
| 12 | `images.image_id` and `rois.image_id` bindings (`None`) | `columns.py`; `sources/embed/imaging.py` | EMBED keys images by `SOPInstanceUID_anon`. The toolkit ID is a caller choice. | Plan-era. | Low, apart from the derivative path in row 1. | Curation builds images with explicit IDs, not through `load_embed`. | **Extension point → keep.** |
| 13 | `coordinate_frame_id` as an entity field (image and ROI) | `imaging/images.py`, `imaging/rois.py`; `imaging/alignment.py:233-235,272` | No data source. But the library sets it itself: `image.realigned()` stamps realigned ROIs with the target frame, and refuses to mix frames. | `db8e590` (2026-07-03 plan). It became load-bearing through ALIGN-8 and CORE2-10. | Medium. 31 `src` and 24 test references. | Curation no longer reads it on `minimal-refactor`. The necessity review cited an older `stages.py:199` check, which is gone. The aligner interop review keeps it "in scope". | **Extension point (populated by the library, not by data) → keep.** Only the column bindings in row 5 are invented. |
| 14 | `MammogramImage.patient_orientation` (typed `PatientOrientation`) | `imaging/images.py:94,212,285,323,354`; `imaging/alignment.py:202-204` | **V1c has `PatientOrientation`**, but there is no `images` binding and no view, so the loader never fills the typed field. `alignment.py` falls back to the raw `source_values` column. | `7bcd499` (2026-07-03, source-neutral primitives). | Medium. It comes with `OrientationDirection`, `PatientOrientation.coerce` and 18 test references. | The aligner reads the orientation, but through the raw column. | **Coverage gap → needs a maintainer call:** bind the column so the typed field is filled, or drop the typed field and keep the raw path (D9 in the necessity review). |
| 15 | `Patient.birth_year` (`patients.birth_year` binding `None`) | `sources/embed/loader.py:935,993,1889-1904`; `clinical/patients.py` | **MagView has `PATIENT_BIRTH_DT_anon`**, a patient-shifted date. No year column exists. Because of the shift, a year taken from it is not the true birth year. | `617dea6` (2026-07-03). | Low to medium. A dedicated parser (`_birth_year_value`) and 17 test references. | None found. | **Coverage gap → needs a maintainer call:** bind the anonymized birth date as a date in the anonymized space, or remove `birth_year`. Do not derive a year silently. |
| 16 | `findings.record_type` binding (`None`) | `columns.py`; `sources/embed/loader.py:1846-1854` | `FindingRecordType.SYNTHETIC_CONTRALATERAL_NEGATIVE` **is** data-backed: the catalog confirms that `numfind = -9` is a derived contralateral negative. The value is derived from `numfind`, and no `record_type` column exists. | `599b699` (2026-08-24, "align finding identity with EMBED grain"). This one was a response to data. | Low. A bound column would override the `-9` rule, and an unknown value silently becomes `FINDING`. | None. | **The enum is real. The binding is a harmless hook → needs a maintainer call.** Recommendation: remove the binding, so that `-9` is the only route. |

### Checked and found to be backed by data or a decision

None of these is invented, so none goes in the table:

- **Identity spaces:** `spaces=`, `table_versions=`, `phi_pairs=` and the
  issue codes `undetermined_table_version`, `table_version_mismatch`,
  `ambiguous_phi_pair` and `missing_primary_identity`. They come from
  maintainer decision Q7 and answers O2–O4 (`reviews/identity-spaces.md`),
  which confirmed that EMBED ships `anon`, `phi` and `phi_anon` tables. The
  public catalog holds only the anonymized versions, so it cannot confirm the
  PHI column names.
- **`series_patient_conflict`:** K17 (`d1cbdff`), from the coverage audit.
- **`invalid_accessions=("999",)`:** `00bd841`, a fix made in response to
  data.
- **The location, depth and clock conflict codes:** they come from observed
  MagView normalization.
- **`source_keys` and `source_scope`:** documented hooks.
  `docs/downstream-integration.md:67` documents `source_keys`, and curation
  uses `source_scope` (`transfer.py:275`).
- **The `mass`, `asymmetry`, `arch_distortion` and `calc` bindings:** the
  columns are real. They are left unbound on purpose, because a legacy rule
  computed them.
- **`conflicting_roi_collections` and `invalid_roi_collection`:** these are
  defensive. V1c has one row per image, so a conflict needs duplicate rows,
  but duplicate rows can occur in real extracts. Keep.
- **`roi_image_collision` and `image_registration_failed`:** guards around
  `graph.register`. They have no tests, but they are not tied to invented
  data.

## Notes on the highest-cost items

### `derived_from` (row 1)

`derived_from` is the only invented field that changes identity behaviour:

- **Indexing.** A derivative is left out of the SOP and path indexes
  (`images.py:375`).
- **Keying.** The loader groups it by ID instead of by SOP
  (`sources/embed/imaging.py:42-54,145,153`).
- **Required ID.** It requires an explicit `image_id`, enforced by the issue
  code `derivative_requires_image_id`.
- **Re-indexing.** It is in `_alias_fields`, so `graph.update(image,
  derived_from=None)` re-indexes the image. That is the "becoming an
  original" path in `docs/api.md:694`.

The real case it seems aimed at is synthetic 2D images derived from DBT.
EMBED already represents those as separate SOP instances with their own UIDs,
typed by `FinalImageType`, and the library loads them correctly as ordinary
images. No data, no downstream project and no GitHub issue needs the
derivative path.

Removing it touches only internal code and the golden schema. No `src`
outside `imaging/` and `sources/embed/imaging.py` reads it. Curation does
not use it, so the frozen surface is safe.

Removal makes the following simpler:

- image identity becomes "explicit ID, or SOP UID";
- one lookup branch goes;
- one issue code goes;
- the `_alias_fields` special case goes;
- four docs passages go.

This fits the direction of the parallel image-identity review
(`reviews/image-identity-without-uids.md` on `claude/modest-williams-bd3615`).

### `rois.roi_key` binding (row 3)

This one is a correctness smell, not just dead weight.
`resolve_columns({"rois": {"roi_key": "my_key"}})` succeeds and produces a
`ResolvedTable` that says `roi_key` is bound. But `_collection` never reads
it, and every loaded ROI is keyed by its position.

A caller who binds it gets no error and no effect. Either remove the entry,
which turns the bad override into an `Unknown rois semantic column` error, or
make the loader honour it. Since EMBED has no ROI identifier, removal is the
honest option.

### Pathology `malignant`, `result_category` and `diagnosis` (row 6)

These are cheap in code, but `malignant: Optional[bool]` on a pathology
object sits right next to the catalog's critical guardrail that missing
pathology is not a negative diagnosis. EMBED never fills it, so every loaded
pathology has `malignant=None`. A tabular user filtering on
`malignant == False` gets an empty set. That result is safe, but it still
invites the wrong mental model.

The real signal is `severity` (from `path_severity`) together with the coded
descriptors. The `PathologySeverity` summary from `48a9457` already gives
researchers the most severe result.

### History `record_id` (row 11)

This is a legitimate hook, and it stays. The audit surfaced one fact the
maintainer may not have in view: with the shipped defaults, `mode="merge"` on
any history table always reports `history_merge_requires_record_id` and
changes nothing. That is the designed safe behaviour without IDs. But it
means history merge is not available for EMBED as shipped. Whether to give
histories a natural key, as procedures have, is a separate design question,
not a removal.

## Questions for the maintainer

1. Remove `derived_from`, `confidence`, the `roi_key` and
   `coordinate_frame_id` column bindings, and the FOV enums (rows 1–5)?
2. For the pathology fields (row 6) and `finding_type` (row 7): remove them,
   or keep `diagnosis` and `finding_type` for non-EMBED sources?
3. For `roi_at_source` (row 8): remove the lookup and its index?
4. For the coverage gaps (rows 14–16): bind `PatientOrientation` and
   `PATIENT_BIRTH_DT_anon`, or drop the typed fields?

Every removal is a breaking change for anything that builds these objects
by hand. None of the fields recommended for removal is on the frozen
`embed-roi-curation` surface.
