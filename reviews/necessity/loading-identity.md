# Necessity pass: loading, EMBED coverage and identity spaces

Read-only pass on `docs/library-review` at `4f8f2c0` (2026-11-24). It covers:

- LOAD-1 to LOAD-14;
- workstream C (C0–C2, C-CURATION, C-NOTEBOOK I-3 to I-11, D9);
- ID-1 to ID-12;
- CORE2-0, 3, 5, 6 and 12;
- the Phase 0/1 steps whose subject is loading.

Each item was checked against the decisions in README §0 and §6: Q4, Q7, Q-A3, Python 3.12, the no-stub policy, ROI regeneration, `acquisition_group_id`, ownership, Q5, Q-A4 and Q-A6.

**Evidence sources:**

- **Code:** `src/embed_data_graph/sources/embed/`.
- **embed-roi-curation:** branch `minimal-refactor` at `d7b2e3a`. I read `src/embed_roi_curation/loading.py`, `identity.py`, `io.py`, both notebooks, `UPSTREAM_GAPS.md` and `docs/embed-data-graph-review.md`.
- **mammo-aligner:** `a6f154e`, mainly `src/mammo_aligner/metadata.py` and `alignment.py`.
- **Probe:** a synthetic script run with `uv run --frozen python`. It is at `/private/tmp/claude-501/-Users-beatrice-data-projects-embed-embed-data-graph/2e32cc52-27ac-45c8-957b-f4c6a699a1fd/scratchpad/probe_nec.py` and is not committed.

## 1. Summary

**55 items.** Revision 2 applies the maintainer's answers to §4 (§5 records them).

| Verdict | Count |
|---|---:|
| keep | 12 |
| keep, reduced | 18 |
| superseded | 17 |
| drop | 6 |
| move → another project | 2 |
| needs maintainer | 0 |

### Facts that drive most verdicts

1. **Curation calls `load_embed(images=…)` and nothing else.**
   - Its only call is at `embed_roi_curation/loading.py:155` and `run-curation.ipynb` (`images_from_table`).
   - It never loads procedures, pathology, MagView or registry.
   - So no clinical-table or cross-table item exists because of curation. Each of those needs evidence from researchers or from EMBED itself.
2. **Q4's own wording already says where columns go.** "All image metadata columns into each image, all finding columns into each finding, all exam columns into each exam."
   - Routing by a per-table default grain implements that directly.
   - Today MagView is the only table that spans levels. The maintainer wants any table to be able to do so through configuration (answer 2).
   - The generated, evidence-driven, release-scoped column map in CORE2-3 is the hard-coded per-column machinery that Q4 asked to avoid. It is just generated rather than hand-written.
3. **The raw store makes most binding work unnecessary.**
   - Once CORE2-6 stores every column, all of the following are present on the image with no per-column code: `ProtocolName`, `ContentTime`, `PatientOrientation`, FOV, MR geometry columns, `NumberOfFrames`, `acquisition_group_id` and MagView `loc`.
   - Curation's stated need for orientation and FOV is the image's *alignment* (`UPSTREAM_GAPS.md`, "Impact here"). Q-A3 supplies that.
   - mammo-aligner already ships a total, DICOM-aware `PatientOrientation.coerce` (`metadata.py:66-75`, which accepts `"P\\L"`, `"['P','L']"` and pairs) and the FOV enums (`metadata.py:172-200`).
4. **Curation's identity need is small, but the maintainer's workflows add one more.**
   - The loaded image has one primary space: original, because GSPS references original SOP UIDs.
   - For export and review it also needs that same image's anonymized path, patient and accession: `identity_table`, `EXPORT_IDENTITIES` and `anon_paths`, about 10 notebook lines.
   - A per-space view on each entity covers this.
   - **Maintainer (answer 3):** workflows will load a `phi_anon` table together with a `phi` table and/or an `anon` table. Joining an `anon` table directly to a `phi` table, with no `phi_anon` table, is out of scope.
   - So the loader must resolve a one-space row through the pairs a `phi_anon` table taught it. That needs secondary-space indexes and version-aware column classification.
   - Whole-graph rekeying, issue redaction, `validate` rules and `SpaceNaming` still serve no one. Q7 asked for no heavy machinery.

### Biggest cuts

