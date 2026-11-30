# Feedback on `reviews/README.md` from the user-journeys reviewer

**Verdict: agree with corrections.**

None of D1–D8 rests on a factual error, and I am not reopening them. The corrections
below fall into four groups:

- phase labels that the no-shim policy makes inaccurate (points 1–2);
- UX items that were dropped or diluted (points 3–5);
- two high-friction journeys scheduled later than they need to be (points 6–7);
- what the 0.4.0 migration table must contain for the no-shim policy to work
  (points 8–10).

I checked the evidence against `main` at `0b2a84f` and the six reports.

---

## A. Phase labels under the no-shim policy

**1. §3 Phase 1 ("no behavior change"): UX-9 / MODEL-11.**

- **What's wrong.** Phase 1 says "deprecate `y_max`/`x_max`". Under the migration
  policy that becomes a removal, which is a breaking change. That does not belong in
  a phase labelled "no behavior change".
- **Evidence.** `RegionOfInterest.y_max` returns the exclusive stop: 31.0 for EMBED
  inclusive 30 (user-journeys J8). Removing the property is safe, because callers get
  a loud `AttributeError`. *Redefining* `y_max` as inclusive in the same release
  would be silent and unsafe.
- **Correction.**
  - Phase 1 adds `y_stop`/`x_stop` only.
  - List "remove `RegionOfInterest.y_max`/`x_max` → use `y_stop`/`x_stop`
    (same values)" under Phase 3 / 0.4.0 breaking changes.
  - Add one explicit sentence: "`y_max`/`x_max` are not reintroduced with inclusive
    meaning in 0.4.x."

**2. §3 Phase 2 ("outputs unchanged").**

- **What's wrong.** Under the policy, several Phase 2 items change observable output
  or imports. The golden tests that the roadmap lands before Phase 2 will fail at
  those commits by design, so the label misleads both reviewers and the CHANGELOG
  author.
- **Evidence.** The affected items:
  - LOAD-6 changes issue codes and severities.
  - CORE-11 moves `Issue` to `core/diagnostics.py`.
  - MODEL-12 does "module moves with re-exports". It still says "with re-exports",
    which contradicts the §4 policy.
  - MODEL-3 moves records to `clinical/records.py`.
  - TAB-2 moves `core/tables.py`.
  - The §2 themes table also still says "Exam-specific verbs move onto `Exam`, with
    graph aliases kept" (Overlapping verbs row), which contradicts the policy.
- **Correction.**
  - Retitle Phase 2 "internal consolidation; outputs unchanged except where marked".
  - Mark LOAD-6, CORE-11, MODEL-3, MODEL-12 and TAB-2 with "observable: migration
    entry; golden diff expected".
  - Delete "with re-exports" (MODEL-12) and "with graph aliases kept" (§2).

## B. UX items dropped or diluted

**3. §2 Diagnostics theme / §3: parts of UX-3 have no phase or owner.**

- **What's wrong.** Three researcher-facing pieces of UX-3 appear nowhere, and a
  fourth is only in the themes table:
  1. An INFO `unused_columns` issue listing physical columns no binding consumed.
  2. Missing-identity issues that name the expected physical column, e.g.
     `missing_patient_identity` should say it looked for `empi_anon`.
  3. Projection `missing_date` raised at **ERROR** for an optional column the caller
     never supplied.
  4. The docs "Diagnostics" map of the four channels, which has no phase.
- **Evidence.**
  - `load_embed(exams=[{"acc_anon":"A","descr":"typo"}]).issues == ()`: the
    misspelled column is silently ignored.
  - `load_embed(patients=[{"pid":"1"}])` gives only
    `missing_patient_identity {'table','ordinal'}`.
  - On the J1 fixture with no `pdate_anon`, `report.issues == ()`, while
    `graph.records("issues")` has an ERROR `missing_date` for
    `report_documented_date` (J6).
- **Correction.**
  - Add (1) and (2) to Phase 1, as additive issues.
  - Add (3) to LOAD-6's registry work in Phase 2: downgrade to INFO, or skip when the
    column is unbound or absent, with a migration entry.
  - Put (4) in Phase 1 alongside UX-7. It is docs only and is the cheapest fix for
    J6.

**4. §3 Phase 3: UX-4 is reduced to the `update()` guard (D6).**

- **What's wrong.** The other three UX-4 parts are not listed, and two of them are
  cheap fail-fast fixes that need no decision:
  - (a) a `str`/`Path`/single-`Mapping` table input should raise `TypeError`;
  - (b) `graph.procedure(<tuple>)` should coerce or raise;
  - (c) `Code == "S"` should warn, or a `Code.matches()` helper should exist.
