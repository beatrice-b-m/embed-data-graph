# embed-data-graph 0.4.0 roadmap (authoritative)

This is the single implementation roadmap, as of 2026-11-24. It merges:

- the lead's synthesis ([README.md](README.md));
- the two designs: [core-model-redesign.md](core-model-redesign.md) and
  [identity-spaces.md](identity-spaces.md);
- the four necessity-pass reports, including the maintainer's answers
  ([necessity/](necessity/)).

**Precedence.** Where any other review document disagrees with this file,
this file wins. README §5 and §5b (the phases) and the phase placements in
the design documents are superseded. Item IDs refer to those documents, which
give the full reasoning. §8 lists the specific overrides.

**Legend.**

- **◆** marks an observable change that gets one draft migration line.
- **(silent)** marks a change that produces no error for an unmodified
  consumer.
- Effort: XS is under 2 hours, S is about a day, M is 2–4 days, L is more.

## 1. Governing decisions (summary)

- **Scope (§0).** Present what EMBED contains: load everything, parse it into
  cleaner types where useful, and link it in the graph. Further processing
  and feature extraction from EMBED content are out of scope. Parsing
  alignment counts as data harmonization, so it is in scope.
- **Columns (Q4).** Every source column is kept on the object at its level,
  with sparse attributes and parsed typed views. There are no hand-written
  per-column rules.
- **Routing.** Each table has a `TableSpec` (default level, an optional
  column→level map, and keys for each level). The map can be overridden per
  load with `levels=`. MagView is not a special case.
- **Identity (Q7).** There are two hard-coded spaces, `anon` and `orig`.
  Supported workflows load `phi_anon` together with `phi` and/or `anon`.
  `anon` with `phi` and no bridge table is out of scope. Releases (v1b, v1c,
  v1d) join on the anonymized IDs.
- **Alignment (Q-A3).** mammo-aligner is a hard dependency. The library keeps
  no orientation or FOV types of its own; the raw values plus
  `image.alignment` are enough.
- **ROIs (Q8).** A continuous half-open `Box` is canonical in both libraries.
  One covering function converts it to EMBED's inclusive integers. It lives
  next to `from_embed_coordinates`, and curation imports it. The EMBED row
  writer stays in curation. The semantics are exactly those of the validated
  notebook `embed_box`, as set out in B20 and confirmed by the maintainer.
- **Python, CI and release.** Python 3.12, with CI on 3.12 and 3.13. One
  0.4.0 release. No deprecation stubs or aliases. The CHANGELOG entry is the
  migration table, plus a rebuild sentence and a pickle sentence.
- **ELP and curation are updated in lockstep (NQ-9).** Issue codes and
  context shape may change. ELP and curation are updated to match.
- **No process gates.** P2, the six-reviewer re-check, is dropped. Golden
  snapshots come first, and each ◆ commit's golden diff is its evidence.
- **Modality order (Q9), after 0.4.0.** Other-manufacturer mammograms
  (including Siemens per-frame DBT), then MR, then ultrasound. These are V2
  data, so 0.4.0 needs no `ImageStack`.

## 2. Stage A: housekeeping and goldens

**Status: done (2026-11-24) on branch `refactor/v0.4.0`.**

| Item | Commit |
|---|---|
| A1 | `825d3ef` |
| A2 | `ee24f93` |
| A3 | `772814b` |
| A4 | `e290b8d` |
| A5 | `3096791` |
| A6 | `2241083` |
| A7 | local deletion only |
| A8 | `b1988b2` |

Capturing the goldens exposed one unplanned bug, fixed in `1f781cc`.
`graph.unresolved_records` and `Patient.unresolved_clinical_records` were
ordered by string hash seed, so their order differed between processes. A
regression test runs the load under several seeds.

No observable library behavior changes in this stage. It can start now.