1. **Identity spaces lose their heavy machinery and keep the paired-load core.**
   - **Keep:**
     - classify columns by table version (declared, else detected from `_anon` pairs), the strip-`_anon` rule, an exceptions table and one override map;
     - leave PHI out unless requested;
     - per-entity `ids[space]` views and secondary-space indexes;
     - resolve one-space rows through pairs learned from `phi_anon`;
     - `primary_space`, `contains_phi` and `without_space`.
   - **Drop:**
     - ID-9;
     - most of ID-8 (`anonymized`, `with_primary_space`, `require_no_phi`, the `phi_space_loaded` issue);
     - ID-7 issue redaction;
     - `key_in`, `image.path(space=)` and `set_space_ids`;
     - `SpaceNaming` and `header_space`;
     - about half the naming issue codes.
2. **The CORE2-3 column map becomes a per-table spec instead of a generated per-column map.**
   - Every table gets a `TableSpec`: a default grain, plus an optional column→level map, overridable per load.
   - Single-grain tables use only the default. MagView is simply the one shipped spec with a full map, not a hard-coded case (maintainer, answer 2).
   - **Drop:** the catalog-export generator, the shipped `_column_evidence.py`, and release-scoped rules.
   - `release` stays as a provenance label only, because the v1b, v1c and v1d metadata tables are real releases.
   - CORE2-12's `SourceTable`/`sources=` is deferred until the first new table (MR, CORE2-13) needs it.
3. **Workstream C mostly disappears.**
   - C1, C2, D9, I-3, I-4 and the C-CURATION bind list are all superseded by the raw store (CORE2-6) plus alignment at load (CORE2-10).
   - The C1/CORE2-8 parser list should be cut to values whose typed form is needed: pixel spacing as `(row, col)` floats, and the alignment.
   - Stored time and protocol text needs no parser. The `dicom_time_text` parser is unnecessary: losslessness depends on the caller's dtype, and curation already reads `ContentTime` as `str` (`io.py:34-36`).
4. **Curation-only conveniences are dropped:**
   - I-8 `image_rois=False`: curation drops three columns before loading (`loading.py:133-141`; notebook `images_from_table`).
   - I-10 typed ROI lineage: not EMBED data; it stays in curation's `metadata["translation"]`.
   - The I-9 EMBED-row writer: curation already owns `embed_box`/`embed_rows`, and the regenerated ROIs are written by curation.
5. **Loader refactor items fold into the CORE2 rewrite rather than landing separately.** LOAD-4, 5, 7, 9, 10 and 14 would each rewrite code that CORE2-5, 6 and 7 replace.

### Still correctly kept

The Phase 0 correctness fixes reproduce on today's code (probe):

- **LOAD-1:** a `datetime` from `procedures` and a string from `magview` produce **two procedures**, `['2020-01-05 00:00:00', '2020-01-05']`. This is plausible in practice: curation itself reads `.pickle` metadata, which keeps typed columns (`run-curation.ipynb`, `meta_df = pd.read_pickle(...)`).
- **I-7:** the image gets `/orig/…` but its ROI gets `/anon/…`.
- **LOAD-12:** an image row with `acc_anon="999"` registers **no image**. One `invalid_accession` ERROR is raised. The maintainer's ruling: load such images with no exam link.

## 2. Item table

Verdicts: **keep** / **keep, reduced** / **drop** / **move → project** / **superseded by ID** / **needs maintainer**.