- **Evidence.**
  - `load_embed(exams="file.csv")` returns one ERROR `row_not_mapping` issue and no
    exception.
  - `g.procedure(("P1","2020-03-01","B",Laterality.LEFT))` returns `None`.
  - `select(level="finding", predicate=lambda f: f.interpretation.assessment == "S")`
    has length 0 (J10).
- **Correction.**
  - (a) and (b) go to Phase 0, as fixes.
  - (c) goes to Phase 1 as an additive `Code.matches()`. Any `__eq__` warning goes to
    Phase 3.
  - D6 stays as decided.

**5. Smaller UX items absent from the roadmap.**

- **What's wrong.** These items are missing:
  - **UX-11:** `graph.require(kind, key)` raising `KeyError` with near matches.
  - **UX-12:** a cascaded-collision error that names the entity the user changed.
    Today `exam.rekey(accession_number="A2")` reports
    `('finding', ('A2','1'))`.
  - **UX-13:** `exam_day`/`performed_day` are in the Dates theme but in no phase, and
    `as_of` accepting ISO text is missing.
  - **UX-14:** widen the `ProcedureIdentity.procedure_type` annotation to
    `Union[Code, str]`. mypy rejects the documented runtime usage.
  - **UX-15:** `core.graph.ensure_graph`, `sources.embed.load_clinical` and
    `load_imaging` are not covered by D8 or TAB-2.
- **Correction.**
  - Add UX-11 `require` and UX-14 to Phase 1, as additive or typing-only changes.
  - Add the UX-12 message to CORE-3/CORE-4.
  - Add `exam_day`/`performed_day` and ISO-accepting `as_of` to Phase 2 step 6,
    after `core/dates.py`.
  - Extend D8's "private" list to the three adapter functions as written. This
    applies D8; it does not reopen it.

## C. Researcher walk-through: what Phases 0–1 fix

| Journey | After Phases 0–1 | Remaining gap |
|---|---|---|
| J1 load, J9 lookups, J7/J8 navigation | Much better (UX-1, MODEL-8, CORE-6, `y_stop`) | — |
| J5 column remapping | Partial (did-you-mean) | `unused_columns`, expected-column naming (point 3) |
| **J6 issues** | Partial (`issue_counts`) | Codes and severities stay accidental until Phase 2; ERROR `missing_date` noise stays (point 3) |
| J11 DataFrames | Better (TAB-1, TAB-8) | Histories still only in `values` |
| **J12 labels** | Faster (TAB-1) but not easier | Three joins over opaque keys; empty `pathology_exams` (point 6) |
| **J15 validate** | Fixed (UX-2, Phase 0) | — |
| **J17 persist** | JSON fixed; pickle documented | Pickles from 0.3.x will not load in 0.4.0 (point 9) |
| J10 select, J13 curate | Unchanged | Phase 2/3, acceptable |

**6. §3 Phase 3 placement of UX-6.** J12 is the dominant real journey: the
label pipeline uses only `load_embed` and `graph.table(...)`.

- **What's wrong.** UX-6 is additive and needs no maintainer decision, yet it waits
  until Phase 3.
- **Evidence.** UX-6 consists of new columns and tables, which `tabular.md` counts
  as a schema minor version. None of D1–D8 concerns it.
- **Correction.** Move UX-6 to the end of Phase 2, after TAB-5. Declarative column
  specs make new columns one-line changes there, and the golden schema test is
  updated once. Move the documented label recipe for both the object and the table
  view to Phase 1, with UX-7. This is docs only, and it is the fastest relief for
  J12.

**7. §3 Phase 1: the J6 docs map.** This is covered by point 3(4). J6 is the only
H-rated journey whose cheapest fix is pure docs, and it is currently unscheduled.

## D. Migration policy: is it workable for the personas?

It is workable. The policy trades a one-time migration for not carrying shims, and
most removals fail loudly (`ImportError`, `AttributeError`, `TypeError`). The risk
lies in the changes that are **silent**: no shim could have helped those anyway, so
the migration table is the only safeguard.

**8. §4 migration policy: flag the silent changes explicitly.**

- **What's wrong.** The policy lists the items that lose shims, but not the
  behavior and identity changes that produce **no error** for an unmodified
  consumer.