| # | Item | Notes |
|---|---|---|
| A1 | CORE2-11 Python 3.12 + REPO-10 dev deps + version `0.4.0.dev0` | `requires-python = ">=3.12"`; CI matrix `["3.12", "3.13"]`; mypy `python_version = "3.12"`; `AGENTS.md:25` (the 3.9 bullet, already approved) and `CONTRIBUTING.md:11`; declare `numpy` and `typing-extensions` in the dev group. Add an `Unreleased › Migration (draft)` heading. ◆ for 3.9–3.11 users. |
| A2 | D7a: remove the visualization tool | Copy `tools/visualization/` to `/Users/beatrice/data/projects/embed/embed-graph-vis` as-is. Delete `tools/visualization/`, `tests/tools/` and `tools/__init__.py`. Fix `CONTRIBUTING.md:71-72,79-81`. This must land before the first change to loader output. |
| A3 | D7b + REPO-1 + Q1: clean up the benchmarks | Delete `benchmarks/experiments/` and `profile_elp_inputs.py`. Rename `label_pipeline_loading.py` and its document to `projection_workload`. Cut the ELP sections and link commits `d774ed3`/`49420b0`. Update `benchmarks/README.md`. |
| A4 | REPO-4: decouple tests from `benchmarks/` | Move `fixture` and `assert_cardinality` to `tests/support/scale.py`, have the benchmark import from there, and drop `pythonpath = ["."]`. |
| A5 | Goldens (Phase S, reduced, plus CORE2-1's snapshot) | One synthetic fixture with edge rows: unkeyed, invalid accession, ambiguous, and unresolved pathology. One JSON snapshot, per table, of `records()` in column order, plus `report.issues` (code, severity, address), `validate` codes, and the typed attributes of every entity. Add a `--update-goldens` flag. |
| A6 | REPO-6: per-block docs tests | Parametrize the docs tests per code block, run every `examples/*.py`, and add a one-line fence rule to CONTRIBUTING. |
| A7 | REPO-13 | Run `rm -rf dist/` locally. No commit. |
| A8 | CORE2-1 synthetic memory case | One 150-column × 100k-row case in `graph_loading.py`, after A4. The budget is about 4 GB per million images (O-11). |

**In parallel, on the maintainer's side: the C0 audit.** Run
`reviews/audit/embed_coverage_audit.py` once on the server, with:

- v1b (the PACS pickle) and v1c image metadata;
- MagView `anon` and `phi_anon`;
- the image `phi_anon` tables;
- the **WIP V2 MG and MRI metadata**, whose column lists feed the later
  `ImageStack` design.

Pass `--version` for each table. The audit output is needed only before C2
(`TableSpec`s) and C6 (the parser list). It also answers LOAD-12 and Q-A1.

## 3. Stage B: correctness fixes and decided behavior

**Status: done (2026-11-24) on branch `refactor/v0.4.0`.** Every observable
change has a draft line under `CHANGELOG.md` → Unreleased → Migration (draft).

| Item | Commits |
|---|---|
| B1 | `55fb343` |
| B2 | `6148222`, `95134d7` |
| B3 | `b06390d` |
| B4 | `20e7f3c` |
| B5 | `ab5068c`, `5a23772` |
| B6 | `1e96227` |
| B7 | `8d70e71` |
| B8 | `730a399` |
| B9 | `854fdcd` |
| B10 | `5ea014c` |
| B11 | `ac8bdc8` |
| B12 | `1573da6` |
| B13 | `cd89dbf` |
| B14 | `e42f4df` |
| B15 | `7bc2555` |
| B16 | `c8ebd87` |
| B17 | `5a9be7e` |
| B18 | `9ee9beb` |
| B19 | `56cbe26` |
| B20 | `98c77f0` |
| B21 | `9281f43` |
| B22 | `658472b` |
| B23 | `1afc59f`, `106538d`, `091e96e`, `8dd8127`, `7c0bdc3` |
| B24 | `eb051c7`, `0419541`, `bf6884c`, `ff69648`, `177a84a`, `1062ab9`, `53bd803`, `8696a78`, `b388090` |
| B25 | `9366817`, `0efeeb2` |
| B26 | `9cddba0` |
| B27 | `ebedeca` |

Notes from implementation:

- `ab5068c` went in with failing tests (a pipe hid pytest's exit status) and
  was fixed by `5a23772`. Test chains now run under `set -o pipefail`.
- B21 reorders `Finding` to `(accession_number, finding_number, *,
  laterality, ...)`, following the key; old positional calls raise.
- B24's `TableCounts` and B25's `Selection`/`IssueSeverity` are new root
  exports. The supported surface is now the table in `docs/api.md`, checked
  by `tests/packaging/test_public_surface.py`.
- B26 and B27 were verified against the code they replaced before it was
  deleted: identical patient scope on the golden and scale fixtures
  (including after mutation), and identical selection records for 64
  selections across all 20 tables.
- Deviations from the notes below: B26 keeps the old scan's order
  (registry, procedure, pathology, then claiming exams) rather than `KINDS`
  order, so pop and partition order are unchanged. CORE-6 adds a `Level`
  fallback overload returning `Optional[MutableEntity]` instead of dropping
  the fallback entirely, so a variable typed `Level` still type-checks.

Each commit carries its golden diff and one draft migration line.

| # | Item | ◆ | Notes |
|---|---|---|---|
| B1 | D3: extract landmarks and localization | ◆ | Move them to `/Users/beatrice/data/projects/embed/mammo-landmark-pipeline` as snippets with a provenance note. This covers `imaging/landmarks.py`, continuous anatomy and the quantizers, the image `landmarks` field, `add_landmark`, `breast_geometry`, and the coordinate-system doc (leave a pointer). |
| B2 | D2: dates | ◆ (silent) | Add `core/dates.py`: `parse_clinical_date` (naive UTC, used only by projection) and `parse_clinical_day` (the reported day). The grammar is ISO, `YYYYMMDD` as text or integer, and `MM/DD/YYYY`. Both parsers treat `NaT`/NaN as missing. Rewire the loader, `patients._iso_day`, validation and `tabular._date`, and let `as_of` accept ISO text (UX-13 remainder). |
| B3 | LOAD-3: `value_parse` WARNING | ◆ | `context={"grain", "identity", "field", "value"}`. |
| B4 | LOAD-1: canonical procedure-date identity | ◆ (silent) | Uses `parse_clinical_day`. Unparseable dates keep their stripped text and emit `value_parse`. |
| B5 | LOAD-2 (reduced) | ◆ (silent) | One comparison function inside today's `_combine`/`_severity_differs`; CORE2-5 reuses it later. Payload fields compare as normalized text. |
| B6 | LOAD-6 (part) + LOAD-12/D5 | ◆ | Emit `rows_outside_graph` once per table, at INFO. Sentinel rows (`999`) in image or history tables **load without an exam link**, with one INFO issue per table. Identity tables keep today's diversion. |
| B7 | UX-2: `validate(graph)` visits every entity | ◆ (silent) | |
| B8 | UX-8a: JSON-safe `to_dict` | ◆ | Handle `date`, `datetime`, `Timestamp`, `NaT` and NaN in `plain_value`. |
| B9 | UX-8b (minimal): pickle and deepcopy | | Make `Issue.context` picklable, and rebuild the `id()`-keyed indexes in `__setstate__`. |
| B10 | CORE-12 | | `partition_by_validation` keeps `source_scope`. |
| B11 | UX-4a/b | ◆ | `str`, `Path` and single-`Mapping` table inputs raise `TypeError`. `graph.procedure(tuple)` coerces the tuple or raises. |
| B12 | I-7 | ◆ | ROI `source_path` follows the image's path binding. |
| B13 | Q3 | ◆ | Remove MagView's `clock_code=` parameter and its parser. The clock is still parsed from `location`. |
| B14 | D1 / CORE-3 (reduced) + the UX-12 message | ◆ | `add_exam` calls `attach`, which adds a claim and reconciles. `detach` removes the claim. Keep today's `ValueError` for any different owner. A cascaded-collision error names the entity the user changed. These become one "ownership verbs" migration row. |
| B15 | CORE-4 (reduced) | ◆ | Remove `claim_patient`. List the remaining verbs in `docs/api.md`. |
| B16 | D4: `record_key` digest | ◆ (silent) | Compute the digest once and use it for `unresolved`, `unresolved_values` and `issues.entity_key`. Lockstep with ELP (§7). |
| B17 | D6: `update()` typo guard | ◆ | Raise in 0.4.0, unless `allow_new=True`. The check runs in `MutableEntity._check_update_names`, on the names the caller passed. Under Q4 it also rejects source column names. |
| B18 | Q5 / ALIGN-8: remove ROI transforms and metrics | ◆ | Remove `realign`, `resize`, `iou`, `intersection_area`, `containment_ratio` and `center_distance`. Keep `centroid`. |
| B19 | UX-9 / MODEL-11 (reduced) | ◆ | Add `y_stop`/`x_stop`, remove `y_max`/`x_max`, store a `Box`, and rename `**metadata` → `**options`. Remove the `frame_indices` alias after curation renames its 9 uses (§7). |
| B20 | Q8: the EMBED covering function. **Confirmed by the maintainer (2026-11-24): port `embed_box` as-is,** including inverted boxes covering the pixel at their start. | | **The rule to port is the validated notebook `embed_box`** (`run-curation.ipynb`, `run-mr-curation.ipynb`), **not** the old library's `export.inclusive_box`. The roadmap's first draft cited the old one, and the curation session caught it.<ul><li>Snap values within **1e-6** of an integer.</li><li>Floor the starts, and take ceil(stop) − 1 for the stops.</li><li>A **zero-extent axis** (points, axis-aligned lines, MR line annotations) covers the pixel that contains it.</li><li>Clamp to the image.</li><li>Return **`None`** (a typed outcome, not an exception) when the box is non-finite or wholly outside the image.</li><li>Raise only on wrong argument types.</li></ul>**Inverted boxes** (stop < start, which `Box` accepts) are treated like a zero-extent axis and cover the pixel at their start, as in `embed_box`. Implementation: place it next to `from_embed_coordinates`, and add a round-trip test (load → write) over integer boxes plus the point, line and off-image cases. Clamping happens only here. |
| B21 | MODEL-7 (reduced), MODEL-13 (reduced), MODEL-15 (reduced) | ◆ | Strip `image_id`/`roi_key`. Coerce `source` on Patient, Exam and Finding. Make the parameters keyword-only after the key on `Finding` and `Patient`, but **not** on `RegionOfInterest`. |
| B22 | MODEL-3 (reduced) | ◆ | Move `UnkeyedRegistryEntry` and `UnresolvedClinicalRecord` into `clinical/incomplete.py`. |
| B23 | Additive navigation and typing | | MODEL-8 upward navigation and typed `exam`/`image`. MODEL-9 `Pathology.patient_id`/`procedure_identity`/`record_id`. UX-14. UX-4c `Code.matches`. I-11 `frame_provenance: Literal[...]`. MODEL-16 docstrings. |
| B24 | Additive UX | ◆ (CORE-6 only) | UX-1 reprs (keys only; no `source_values` and no secondary-space IDs). UX-5 errors list the valid choices. TAB-8 `TableName`/`TABLE_NAMES`. CORE-6 (reduced): `kind: Level`, and `get` raises `ValueError`. TAB-1 `tables(names=)`, with the benchmark extended first. TAB-11 pandas extra. UX-3: missing-identity issues name the physical column. LOAD-11 docstring. ALIGN-4 docs. |
| B25 | D8 + REPO-3 | ◆ | Root-export `Selection` and `IssueSeverity`. Make `magview`, `histories`, `procedures_pathology`, `ensure_graph`, `load_clinical` and `load_imaging` private. Rewrite `test_magview_location.py` through `load_embed`. Add the public-surface table and its parity test. |
| B26 | CORE-2 (reduced) | | `_members` reads the incremental indexes, ordered by `KINDS`. Delete `_patient_scope`. Declare `_source_aliases` on `MutableEntity`. The golden snapshot pins the order. |
| B27 | CORE-7 (reduced) | | Selection filters the source graph's rows by member set (`project(graph, names, members=…)`), using one shared `_issues_for`. It no longer builds a fake graph. |

## 4. Stage C: the CORE2 and identity core

**Status: complete (2026-12-03, C9 merged in PR #49).** Done without the C0 audit:

| Item | Commits |
|---|---|
| C1 | `fc86da9` |
| C2 | `eec869c` (`TableSpec` per table, `sources.embed.specs`), `2c084f9` (spec structure tests), `4dd9bc9` (public `resolve_columns(columns=, *, levels=)` → `ResolvedTable`; reversed-map errors), `d5cf917` (docs), `0714117` (typing). Golden unchanged. |
| C3 | `3721aaf` |
| C9 | Branch `claude/c9-schemas`: `55df003` (load-time date checks), `e1a403f` (projection-time `missing_date`/`invalid_date` removed) ◆, `fdc93f5` (golden schema order test), `402bee4` (schemas generated from views), `959fd0c` (`dbt_form`, `view_modification`, `recovered_*`), `0224b3b` (`exam_pathology`), `72891d2` (`source_columns=`/`spaces=` → `src.<column>`), `26ffd40` (`to_dict(source=True)`), `48d97f4` (generated `docs/columns.md`), `1b8723e`, `e673bc7`, `ed14a60`. Stage C complete once merged. |
| C8 | Branch `claude/c8-parsers-356fe6`: `9eccf40` (`PIXEL_SPACING`, `YES_NO`), `e6eb9ff` (image fields as views; spacing feeds `realigned()`), `fe236e8` (D-d: `frame_count` from `NumberOfFrames` only) ◆, `01c1dae` (13 image columns), `e51a7f9` (MagView `loc` → `Pathology.biopsy_location`, `BREAST_LOCATION` codes), `ce0b009`, `aa7ac51`, `2ec2b72`. |
| C7 | Branch `claude/c7-views-7b8995`: `94eee87` (`source_code` in parsers; `YYYYMMDD.0`), `db5ed6a` (registry decimal codes; NAACCR laterality), `c2bc4cc` (views for exam and image attributes; lenient enums; `CLINICAL_DAY`), `ef41dc7` (zero life-event ages missing), `a0d5990`, `5c65102` (location warnings as issues; depth grid codes) ◆, `f167ca4`, `1125353` (`unexpected_finding_number`), `33036be` (multi-release compare by meaning), `1eb43b8` (every parse failure is `value_parse`) ◆, `c9dd4fc`. |
| C11 | Branch `claude/c11-projection-5dbc16`: `7ba16cc` (`SourceValues.to_dict(spaces=)`, `core.identity.projection_spaces`), `a4052fa`/`cfe01b6` (`DatasetGraph.without_space`), `5df1c1f` (`primary_space`/`contains_phi` in `repr`), `121209d`, `f4f6ab3` (reduced ID-2 tests), `38b0795`, `3969c44`, `1013c91`. Golden unchanged. Conflicts with C7 only in `core/source_store.py`. |
| C6 | `7226cd0` (one public `TableInput`), `5e5274e` (repeated CSV header rows skipped, INFO), `569c1c5` (D-a registry key) ◆, `4cb7cf1` (D-b pathology key) ◆, `82d8b1d` (level router, `load_embed(levels=, release=)`), `d1cbdff` (K17 `exam_patient_conflict`/`series_patient_conflict`), `b71cad0` (LOAD-8), `983a367` (issue subjects), `5d3cdc2`. Retained memory about 3.3 GB per million images, inside the 4 GB budget. |
| C10 | Branch `claude/c10-alignment-42f3ec`: `aecccce` (mammo-aligner `v0.4.0` dependency), `c5ca6db` (`image.alignment`, `realigned`, `AlignmentUnknownError`), `37ae837` (alignment columns) ◆, `d4779b2`, `c29427c`, `b91fa03`. Merges after C6 (conflicts in `CHANGELOG.md` and `core/tabular.py`; its strict-xfail load test flips once C6's raw columns land). |
| C4 | `10a0dba` (codes), `5e82ab3` (`primary_space`, `ids[space]`, per-space indexes, `space=` lookups), `32c4684` (`sources.embed.spaces`: pairing, exceptions, version detection), `8f4a880` (`load_embed(spaces=, table_versions=, phi_pairs=)`), `732ab77`, `6b8b0da` (◆ last-four path parse), `bb3ff6b`, `ccd38ac`, `4ce6de8`, `d686cb4`, `7479375`, `5df44b7`, `bf2b8b1`, `cd98667` (ambiguous pairs both ways). Golden unchanged. |
| C5 | `cb506e5` (one reconcile engine, `conflicting_value`), `9bf87b4` (code registry, `Issue.subject`) |

Waiting:

- **C2 → C6 hand-off:** C2 declares D-a (registry key) and D-b (pathology key)
  in the specs only. C6 changes the loader identities, drops the
  `registry_id` requirement from `DEFAULT_COLUMNS["registry"]`, adds
  `load_embed(levels=)` (passed to `resolve_columns`), and implements the
  MagView fallbacks (no finding → exam; no finding → procedure key for
  pathology).
- **C6 open items (2026-12-02):**
  - K1b server check: do `pdate_anon` or `spec*` columns separate the
    remaining multi-row procedure × finding pathology groups? If so, the
    key gains that column (◆).
  - History and body-measurement columns are not yet stored raw: they have
    no entity of their own.
  - Multi-release compare normalizers (`2153` vs `2153.0`) move to C7.
  - A later load that moves an image to another patient is not yet
    blocked (imaging adapter; after C10 merges).
  - `loader.py` was not split further (LOAD-7).
  - C7/C9/C11 inherit the notes in the C6 hand-over (outside git).
- **C9 notes (2026-12-04):**
  - A conflicted raw value projects as JSON text `{"conflict": [...]}`
    (the design said None, which would drop data).
  - An unreadable pathology report date is now None, with `value_parse`;
    its text stays in `source_values`. A missing date is no longer an
    issue.
  - `exam_pathology` shifts positional `TABLE_NAMES` indexes (21 tables;
    migration line).
  - `core/tabular.py` imports `sources.embed` lazily to avoid a cycle.
  - The adapter grains (patients, findings, procedures, pathology,
    registry) still have hand-declared typed columns, not views.
  - Projection benchmark against `main`: all-tables time and peak and
    retained memory are unchanged; load memory is about 24% higher in the
    largest case.
- **C8 open items (2026-12-03):**
  - `realigned()` falls back to `ImagerPixelSpacing` when `PixelSpacing`
    is absent, so GE 2D images report detector-plane spacing.
  - No EMBED table has `NumberOfFrames`, so `frame_count` is None on real
    loads; `images_in_acquisition` keeps the old value.
  - MagView `loc` is stored as a code, not a breast position, because the
    position needs `bdepth`. `bside`, `bdepth` and `bdistance` are not
    parsed, and `LossyImageCompression` is not bound.
  - **Tooling:** `tools/generate_embed_vocabulary.py` no longer runs: the
    `embed-context` CLI has no `feature` subcommand. The `BREAST_LOCATION`
    block was written by hand in the generator's format. Fix the generator
    against the current CLI before Stage D.
  - C9 must keep the `_row`/`_column` spacing columns, or treat a change as
    ◆. `biopsy_location` is typed in the adapter, not in a view.
- **C7 open items (2026-12-03):**
  - Views cover exam and image attributes only. Findings, patients,
    procedures, pathology and registry keep adapter parsing: their
    grouping keys are not in the raw store.
  - C9 must move pathology report-date and registry diagnosis-date checks
    to load time before it deletes the projection-time date checks.
  - The history flag written `"1"` reports `value_parse`. A server check
    should show whether EMBED writes 1/0 for these flags before the parser
    accepts them.
  - A registry ID read as text `"1.0"` would not match MagView's `1`
    (S4-006). Parquet loads read it as a float, which normalizes; CSV
    text does not yet.
  - Multigrain loads are about 8% slower than after C6; memory per image
    is unchanged.
- **C11 notes:** `spaces=` lives on `SourceValues.to_dict`, and C9's
  `src.*` columns must call `projection_spaces`. `without_space` also
  drops issue entries and unresolved-record columns that name the removed
  space, so `contains_phi=False` holds. It works on a copy and rewrites no
  value. Graphs keyed by original IDs through `columns=` keep
  `contains_phi=True`.
- **C10, Q-A2 decided (maintainer, 2026-12-02):** out-of-bounds ROIs are
  common and must not be rejected by default. `realigned()` takes
  `out_of_bounds="clip"` (default, clipped ROIs listed) or `"raise"`; the
  stored ROI is never changed. Pixel
  spacing stays `None` until C8 plugs into `_stored_pixel_spacing()`.
- **C4 → C6/C11 hand-off:** the router must store raw columns from the
  pre-rewrite row (C4's identity pre-pass rewrites bound columns to the
  primary space). Deferred: the MR exceptions family (with the MR table),
  per-space dates/ages on entities (C6 raw store), procedure/pathology
  secondary identity, the INFO space issues, and C11's projection items.
  Shared secondary values are kept on every holder and lookups return
  None rather than choose (K4), unlike the design's clear-both rule. The follow-up
  checks (`reviews/audit/audit_followup_checks.py`) confirm them and settle
  smaller details; their results adjust C2/C4 but do not gate starting.
- **C6–C9, C11:** C2, in dependency order.
- **C10:** C2. mammo-aligner `v0.4.0` is tagged (§7).

### C0 audit outcome (2026-11-30)

The audit ran over ten tables (v1b/v1c image metadata, the v1b PACS pickle,
MagView anon and phi_anon, the registry, WIP V2 MG cleaned and raw, V2 MRI
expanded and reduced). Five review sessions checked it by topic. Their
findings and counts live outside git, with the maintainer's audit outputs; the
conclusions that change this roadmap are below.

**Decisions (maintainer, 2026-11-30):**

| # | Decision | Confirmation |
|---|---|---|
| D-a | **Adopted.** Registry key `(empi_anon, TUMOR_RECORD_NUMBER)`; `cancer_outcome_registry_id` becomes a nullable attribute that MagView points at. It is too often null, and too coarse, to key tumors. ◆ | K2: pair unique. Duplicates would be reported as duplicate identities, never merged. |
| D-b | **Adopted.** MagView pathology keyed by procedure × finding `(empi_anon, procdate_anon, type, bside, acc_anon, numfind)`. `path*`, `path_severity`, `technique`, `biopsite`, `loc` and `bdistance` move there from procedure. ◆ | K1. Residual variation surfaces as `conflicting_value`. |
| D-c | **Adopted.** C4 settles original-only names (DICOM date elements, MRN aliases, `OtherPatientIDs`, `SOPInstanceUID_original`) by table version, like DICOM tag names. | — |
| D-d | **Adopted.** `frame_count` stops reading `ImagesInAcquisition`, which is not a frame count outside Hologic v1; it reads `NumberOfFrames` when present, and `ImagesInAcquisition` stays its own raw attribute. ◆ | K8. |
| D-e | **Settled: `PatientID` is the EMPI.** Keep the `empi_anon → PatientID` exception. `cmrn`, `ejcmrn` and `euhmrn` are site-level MRNs merged into the single `empi`: they load as original-space patient attributes (bind, don't drop) but are **never** identity keys or pairing candidates. | K3 confirms. |

**Meanings from the maintainer:** `open_data_flag` marks patients included in
the public credentialed-access EMBED Open Data release (v1 cohorts 1 and 2).
`ethnic` is a self-reported race code; its dictionary is not known. `dstatus`
is unknown. These go to the embed-mcp change list; the library keeps the
raw values.

**Missing states and odd keys (maintainer, 2026-11-30):**

- `Unknown` and `Not Recorded` stay **distinct** missing states, as written.
  Views must not merge them into one null.
- `numfind 0` is probably not a valid finding number, but this is not
  confirmed. Such rows load as findings like any other (bind, don't drop),
  and C7 flags each one with a registered WARNING, for example
  `unexpected_finding_number`, whose subject is the finding. Its context names
  the value, so users can filter these findings.

**Scope changes by item:**

- **C2:** spec drafts exist for MagView (full map), image metadata and the
  registry. A spec check is one-way: a mapped level must be constant at that
  level. `suggested_level` is not used as a rule. `registry.vital_status` is
  patient-level. Registry and MagView `dt_*`/birth columns get date roles;
  life-event ages get age roles. V2 MG and MRI specs stay after 0.4.0 (Q9).
- **C3 follow-ups:** move `source_code` (`1.0` → `1`) into `core/parsers.py`
  and use it in `vocabulary_parser` for decode and compare. This blocks C7.
  Accept `YYYYMMDD.0`. `EXAM_AGE`'s upper bound depends on K7.
- **C4:** the strip rule plus four exceptions covers every table. Remove
  `empi` from the image candidates and `acc_anon`/`empi_anon` from MR. Learn
  pairs only where both sides are populated. Tests cover a UID identical in
  both spaces and a placeholder anon value. Registry and MRI resolve at the
  patient level through MagView pairs.
- **C6:** `linkedaccession_anon` is set-valued per exam. An exam or series
  key meeting two patients raises an identity issue and is never re-parented.
  Compare normalizers keep multi-release image loads from conflicting on
  formatting. A stray header row must not create an image.
- **C7:**
  - lenient enums keep the raw `ViewPosition` and `FinalImageType` codes;
  - dates go through `CLINICAL_DAY`;
  - depth digits are grid codes, not unknown;
  - registry `LATERALITY` uses NAACCR codes, not the `Laterality` enum;
  - zero life-event ages map to missing if K7 confirms.
- **C8:**
  - YES/NO implant flag;
  - pixel spacing parsed from tuple text;
  - `WHOLE_NUMBER` for `BitsStored`, `SeriesNumber` and `InstanceNumber`;
  - `NUMBER` for thickness and force;
  - add `SliceThickness`/`SpacingBetweenSlices`;
  - parse MagView `loc`, since the catalog codes it.
- **Image paths (C6, ◆):** no audited path has a `cohortN` parent. Parse the
  last four components.
- **C10:** `PatientOrientation` is tuple text everywhere. Alignment comes from
  orientation first, then FOV, then IOP. Unknown is expected for GE Pristina
  v1 DBT, Fuji and Siemens slices. MR gets no alignment. FOV trust depends on
  K13.
- **D1:**
  - time columns need left-padding as well as text reads;
  - ROIs come from v1c when several releases load;
  - declare image table versions;
  - never derive age from anonymized dates.
- **CORE2-13 (after 0.4.0):** the image-stack requirements are recorded with
  the review. A series is not a stack in MG or MR.

### Follow-up check results (2026-11-30)

Image date and accession inconsistencies within studies (K16) are known
upstream PACS artifacts and are out of scope (maintainer). Other results:

- **D-a confirmed (K2).** `(empi_anon, TUMOR_RECORD_NUMBER)` is unique. Some
  registry-id groups hold several tumor records, as expected.
- **D-b holds, but is not a complete grain (K1).** The procedure × finding key
  cuts within-group variation in pathology columns, but about half of the
  remaining multi-row groups still differ. Several pathology results can share
  one target.
  - C6 keeps the key.
  - Residual differences become `conflicting_value`, and the raw values stay
    in the source store.
  - While implementing C6, check whether `pdate_anon` or a specimen column
    separates them. If one does, add it to the key. ◆
- **D-e (K3).** In the v1b PACS pickle, `PatientID` equals the EMPI for every
  patient that is in MagView; no MRN ever matches. V2 is pending a rerun:
  the first run's join compared integer with text IDs, fixed in `d5eef2d`.
  K18 checks the V2/MRI/registry ID space.
- **C4 exceptions (K4).**
  - `acc_anon → AccessionNumber` **stays** (maintainer, 2026-11-30). It is
    the image tables' own crosswalk, needed when MagView is not loaded. It is
    not 1:1 in the image pickle: anon→orig is effectively functional, but many
    original accessions map to several `acc_anon`. That is a data-quality
    issue, not a reason to drop the mapping.
    - Unambiguous pairs resolve normally.
    - A lookup that meets several partners raises `ambiguous_phi_pair` and
      stays unresolved; it never picks one.
  - `study_date_anon ↔ StudyDate` has a constant offset per patient. Keep it.
- **D-c confirmed (K5).** DICOM `ContentDate`, `SeriesDate` and
  `AcquisitionDate` are unshifted originals.
- **Paths (K6).** In every table, the last four components are patient, study,
  series and SOP. The parent directory is not `cohortN`. 3D paths add a level
  above the patient, and UID components equal the anonymized UIDs. Parse the
  last four components and drop the parent check. ◆ *Superseded by #63
  (2026-12): paths are never parsed; identifiers come from UID columns
  (`SOPInstanceUID_anon` and partners), which V1c needs added.*
- **Ages (K7).**
  - Exam age tops out at 89. `EXAM_AGE` 1–89 stands; negative ages exist,
    and `validate` flags them.
  - Life-event ages (menarche, menopause, pregnancy) are 0 on most rows: 0
    means not reported, so the views map it to missing.
  - `livebirths` 0 is a real value.
- **D-d stands (K8).** No V2 Hologic 3D row has `ImagesInAcquisition` 1, but
  the field is still wrong as a frame count for GE DBT, Siemens slices and MR.
- **Hidden value lists (K9):**
  - v1 `FinalImageType` is 2D, 3D, cview, ROI_SSC, ROI_SS or other; V2 has
    only 2D/3D. The lenient enum is confirmed.
  - `LossyImageCompression` is written `0.0`/`1.0`, which `FLAG01` reads.
  - `ImageLaterality` also holds `B` and, in V2, `U`.
  - The registry's `*_MISSING_DATE_PART` flag is only ever `D` (day imputed).
- **Registry and MagView meanings (K9–K11):**
  - T/N/M stage columns are ranges derived from the stage group, not recorded
    TNM.
  - The receptor derivation is confirmed, including code 30 passed through.
  - `mdelayed.1` duplicates `mdelayed`.
  - 0 is a fill value in pathology size and node counts.

  These go to embed-mcp. C7 adds no special case beyond the zero ages.
- **Alignment (K13).** Orientation and FOV agree wherever both are known
  (Hologic, GE, Lorad); only a handful of rows differ. C10's order
  (orientation, then FOV, then IOP) is confirmed, and FOV is a trustworthy
  fallback. Siemens DBT slices have neither, as expected.
- **Imaging data notes (K12, K15, K17):**
  - Siemens DBT slices are stored as CT Image Storage. Any V2 SOP-class
    filter must keep them.
  - v1 Hologic DBT rows carry no pixel spacing.
  - GE 2D rows carry only `ImagerPixelSpacing` (D1 docs).
  - A few MR accessions and series span two patients. C6 raises an identity
    issue for them, as planned.
- **C12:** folded into C6. `Provenance.release` exists since C1; the
  `release=` argument lands when the router first writes segments.

Notes from implementation:

- C3 scopes each plausibility range to the class that declares the field;
  every class carrying one of those attribute names was checked first, so
  `validate` output is unchanged.
- C5 keeps every issue's `kind`/`entity_key` identical (ELP reads them). A
  pytest plugin compared each load issue's explicit subject with the old
  inference over the full suite before the inference was deleted. Subjects
  the inference never found stay None for now: MagView location warnings,
  `duplicate_finding_number` and most image issues. **Decided
  (2026-11-30): C6 assigns them subjects** (◆; the `issues` table's
  `kind`/`entity_key` change for those rows).
- **Decided (2026-11-30):** `conflicting_image_values` → `conflicting_value`
  moves from ERROR to WARNING, as committed in `9bf87b4`.
- ELP switches `conflicting_clinical_values` to `conflicting_value`
  (filter on `grain`/`field`) when it adopts 0.4.0, per §7.

The order follows the dependencies. Each commit is golden-equal, except where
marked ◆.

| # | Item | ◆ | Notes |
|---|---|---|---|
| C1 | CORE2-2: source-value store (reduced) | | Segments with layout interning. Accessors `raw`, `where` and `by_segment`, but no `source_status`. Pickle and deepcopy through B9. |
| C2 | CORE2-3 (reduced) + ID-3 + REPO-11 | ◆ | One `TableSpec` per table: default level, optional column→level map (exact names or patterns), keys for each level, and identity, space and role for the key columns. The MagView spec ships with a full map. A `levels=` override applies per load, and an unreachable level raises with the missing keys named. Add a **public column resolver** to replace the private `resolve_columns`. Add `columns=`/override validation, including detection of reversed mappings (UX-5). There is no generator, no shipped evidence and no release-scoped rules. Check the shipped specs against the C0 constancy output. |
| C3 | CORE2-4: parser registry | | Scalar parsers reuse B2's dates. Plausibility ranges move into the parser declarations (CORE-10). PEP 695 generics are allowed. |
| C4 | ID-12 (reduced), ID-4 (reduced), ID-5 (reduced), ID-6 (reduced) | ◆ | ID-12: the strip-`_anon` rule plus a reverse map, an exceptions table seeded from C0, `table_versions=` (declared, else detected; never from DICOM tag names), and one per-load override map. Codes: `undetermined_table_version`, `table_version_mismatch`, `ambiguous_phi_pair`. ID-4: leave PHI out unless requested; a `phi` table without `orig` raises. ID-5: `entity.ids[space]`, `DatasetGraph(primary_space=)`, `contains_phi`, secondary-space indexes, and `space=` on `patient`/`exam`/`finding`/`source_image`/`image_at_path`. ID-6: one-space rows resolve only through learned pairs, otherwise `missing_primary_identity`. |
| C5 | CORE2-5 (reduced) + LOAD-6 (reduced) + TAB-3 (reduced) | ◆ (silent) | One reconcile engine with `Conflict`. There is **no** cross-table INFO in refresh mode. The issue registry is a `code → severity` map, with a test that every emitted code is registered. The loader stamps `Issue.subject` and the inference fallback goes away. Codes may be renamed, for example `conflicting_value`; ELP updates in lockstep. |
| C6 | CORE2-6: the level router | ◆ | Every column of every table is written to its level after identity resolution. This absorbs LOAD-5 (acceptance test), LOAD-7 (file layout), LOAD-8 (the unresolved store, landing here, with MODEL-3's snapshot setter), TAB-2 (dead parameters removed during the rewrite) and LOAD-13 (one public `TableInput`). It also absorbs C1, C2, D9 and I-3. `default_level_columns` is reported only for specs that have a map. Every issue gets an explicit subject, including MagView location warnings, `duplicate_finding_number` and image issues (decided 2026-11-30). |
| C7 | CORE2-7: views | ◆ | Typed attributes are materialized from views, and the constructors stay unchanged. Per-adapter parse codes are replaced by `value_parse`. MagView location warnings become `Issue`s (MODEL-10), and `FindingNormalizationEvidence` is deleted. |
| C8 | CORE2-8 (reduced): new parsers | ◆ | Parse `PixelSpacing`/`ImagerPixelSpacing` to `(row, col)` floats, `BreastImplantPresent` as a flag, and `BodyPartThickness`, `CompressionForce`, `BitsStored`, `SeriesNumber` and `InstanceNumber` as numbers. **No** orientation or FOV views, and no parsers for text columns (`ProtocolName`, `ContentTime`, device, laterality sources, `FieldOfViewOrigin`). Docs say to read time columns with `dtype=str`. MagView `loc` is parsed only if the catalog codes it. |
| C9 | CORE2-9 (reduced) + TAB-6 (reduced) + UX-6 (reduced) | ◆ | Grain schemas are generated from views, with a golden order test. Raw columns are available only as opt-in wide `src.<column>` columns via `source_columns=`; there is no long `source_values` table. Add `to_dict(source=)`. Add the `exam_pathology` resolved table. `dbt_form`, `view_modification` and `recovered_*` come for free. Delete the projection-time `missing_date`/`invalid_date`. There are no history tables and no structural parent columns. |
| C10 | CORE2-10 (reshaped) | ◆ | mammo-aligner becomes a dependency (git tag). `image.alignment` is an aligner `Alignment`. `image.realigned(pixels=None, target=None)` returns a view with `pixels`, `rois`, `shape`, `pixel_spacing` and `alignment` in the target frame. `roi.realigned(target)` covers single ROIs. Project `alignment_chest_wall` and `alignment_superior`. An unknown alignment raises `AlignmentUnknownError`, naming the inputs that were missing. Realigned copies carry the target frame label. Requires mammo-aligner A6 or A4 (§7). **O-5:** after curation's cutover, delete the library's `PatientOrientation`, `OrientationDirection`, `FovRotation` and `FovHorizontalFlip`. |
| C11 | ID-7 (reduced), ID-8 (reduced), ID-2 (reduced) | ◆ | `spaces=` on raw projection only. `without_space("orig")`, with `contains_phi` shown in `repr`. The reduced test set from the identity spaces review. |
| C12 | CORE2-12 (reduced) | | `release` is a provenance label only. `SourceTable`/`sources=` are deferred until the V2 tables. |

## 5. Stage D: docs and release

| # | Item | Notes |
|---|---|---|
| D1 | DOCS-1: one docs pass | Covers REPO-5 (one home per topic), TAB-9 (with the generated column reference from C9), UX-7 (task index and the four-channel diagnostics map), a CORE2-14 contract section with `examples/source_values.py`, the ALIGN-9 recipe, ID-10, and a "read time columns as text" note. |
| D2 | REPO-7b: release | Compile the migration table from the draft lines: kind, old, new, action, silent. Backfill only the breaking #20–#38 items. Fix or remove the hard-coded version strings. Run the server verification script once on 0.3.1 and 0.4.0: row and issue counts, natural keys for procedures and images, peak memory and load time. Tag `v0.4.0`. Update ELP. **Gate:** bump curation's pinned SHA only **after curation's cutover has merged**. The old curation code breaks on B19, and the cutover also brings the mammo-aligner adoption that O-5 (in C10) waits on. The curation session will report when it merges. |

**Status (2026-12-03): released.** `v0.4.0` tags `30ecd6f` (PR #54's merge). ELP's bump is next; curation's pin still waits for its cutover.

- **D1:** branch `claude/d1-docs-8552a1`, 14 commits `9014385`…`666d190`. Adds
  `examples/source_values.py`, the contract "Source values" and "Identity
  spaces" sections, the task index and four-channel diagnostics map, the
  `out_of_bounds=` recipe and a rebuilt `tabular.md`. Docs name no version;
  they link the tag list. Open: ER/PR codes 7 and 9 are described differently
  in `api.md` and the receptor docstrings (needs the registry catalog); no
  label recipe, since there is no ELP link yet.
- **D2 (code side):** branch `claude/d2-release-4d8590`: `d39bbce` (migration
  table under `0.4.0 — YYYY-MM-DD`), `3604a8e` (vocabulary generator on the
  embed-context 0.11 CLI), `6a81b0c` (`reviews/audit/release_verification.py`:
  aggregate output only, salted key digests under `--private`), `640a7e5`
  (version 0.4.0). Maintainer decisions (2026-12-03):
  - regenerate `vocabulary.py`, taking the catalog's rewording of
    `GYNECOLOGICAL_PROCEDURE` `OS`;
  - keep the six issue-code rename rows marked silent (a filter on a removed
    code matches nothing, without an error).
- **Server verification (2026-12-03, release commit `74b9aa7`, outside
  git):** no failures. Image keys are identical, and procedure keys match
  exactly by reported day (the B4 encoding change). Every other shift traces
  to a migration row, except retained unkeyed assessments (#20), which had no
  row; one was added. A handful of exams, patients and findings moved,
  consistent with `exam_patient_conflict`, `duplicate_finding_number` and the
  invalid-accession record. Load time and memory after load rose by about a
  third and a fifth; the store's increment is close to the O-11 budget even
  with MagView included. Projection has no 0.3.1 baseline; the `images` and
  `values` tables dominate its time and peak memory. Both are tracked as
  after-0.4.0 issues (#52, #53).
- **Done:** D1 and D2 merged (PRs #50, #51); server verification run; final
  release changes and changelog date merged (PR #54); `v0.4.0` tagged and
  pushed. **Remaining:** bump ELP. Curation's pin still waits for its
  cutover.

## 6. After 0.4.0

- **0.4.1 (2026-12-04): per-finding pathology link.** D-b keys MagView
  pathology without a record ID by procedure and finding, but the tables gave
  such a bundle no `pathology_findings` row, so a pathology → procedure →
  finding join (ELP's route) attached it to every sibling finding. PR #56 adds
  the row to `Pathology.finding_key`, documents the recipe that reproduces
  `finding.pathology` from tables, and corrects the changelog severity of
  `registry_merge_requires_record_id`. `v0.4.1` is the release ELP pins.
- **0.5.0 (2026-12-10): identity without paths.** A minor release, because
  it breaks things:
  - Image identity comes only from columns. Rows and tables without UID
    columns load on a provisional key that a later UID replaces (#63, #69).
  - MagView pathology is keyed by procedure, which removes 0.4.1's
    `finding_key` (#59).
  - Registry entries split by record ID (#60).
  - Features no EMBED data populates are removed (#68).

  Graphs must be rebuilt. ELP and curation stay on their current pins until
  they choose to move.
- **CORE2-13, minimal.** Design an `ImageStack` (series-UID membership,
  `InstanceNumber` source order, `stack_id`, `locate_frame(sop_uid)`) against
  the V2 MG and MRI columns printed by the C0 audit. It must meet curation's
  requirements (a)–(f) in README §6 "O-9 context".
- **Performance at full scale** (server run, 2026-12-03; maintainer: not
  release blockers, but major and to be resolved):
  - load time and memory regressed from 0.3.1, and the store's increment is
    above O-11 (issue #52);
  - `images` and `values` dominate projection time and peak memory
    (issue #53).
- **Q9 order.** Other-manufacturer mammograms (including Siemens per-frame
  DBT), then MR, then ultrasound.

## 7. Hand-offs to other projects

| Project | What it needs to do | When |
|---|---|---|
| **embed-roi-curation** | Its cutover (`minimal-refactor`) deletes most of the old modules (`loading.py`, `persistence.py`, `translation/pipeline.py`, `visualization.py`, `review.py`, `annotation/selection.py`). The rebuilt code already plans to:<ul><li>use `source_frame_indices`;</li><li>use `DatasetGraph(source_scope=...)`;</li><li>use the public resolver, or a labelled transitional read until C2;</li><li>drop the `source_path` override;</li><li>import no graph orientation or FOV types.</li></ul>What remains:<ul><li>rename `frame_indices` in `depth/inference.py` (:65, :191, :211, :219, :222) during the cutover;</li><li>import the B20 function once its semantics are confirmed and it lands;</li><li>ID-11: migrate to `primary_space="orig"` plus `ids["anon"]` after C4;</li><li>keep the EMBED row writer and ROI lineage (I-9, I-10);</li><li>move to Python 3.12;</li><li>keep its interop smoke test (`Box` module path, `RegionOfInterest(**doc)`).</li></ul> | Its cutover; then as each library item lands |
| **embed-label-pipeline (ELP)** | Update the `conflicting_clinical_values` constant and the context parsing to the new registry codes (C5). Keep the join between `record_key` and `entity_key` (B16). Switch `resolve_columns` (8 sites) to the public resolver (C2). Optionally replace its pathology→exam join with `exam_pathology` (C9), and its per-table loop with `tables(names=)` (B24). Pick up the C6 subject changes for MagView, `duplicate_finding_number` and image issues. | **One bump after 0.4.0 is tagged** (maintainer, 2026-11-30): ELP stays on 0.3.1 throughout the refactor, so no intermediate compatibility is needed. |
| **mammo-aligner** (maintainer) | **Released as `v0.4.0` (2026-11-30; PR #13 merged, tag `5dcb025`)**: A4 public `Alignment.transform(target)`; A6 `realign_box(..., half_open=True)`, which needs `size`; root exports of `Laterality`, `PatientOrientation`, `FovRotation`, `FovHorizontalFlip`, `ProjectionSide` and `Manufacturer`; `pd.NA`/NaN treated as missing; version 0.4.0. A1 and A3 dropped. C10 pins the `v0.4.0` tag and uses `realign_box(half_open=True)` for ROIs, so the library keeps no box-flip arithmetic of its own. | Done |
| **mammo-landmark-pipeline** | Receives the B1 snippets. | B1 |
| **embed-graph-vis** | Receives an as-is copy (A2). | A2 |

## 8. Overrides to the design documents

- `core-model-redesign.md`:
  - remove the `"dicom-pixel"` stamp (§1 item 6, §8.3, §11, CORE2-10 and the
    §12.2 rows; Q-A4 is withdrawn);
  - remove `IMAGE_DICOM_KEYWORDS`/`dicom_attributes()` from CORE2-9 (Q-A6);
  - remove I-10 as a prerequisite of `realigned()`;
  - remove the column-map generator, the shipped evidence, the
    release-scoped rules and the `cross_table` INFO;
  - remove the long `source_values` table;
  - `TableSpec` moves into CORE2-3.
- `identity-spaces.md`. Drop:
  - `SpaceNaming`, `header_space` and separate `phi_pairs`/`column_spaces`;
  - `key_in`, `image.path(space=)` and `set_space_ids`;
  - `with_primary_space`/`anonymized`, `require_no_phi` and
    `phi_space_loaded`;
  - issue redaction, `SourceRef.space`, `identity_table` and ID-9.
- `loading.md`: ignore every alias, legacy-code or one-release clause
  (LOAD-3, 6, 8 and 10), under the no-stub policy.
- `mammo-aligner-interop.md`:
  - "no dependency" and "plain values only" are superseded by Q-A3;
  - ALIGN-1, 2, 2c, 5, 7, 10 and 11 are not implemented.
- `README.md` §4: D6 is no longer staged. The silent-change notes about
  Python 3.9 and 3.10 are moot.
- Land `TableInput` once (C6), not in both LOAD-13 and TAB-2.

## 9. Dropped or superseded (no work)

- **Graph core and tables:** CORE-1, 5, 9, 11, 13; CORE-8 and CORE-10
  (folded); UX-10; TAB-2, 4, 5 and 7 (folded); TAB-10(b); UX-6 history
  tables and parent columns; UX-11 `graph.require`; UX-1 `summary` and
  `issue_counts`; UX-3 `unused_columns` and UX-3c; UX-8c `from_dict`.
- **Domain model and alignment:** MODEL-1, 2, 5, 6 and 10 (folded); MODEL-4,
  12 and 14; ALIGN-1, 2, 2c, 5, 7, 10 and 11; D9 (folded).
- **Loading, coverage and identity:**
  - LOAD-4, 5, 7, 9 and 10 (folded), and LOAD-14;
  - C1, C2, I-3, I-4 and I-6 (folded);
  - I-8 (lead resolution: curation already drops ROI columns before
    loading);
  - I-10 (stays in curation);
  - the `acquisition_group_id` label and the `ContentTime` parser;
  - ID-3 (folded) and ID-9.
- **Process:** REPO-8, 9 and 12; P2; the generated schema and `to_dict`
  diffs.

## 10. Lead resolutions where the necessity reviewers differed

| Topic | Positions | Resolution |
|---|---|---|
| I-8 `image_rois=False` | Loading: drop. Imaging: keep, for ROI regeneration. | **Drop.** Curation already removes the ROI columns before loading, which works under Q4. The maintainer can override. |
| Typed orientation and FOV views | Imaging: keep the views, using mammo-aligner types. Loading, after maintainer answer 5: the raw value plus the alignment is enough. | **No typed views,** following answer 5. Curation's `review.py:67` read goes to the hand-off. |
| CORE2-8 parser list | Loading: spacing and alignment only. Imaging: also flags and numerics. | **Imaging's list.** Generic number and flag parsers are cheap, and CSV inputs give text. |
| I-9 / Q8 placement | Loading: the writer and the rule stay in curation. Imaging, recording the maintainer's Q8 acceptance: the covering function lives here. | **The function lives here and the writer stays in curation,** per the maintainer's Q8 answer. |