### 2.1 Loader findings (`loading.md`, README §5)

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| LOAD-1 | Canonicalize procedure identity dates (Phase 0 step 7) | **keep** | Probe: typed and text dates give two procedures, and pathology attaches to only one. `procedures_pathology.py:48` takes `text(cell(...))`. Pickle and parquet inputs carry typed dates, and curation reads pickle. The fix also gives CORE2-4 its date parser. | — |
| LOAD-2 | Compare values after conversion (Phase 0 step 8) | **keep, reduced** | Real: CSVs with NaN give float or str mixes between the narrow and MagView tables (`clinical.py:604-645`). **Reduce:** one comparison function inside today's `_combine`/`_severity_differs`, with no new engine; CORE2-5 then reuses that function. Do not build the generic `combine(...)` API that LOAD-4 sketched, because CORE2-5 replaces it. | Phase 0 step 8 shrinks to S/XS. CORE2-5 imports the function. |
| LOAD-3 | `value_parse` WARNING on swallowed parse failures (Phase 0 step 6) | **keep** | The silent nulling is real (`loader.py:1428-1431`). The code survives into CORE2-7 as the only parse-failure code. Drop the "keep old codes as aliases for a release" clause in `loading.md:81`, which the no-stub policy rules out. | — |
| LOAD-4 | Three reconcile engines → `_reconcile.py` | **superseded by CORE2-5** | Already marked superseded in core-model-redesign §12.2. Confirmed: implementing it before CORE2-5 rewrites the same code twice. | Remove Phase 2 step 5.2. |
| LOAD-5 | Thread `source` provenance through clinical and imaging | **superseded by CORE2-6** | Real gap (`clinical.py:170,195` discard `source`). Under CORE2-6, every row passes through one router, so carrying the row's `SourceRef` is a property of that router, not a separate threading pass. Make it a CORE2-6 acceptance test. No present user: curation does not use `source_keys`. | Remove Phase 2 step 5.4; add a test to CORE2-6. |
| LOAD-6 | Issue-code registry, severities, docs table; per-row `rows_outside_graph` fix | **keep, reduced** | The per-row fix (Phase 0 step 9) is a real bug. A registry is worth more now that CORE2 and ID add codes. **Reduce:** one `code → severity` dict, a test that every emitted code is registered, and a generated docs table. No legacy-code emission or aliases (no-stub policy); the old→new mapping goes only in the single CHANGELOG table. The ID-12 cuts below remove about 4 of the planned new codes. | Phase 3 LOAD-6 shrinks to S–M. |
| LOAD-7 | Split `loader.py` into grain modules | **superseded by CORE2-6** | CORE2 §6.4 already shrinks it to "identity, splits, records". A file split done separately before or after the router is churn. Lay out the files once, inside CORE2-6. | Remove Phase 2 step 5.7. |
| LOAD-8 | Graph-owned unresolved-record store | **keep, reduced** | Real coupling: three entry shapes, written into private entity state (`loader.py:460-538`, `clinical.py:329-362`), and read back with `.get` fallbacks in tabular. CORE2-6 also writes `row`-level payloads into it. **Reduce:** drop "keep the `unresolved_records` view and shape for one release" (`loading.md:151`), which the no-stub policy rules out. Land it with CORE2-6, not as Phase 2 step 3's separate store. | Phase 2 step 3 moves next to CORE2-6. |
| LOAD-9 | `FINDING_FIELDS` declarative spec | **superseded by CORE2-7** | Already superseded in §12.2. Confirmed. | Remove Phase 2 step 5.8. |
| LOAD-10 | Dead parameters and normalizer generality | **superseded by CORE2-7** | Every sub-item lives in a normalizer that CORE2-7 turns into a parser or view: `_number` bounds, `_record_id`, `normalize_procedure` source and issues, MagView evidence types, `_set_history_values` and the registry slots. Two exceptions land on their own: the `clock_code=` removal (Q3, decided) and the registry pathology slots, which CORE2 already says "can go". Do not run Phase 2 steps 5.6 and 5.9 as separate cleanups. | Remove Phase 2 steps 5.6 and 5.9; keep Q3 as one commit. |
| LOAD-11 | MagView inherits the narrow tables' `columns=` maps | **keep, reduced** | Only custom extracts hit this (default names coincide, `columns.py:243-251`). After CORE2-6, raw routing ignores `columns=`. **Reduce:** one docstring and `docs` sentence. Drop the `"<grain>.<field>"` override option. | — |
| LOAD-12 | Sentinel-accession image and history rows are diverted wholesale | **keep** | Probe: `images=[{acc_anon: "999", anon_dicom_path: …}]` registers **no image**, only `invalid_accession` ERROR. Under the §0 principle, an image with a valid SOP that is never loaded is lost EMBED data. **Maintainer (answer 1):** such rows may exist; load them with no exam link. Apply the sentinel rule only where the accession is part of identity (exams, findings, procedures, pathology, MagView). Image and history rows load, with the accession context nulled and one INFO issue per table. | S, ◆ behavior row. Fits Phase 0 next to LOAD-6's per-row fix. |
| LOAD-13 | Public `TableInput`, docstring trim, `LoadReport.counts`, `source_scope`, `load_issues` growth | **keep, reduced** | The `_TableInput` private alias in public hints is a real AGENTS.md violation (`loader.py:105-117`). `counts` is needed by CORE2's parse-failure summary (O-6). **Reduce:** `TableInput` lands **once**, with TAB-2, which also proposes it. `counts` lands with UX-1. The docstring trim folds into REPO-5. `source_scope` stays as is. Drop the `load_issues` cap. | De-duplicate with TAB-2. |
| LOAD-14 | Nits: `repr` sorting, `graph: Any`, shared `_Context` | **drop** | Every line it touches is rewritten by CORE2-5 and CORE2-6. Fold the `_Context` idea into CORE2-6's design rather than tracking it. | None. |