- **Evidence.** These are the silent changes:
  - **LOAD-6.** Consumers filter on f-string codes; the integration guide itself
    does `"conflicting_exam" in issue.code`. Renamed codes make such filters match
    nothing.
  - **D1.** `attach(patient, exam)` changes `owner_explicit` and claims.
  - **LOAD-1.** Procedure and pathology `entity_key` change for non-ISO dates, and
    duplicate procedures collapse.
  - **LOAD-2.** Rows move from `unresolved` to `pathology`.
  - **D2.** `YYYYMMDD` dates now parse, so there are fewer nulls and fewer
    `invalid_date` rows.
  - **D4.** `record_key` values change.
  - **D5.** Images and histories with accession 999 now load.
- **Correction.** Add a "Silent changes" subsection to the 0.4.0 CHANGELOG. For each
  change it should give the observable symptom, the affected tables and columns, and
  how to restore the old behavior. Examples: "use `assign_patient` for explicit
  ownership", or "pass `invalid_accessions=` …".

**9. §3 Phase 1 UX-8 (pickle) versus the moves in Phase 2 and 3.**

- **What's wrong.** Phase 1 documents pickle as the way to reuse a loaded graph, but
  the same release moves pickled classes without re-exports. 0.3.x pickles will then
  fail to unpickle, and only an explicit warning prevents a surprise.
- **Evidence.** Pickle records each class's module path. The moved classes include:
  - `Issue` (CORE-11);
  - the enums in `core.primitives` and `core.anatomy` (MODEL-12);
  - the record classes (MODEL-3);
  - the registry types (MODEL-4).

  The benchmark doc's top recommendation is to reuse loaded inputs (a 22-minute
  clinical load).
- **Correction.**
  - The pickle docs say pickles are valid only within one minor version.
  - The migration table states "0.3.x pickles and cached `record_key`s are invalid;
    reload from source".

**10. §4 migration table contents for the label-pipeline consumer (0.3.x → 0.4.0,
single step).**

- **What's wrong.** The policy names the categories but not the granularity a
  table-only consumer needs.
- **Correction.** The table must include:
  1. **Imports.** Old → new for every *documented* specialist path, not only moved
     modules. Documented today: `clinical.attributes`, `clinical.findings`,
     `clinical.histories`, `clinical.incomplete`, `core.tabular`,
     `sources.embed.columns` and `sources.embed.vocabulary` (REPO-3). It should also
     cover private names known to be used downstream: the benchmark imports
     `core.tabular.project`, `dataframe` and `table_schema` (TAB-1).
  2. **Per-table schema diff.** Added, removed and renamed columns, dtype changes,
     and **column order**: `tabular.md` guarantees order, so positional or CSV-diff
     consumers break.
  3. **Key encodings.** `record_key` (D4), and procedure/pathology `entity_key`
     values affected by LOAD-1, with a before/after example.
  4. **Issue codes.** A complete old → new code and severity mapping (LOAD-6, LOAD-3
     `value_parse`, `rows_outside_graph` once per table, the projection `missing_date`
     change).
  5. **Expected cardinality shifts.** One line per silent change in point 8, so the
     consumer can explain diffs between versions.
  6. **Removed surface and signature changes.** Geometry (D3), `y_max`/`x_max`,
     private normalizers (D8), `claim_patient` (CORE-4), keyword-only constructors
     (MODEL-15, e.g. `Finding("A1","B","1")` → keyword form), and D6's warning now
     with a raise in 0.5.
  7. **A verification recipe.** Load one snapshot under 0.3.1 and 0.4.0, then compare
     per-table row counts and natural-key sets against item 5.

## E. Inaccuracies

**11. §4 / MODEL-3: `clinical/records.py` as the new home.**

- **What's wrong.** Under the no-shim policy, choosing a new module name breaks a
  documented import for no benefit.
- **Evidence.** `docs/contract.md:210` and `docs/api.md:391` document
  `embed_data_graph.clinical.incomplete` as the home of the record classes.
- **Correction.** Consolidate the four record types into the existing
  `clinical/incomplete.py`. That makes the contract sentence true, and it leaves one
  fewer import to migrate.

**12. §3 Phase 1: the UX-5 `hormone` alias conflicts with the literal policy text.**

- **What's wrong.** The policy text says "no … aliases", but Phase 1 adds a
  `hormone` alias.
- **Correction.** Either state that permanent input synonyms are outside the policy,
  or replace the alias with an error message that names the mapping:
  "`hormone_history` rows load as kind 'medication'". I prefer the message, because
  it is consistent with the policy.