### 2.2 Workstream C, C-CURATION, C-NOTEBOOK and D9

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| C0 | Coverage audit (one server run) | **keep** | Both extensions it was waiting for have landed: CORE2-0 (`d98e3c7`) and ID-1 (`72a514b`, `589c835`). The README §6 row "C0 run: waiting for the extensions" is stale. The audit is ready to run. It also answers LOAD-12, O8 and Q-A1. | Update the §6 status. |
| C1 | Bind orientation, FOV, spacing, device, dose … columns | **superseded by CORE2-6** (plus a cut CORE2-8) | The raw store puts every one of these columns on the image with no per-column code. The CORE2-8 parser list should be cut to values that need a typed form: `PixelSpacing`/`ImagerPixelSpacing` → `(row, col)` floats (curation's need, review item 6) and alignment (CORE2-10). Plain numbers and text (bits stored, photometric interpretation, thickness, force, device, series and instance number) stay raw until a consumer asks. | CORE2-8 shrinks from M to S. |
| C2 | Stop silent column loss | **superseded by CORE2-6** | Already resolved by design (§5b). | — |
| D9 | Bind `PatientOrientation` and FOV | **superseded by CORE2-6 + CORE2-10** | §0 requires that the data be *represented*. The raw store does that losslessly. Its parsed meaning is the alignment, from mammo-aligner's `Alignment.from_metadata` (`alignment.py:141-171`), which reads exactly these columns. Separate library-owned `patient_orientation`/`fov_*` typed views and projection columns duplicate the aligner's `PatientOrientation`/`FovRotation`/`FovHorizontalFlip` (`metadata.py:53-200`). **Maintainer (answer 5):** the raw value plus the alignment is enough, so no typed orientation or FOV fields are added. | ALIGN-1's "total, DICOM-aware parse" and the D9 typed views are not needed (aligner reviewer to confirm). O-5 closes: the library's orientation and FOV types are not extended. |
| C-CUR: `acquisition_group_id` | Bind with a "derived output" label | **drop** | It is not EMBED data (maintainer). It is stored raw like any other column, so no binding, typed view or column-map `note` is needed. Grouping is owned by curation. | Remove from CORE2-8 and §5.5's table. |
| C-CUR: raw `ProtocolName`, lossless `ContentTime`, `Manufacturer` | Bind as raw facts; lossless time | **superseded by CORE2-6** | Stored raw by I1. Losslessness is fixed by how the caller reads the file: curation passes `dtype=str` for `ContentTime` (`io.py:34-36`). **Drop** the `dicom_time_text` parser (CORE2 §6.3): it can only warn after the padding is already lost. One docs sentence ("read time columns as text") is enough. | Removes one parser from CORE2-8. |
| C-CUR: C0 covers the PACS artifact and the identity columns | Audit curation's PACS metadata and its rebuilt identity columns | **keep** | **Maintainer (answer 6):** `metadata_all_cohorts_new_ROIs_DBTs_PACS.pickle` is the **v1b** metadata table, the last version before cross-modality ROI translation (v1c). Curation can run from v1b or v1c, and v1d is curation's own single-pass output. So it is an EMBED release and belongs in the C0 run, with `--table images:v1b=…`. The identity-column half is already done by ID-1. Being a pickle, it keeps typed columns, which is more evidence for LOAD-1 and for reading time columns as text. | The C0 run includes v1b next to v1c. |
| C-CUR: MR per-slice values | Bind IPP, IOP, spacing, thickness, FoR, temporal position … | **superseded by CORE2-6 / CORE2-13** | The raw store carries them. Typed forms come later with CORE2-13. Geometry maths stays in curation (already agreed). | — |
| C-CUR: ultrasound | Single-frame and cine | **superseded by CORE2-13** | Already in Q9's order. | — |
| C-MOD | Multi-modality image design | **superseded by CORE2-13** | Already superseded. | — |
| C-CUR: Siemens per-frame DBT | Stack of files, frame↔file mapping | **superseded by CORE2-13** | Already folded into `ImageStack`. | — |
| C-CUR: `"dicom-pixel"` frame label | Curation's preferred label | **drop** (withdrawn; clean up leftovers) | Q-A4 is withdrawn, but `core-model-redesign.md` still stamps the label in §1 item 6, §8.3, the §11 migration row, CORE2-10 and the §12.2 "Changed" and "Freeze-sensitive" rows. Those leftovers should go, or CORE2-10 reintroduces it. | CORE2-10 loses one ◆ row (core-redesign reviewer). |
| I-3 | `ProtocolName`/`ContentTime` on images | **superseded by CORE2-6** | As for C-CUR raw facts above. | — |
| I-4 | MR representation; `frame_count` from `NumberOfFrames` on non-DBT images | **superseded by CORE2-13** | `NumberOfFrames` is stored raw by CORE2-6. The typed `frame_count` rule belongs to the CORE2-13 image model. | — |
| I-6 | Hold more than one identity space per image | **superseded by ID-4/ID-5/ID-12 (reduced)** | The real need, and the size the plan should have, are set out in the ID rows below. | — |
| I-7 | ROI `source_path` follows the image path binding (Phase 0 step 15) | **keep** | Probe: image `/orig/x/y/z/9.dcm`, ROI `/anon/cohort1/…`. A one-line bug fix, and it removes curation's `rois.source_path` override. | — |
| I-8 | `load_embed(image_rois=False)` | **drop** | Curation already does this by dropping the ROI columns before loading (`loading.py:133-141`; notebook `images_from_table`, `EXISTING_ROI_COLUMNS`). Under Q4 that is the natural way to not load a column. A flag adds surface for one caller and one line. | Remove from Phase 1. |
| I-9 | EMBED image-row writer (inverse ROI load) | **move → embed-roi-curation** (stays there; maintainer answer 4: an export to EMBED-workable formats is required) | Curation already owns and uses `embed_box` and `embed_rows` (covering rule: snap 1e-6, floor, ceil−1, clip). Regenerated ROIs are written by curation. This library is not a writer of EMBED tables anywhere else. The round-trip guarantee is a curation test: load the written rows with `load_embed` and compare. ALIGN-6's integral inclusive accessor is enough upstream. | ID-7/test 18 (`identity=` on the writer) goes away. Q8 closes as "curation". |
| I-10 | Typed ROI lineage `derived_from` + `derivation_method` | **drop** (stays in curation) | Not EMBED data. Lineage is created by curation's translation and lives in `metadata["translation"]` (review item 11). §0 removes code that serves inputs no EMBED table has, so adding such code is the wrong direction. If regenerated ROI tables ever carry lineage columns, the raw store keeps them for free. | CORE2-10's `realigned()` must not depend on I-10 (§12.1 says it does). |
| I-11 | `FrameProvenance` vocabulary | **keep, reduced** | The loader writes exactly two strings, and the field is documented as free text. **Reduce:** annotate it as `Literal["source_supplied", "source_derived"]` and document it. No new enum type, because ROI conventions are being reset with regeneration anyway. | — |

### 2.3 Identity spaces (`identity-spaces.md` §7)

Base fact: curation's single real need is one primary space per load (original) plus the same image's anonymized path, patient and accession for export and review. The evidence:

- `run-curation.ipynb`: `ORIGINAL_IDENTITY_COLUMNS`, `identity_table`, `EXPORT_IDENTITIES`, `anon_paths`;
- `run-mr-curation.ipynb`, the same set;
- `identity.py:1-6`: "A run uses exactly one space."

**Maintainer (answer 3):** workflows will load a `phi_anon` table together with a `phi` table and/or an `anon` table. Joining `anon` and `phi` tables with no `phi_anon` table is out of scope. Rows of a one-space table therefore resolve only through pairs that a `phi_anon` table taught the graph (P3, P6, P7 with a `phi_anon` bridge). Without a bridge they become unresolved; they are never joined by guessing.

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| ID-1 | Audit pairing, version and tag-trap checks | **keep** (done) | Landed in `72a514b` and `589c835`. The run settles O8 and seeds the exceptions. | — |
| ID-2 | Synthetic both-space fixtures, §7.2 golden tests | **keep, reduced** | Keep tests 1–6, 6a–6g, 7–12, 14 and 19. Tests 7–10 are the answer-3 workflows (`phi_anon` plus `phi` or `anon`). Test 9 also covers the out-of-scope case: no bridge means unresolved, never joined. Drop tests for cut features: 6h (`SpaceNaming`), 6i (`column_spaces`, merged into one override), 13 and 15 (rekeying), 17 (redaction and `spaces=` on grain tables) and 18 (writer moves to curation). | S stays S. |
| ID-3 | `core/identity.py`, `space` on store and column rules | **superseded by CORE2-3** | Already folded. Keep only `space: Literal["anon", "orig"] \| None` on the column slot. `SpaceIds` becomes the ID-5 view. | — |
| ID-4 | Loader space resolution, `spaces=`, leave PHI out (O2), path facts in the path's space | **keep, reduced** | O2 is decided, and answer 3 adds `phi` and `anon` tables next to `phi_anon`, so classification is needed. **Reduce:** the space of a column comes from (1) a `columns=` identity binding (primary, as today), (2) the strip-`_anon` pairing with the exceptions table and its reverse map for `phi` tables, (3) the table version for DICOM tag names (`anon` → anonymized, `phi` → original), then (4) one per-load override map. In `phi_anon` tables, unpaired tag names stay space-free raw columns until ID-1's tag-trap counts settle O8. A `phi` table without `"orig"` raises. Path facts follow the path's space: this falls out of the `embed_path(space)` parser. | Two or three new codes instead of about eight. |
| ID-5 | Per-space alias indexes, `space=` on every lookup, `ids`, `key_in`, `image.path(space=)`, `set_space_ids`, `primary_space`, `spaces`, `contains_phi` | **keep, reduced** | Needed: `entity.ids[space]` (a read-only view over the store, which replaces `identity_table`/`anon_paths`), `DatasetGraph(primary_space=)` and `contains_phi`. Answer 3 also needs **secondary-space indexes**, so a `phi` or `anon` row finds the entity a `phi_anon` row created. Expose them as `space=` on the existing lookups (`patient`, `exam`, `finding`, `source_image`, `image_at_path`). **Drop:** `key_in`, `image.path(space=)` and `set_space_ids`. | M–L → M. Unblocks ID-6 and ID-11. |
| ID-6 | Procedure, pathology and registry space identity; `missing_primary_identity` | **keep, reduced** | Answer 3's `phi_anon` + `phi` workflow is P7. A `phi` procedure row carries the original patient and the original date, so it resolves only to a procedure whose original identity a `phi_anon` row already stored. **Reduce:** resolve exact matches through the learned pairs only. Otherwise the row becomes a `missing_primary_identity` unresolved record. There is no inference of date shifts and no `anon`↔`phi` joining without a bridge (out of scope). | M stays M. One code instead of three (`conflicting_space_identity` folds into `conflicting_value`). |
| ID-7 | `spaces=` on every projection, `identity_table`, `SourceRef.space`, issue-context redaction | **keep, reduced** | Keep `spaces=` on **raw** projection only (`source_values`, `source_columns=`, `to_dict(source=)`), so secondary-space raw columns are never mixed into an export silently. **Drop:** issue redaction (O7; Q7 calibrates risk to approved environments where PHI is already handled in pandas), `SourceRef.space` (segment provenance has it), and `identity_table` (a comprehension over `ids`). | M → S. Removes one ◆ silent row. |
| ID-8 | `with_primary_space`, `without_space`, `anonymized`, `require_no_phi`, `repr`, `phi_space_loaded` | **keep, reduced** | Keep `without_space("orig")`, the one-call way to strip PHI before a pickle or share, and `contains_phi` in `repr`. **Drop:** `with_primary_space`/`anonymized` (a whole-graph rekey that no workflow needs; curation exports per-image anonymized IDs, not an anonymized graph), `require_no_phi` (that is `assert not g.contains_phi`) and the `phi_space_loaded` INFO (the caller asked for it). Partition, pickle and copy keeping spaces is free with the CORE2-2 store. | M → S. |
| ID-9 | `validate`: `space_incomplete`, `phi_primary` | **drop** | Both are INFO restatements of states the user chose. No consumer. | — |
| ID-10 | Docs and example | **keep, reduced** | Document only the reduced surface. One recipe: "load `phi_anon` with primary `orig`, read `ids["anon"]` for export." | — |
| ID-11 | Curation migration to `primary_space`/`spaces` | **move → embed-roi-curation** | It is curation's code change. See §3. | — |
| ID-12 | Space naming: rule, `PHI_EXCEPTIONS`, reverse map, `SpaceNaming`, `phi_pairs`/`column_spaces`/`table_versions`/`header_space`, version detection, six codes | **keep, reduced** | Needed for O2/O3/O4 and answer 3: the strip-`_anon` rule and its reverse map, a small exceptions table seeded by ID-1, the table version (`table_versions=` declared, else detected from `_anon` pairs and reverse-map names, never from DICOM tag names), and **one** per-load override mapping. **Drop:** `SpaceNaming` (pass the same dict twice); separate `phi_pairs` and `column_spaces` (one option is enough); `header_space` (the version settles tag names); and `table_version` INFO and `unclassified_columns_in_phi_table`. Keep `undetermined_table_version`, `table_version_mismatch` and `ambiguous_phi_pair`. | M stays M, with fewer options. The CORE2-3 `TableSpec.header_space_columns` goes. |

### 2.4 CORE2 loader-side items (`core-model-redesign.md` §12)

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| CORE2-0 | Audit extensions | **keep** (done) | Landed in `d98e3c7`. Its `column_levels.json` output is still useful as review evidence for the MagView hand map, even if CORE2-3 no longer ships it. | — |
| CORE2-3 | `column_map.py`, catalog-export generator, shipped evidence, release-scoped rules, qualified keys | **keep, reduced** | Q4 says "all image metadata columns into each image … all finding columns into each finding" and forbids hard-coded per-column rules. **Maintainer (answer 2):** any table may carry several grains, and MagView must not be a hard-coded special case. **Smallest version that meets both:** one `TableSpec` per table holding (1) a default level; (2) an optional column→level map (exact names or patterns); (3) the key bindings for each level the table reaches; and (4) identity, space and role for key columns. All tables use the same router. Shipped specs give most tables a default level only. MagView's shipped spec has a full map. A per-load `levels=` override, for example `{"images": {"study_date_anon": "exam"}}`, makes any table multi-grain with no code change. A level is reachable only if its key columns are bound in that table; otherwise the load raises naming the missing keys. **Drop:** `tools/generate_column_map.py` and the catalog export (O-7), the shipped `_column_evidence.py`, `releases` on rules, and `patient@exam` *detection* (declare it in MagView's spec for the known time-varying columns). The audit's constancy output is used to review shipped specs, and is not shipped. | M stays M, with no generator. CORE2-0 output becomes review evidence only. Absorbs `TableSpec` from CORE2-12. |
| CORE2-5 | Reconcile over segments, `Conflict`, `conflicting_value` | **keep, reduced** | One engine is needed: it replaces three. **Reduce:** keep within-segment conflicts and merge conflicts. Do **not** emit the `cross_table` INFO in refresh mode. Today that case is silent by design, the raw segments keep both values, and at V1c scale it multiplies issue volume (O-3, O-6). | Removes one ◆ row. Settles O-3. |
| CORE2-6 | Level router: every column stored, MagView projection replaced, unrequested PHI skipped | **keep** | This *is* Q4. It also absorbs LOAD-5, LOAD-7, C1, C2, I-3 and D9. With CORE2-3's `TableSpec`, `default_level_columns` is reported only for tables whose spec has a column map. In a single-grain table, the default level is the declared answer, not a guess. | Takes LOAD-5's test and LOAD-7's file layout. |
| CORE2-12 | `SourceTable`, `TableSpec`, `release=`, `load_embed(sources=…)`, release-scoped rules | **keep, reduced** | `TableSpec` moves into CORE2-3 (answer 2). Keep `release` as a **provenance label** only. v1b, v1c and v1d are real releases of the metadata table (answer 6), and v1c's `ROI_coords` include translated ROIs that v1b lacks, so a value should say which release it came from. **Defer** `SourceTable`/`sources=` to the first new table (MR, CORE2-13). The 13 keyword tables cover every current table. **Drop** release-scoped rules until two releases need the same name read differently. | M → S. O-4 can wait. |

### 2.5 Phase 0 and Phase 1 steps about loading

| ID | Item | Verdict | Reason and evidence | Dependency impact |
|---|---|---|---|---|
| P0-4 | `core/dates.py` shared parsers (D2) | **keep** | Needed by LOAD-1 and reused by CORE2-4. | — |
| P0-5 | Rewire the loader and validation dates to the parser ◆ | **keep** | It sets the golden baseline before the CORE2 rewrite. Reviewers already settled this conflict (§7). | — |
| P0-14 | UX-4a/b: `str`/`Path`/single `Mapping` table input raises | **keep** | Probe: `load_embed(exams="exams.csv")` and a single dict each give only a `row_not_mapping` issue and load nothing. A `TypeError` is clearer. XS. | — |
| P1 UX-3 (additive) | `unused_columns` INFO; missing-identity issues name the physical column | **keep, reduced** | `unused_columns` is thrown away by CORE2-6 (`default_level_columns`) and nothing is unused under Q4. **Keep only** naming the expected physical column in missing-identity issues. | Phase 1 shrinks. |

The other rows above already give the verdicts for P0-6 to P0-9 (LOAD-3, 1, 2 and 6), P0-15 (I-7), P1 LOAD-11, P1 LOAD-13 and P1 I-8.

## 3. Move items: what the owning project would need to do

| Item | Owner | What they would do |
|---|---|---|
| **I-9** EMBED-row writer | embed-roi-curation (already there) | Keep `embed_box` and `embed_rows` as the canonical writer for regenerated ROIs. Add one round-trip test: write rows, `load_embed(images=…)` them, and compare ROI sets and frames. Document the covering rule in curation's README as *the* EMBED convention. embed-data-graph only documents that `ROI_coords` maxima are inclusive and that it reads them. |
| **ID-11** identity migration | embed-roi-curation | After ID-4/ID-5 (reduced) ship: load with `primary_space="orig", spaces=("anon", "orig")`, and drop `ORIGINAL_IDENTITY_COLUMNS` (or keep it as primary bindings). Replace `identity_table` + `EXPORT_IDENTITIES["anonymized"]` and `anon_paths` with `image.ids["anon"]`. Drop the `rois.source_path` override once I-7 ships. |
| **I-10** ROI lineage (drop here) | embed-roi-curation | No change: keep lineage in `metadata["translation"]`. If regenerated ROI tables should carry lineage, add it as columns in the written rows, and this library's raw store keeps them. |
D9 needs nothing from mammo-aligner: answer 5 settles that no typed orientation or FOV fields are added here.

## 4. Questions only the maintainer can answer

All seven questions are answered (§5). None remain open.

## 5. Maintainer answers (2026-11-24) and their effect

| # | Answer | Effect |
|---|---|---|
| 1 | Sentinel rows are possible; load them with no exam link | LOAD-12 → **keep**. |
| 2 | Mostly workable, but any table may carry several grains, and MagView must not be a hard-coded case | CORE2-3 → one `TableSpec` per table (default level + optional column→level map + per-level keys), overridable per load with `levels=`. MagView is just the one shipped spec with a full map. `TableSpec` moves from CORE2-12 into CORE2-3. |
| 3 | `anon` + `phi` alone is out of scope; `phi_anon` + `phi` and/or `anon` is likely | ID-6 → **keep, reduced** (resolve through learned pairs only). ID-5 regains secondary indexes. ID-12 regains table versions. ID-2 regains tests 6c, 6e, 6g and 7–10. |
| 4 | An export to EMBED-workable formats is required | I-9 is confirmed as **move → embed-roi-curation**. Curation's writer produces v1d. This answer was read as "yes, it stays in curation"; if you meant it should live in this library instead, I-9 becomes **keep** here. |
| 5 | Raw value plus alignment is enough | D9 is confirmed superseded. No typed orientation or FOV fields. O-5 closes, and the mammo-aligner move row is removed. |
| 6 | The pickle is the v1b metadata table; curation runs from v1b or v1c | The PACS row → **keep** (audit v1b with v1c). `release` stays as a provenance label (CORE2-12). |
| 7 | O1: v1b, v1c and v1d (and later releases) share the same anonymized IDs | O1 closes. There are exactly two spaces, `anon` and `orig`, hard-coded as a `Literal`, with no `register_space`. Rows from different releases join on `empi_anon`, `acc_anon` and the SOP UIDs with no crosswalk. Release stays a provenance label only (CORE2-12). |

### Is configurable multi-grain routing feasible? (answer 2)

Yes, and it is no more code than a MagView-only map, because the router needs per-level keys for MagView anyway. The generalization is the following.

- **Spec per table.** Each table has a `TableSpec(default_level, levels: Mapping[column or pattern, Level], keys: Mapping[Level, key bindings])`.
  - The router resolves the key of every level the row reaches.
  - It writes each column to the level its spec names, else to `default_level`.
  - Today's adapters already do the per-level work for MagView (`_project_core_rows`), so this generalizes existing code rather than adding a mechanism.
- **Per-load override.** `levels=` merges into the shipped spec, for example `{"images": {"study_date_anon": "exam", "PatientAge": "patient@exam"}}`.
  - A level whose key columns are not bound in that table raises a `ValueError` that names the missing keys.
  - A column is therefore never routed to an object it cannot identify.
- **Unresolved rows.** If a row cannot resolve the key of a mapped level (for example a MagView row with no finding), the column falls back to the next coarser level that the row did resolve. If the row resolves no level at all, the column stays in the unresolved payload. This is today's MagView rule, stated once for every table.
- **What stays out:** inferring levels from the loaded rows (core-redesign I4), generated maps, and release-scoped rules. The audit's constancy report is how a maintainer decides whether a shipped spec needs a map.

## 6. Notes for the lead and the other necessity reviewers

- **README §6 "C0 run" row.** It says "waiting for the extensions". Both have landed, so the audit can run now.
- **"dicom-pixel" leftovers.** `core-model-redesign.md` still stamps `"dicom-pixel"` in §1 item 6, §8.3, §11 and CORE2-10, after Q-A4 was withdrawn.
- **CORE2-10 and I-10.** CORE2-10 lists I-10 lineage as a prerequisite for `realigned()`. With I-10 dropped, `realigned()` should return values without lineage.
- **Duplicate `TableInput`.** LOAD-13 and TAB-2 both add a public `TableInput`. Land it once.
- **No-stub violations.** `loading.md` still has no-stub violations: LOAD-3 aliases, LOAD-6 legacy codes for one release, LOAD-8's one-release shape and LOAD-10 deprecations. They are moot under the migration policy, and implementers should ignore them.
