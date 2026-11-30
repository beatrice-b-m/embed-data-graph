# Loading reviewer feedback on `reviews/README.md`

**Verdict: agree with corrections.**

The synthesis represents LOAD-1 to LOAD-13 faithfully in severity and intent. The
corrections below are about ordering, hidden dependencies, things mislabelled as
"outputs unchanged", and places where the no-shim policy needs an explicit
CHANGELOG line. None reopens D1–D8.

1. **§3 Phase 0, LOAD-1: the Phase 0 fix depends on the D2 grammar, which is scheduled for Phase 2.6.**
   - **What's wrong:** LOAD-1 canonicalizes procedure dates to ISO in Phase 0, but the only loader parser today is `_date_value` (`loader.py:1838-1861`), which accepts ISO and `YYYYMMDD` only. D2 adds `MM/DD/YYYY`, and its shared parser (`core/dates.py`, MODEL-6) sits in Phase 2.6. Implemented with today's parser, LOAD-1 would leave US-format dates uncanonical and would need redoing. My own report's fallback ("unparseable → issue + unresolved record") would also *regress*: procedures that resolve today would become unresolved.
   - **Correction:**
     - Move "add `core/dates.py` `parse_clinical_date` (D2 grammar)" into Phase 0, as the commit before LOAD-1. Phase 2.6 keeps only the rewiring of the other three parsers.
     - Reword the LOAD-1 row: "Canonicalize the performed or procedure date to ISO with the D2 parser before building `ProcedureIdentity`. An unparseable date keeps its stripped source text as the identity component (today's behavior) and emits `value_parse` WARNING."

2. **§2 Dates theme and MODEL-6: two contradictions on what changes.**
   - **What's wrong:** MODEL-6 says "Identity is unchanged because `performed_date` text stays the key", while the theme row and Phase 0 adopt LOAD-1's identity change. Separately, the theme says "canonical ISO text in identities", UX-13 says "keep ISO text on entities", and MODEL-6 says "keep the text fields as the reported values". These disagree on whether `Exam.exam_date`, `Pathology.report_documented_date` and the registry `diagnosis_date` get rewritten.
   - **Correction:** add one line under the Dates theme: "Only identity components are canonicalized: `ProcedureIdentity.performed_date`, and therefore pathology keys `("procedure", ProcedureIdentity)` and procedure references. Non-identity date fields keep the reported text, and typed `*_day` properties are derived from them. MODEL-6's 'identity unchanged' is superseded."

3. **§3 Phase 0, LOAD-1 migration: refreshing into an old graph silently duplicates.**
   - **What's wrong:** once keys are canonical, a later `load_embed(..., into=g)` against a graph built by 0.3.x (in memory or unpickled) will not match the stored non-ISO keys. It registers a second procedure and pathology bundle beside the old one, with no error. The CHANGELOG line "identity change for non-ISO input" does not tell users what to do.
   - **Correction:** the LOAD-1 migration-table entry should say: "Rebuild graphs from source after upgrading. Do not refresh or merge into graphs built by ≤0.3.1. Procedure keys, pathology `("procedure", …)` keys and `entity_key` values in `procedures`/`pathology` tables change for non-ISO dates."

4. **§3 Phase 2 heading "outputs unchanged" is false for four loader items.**
   - **What's wrong:**
     - **LOAD-6** (2.2) renames f-string codes (`conflicting_{grain}_{field}`, `missing_{grain}_identity`, `unknown_{kind}_history_*`) and fixes accidental `ERROR` severities (`core/source.py:292` default).
     - **LOAD-4** (2.4) as I wrote it converges `conflicting_clinical_values`, `conflicting_image_values` and `conflicting_history_field`.
     - **LOAD-5** populates `Procedure.sources` and `Issue.source`, which changes `to_dict` and the `issues` table (probed: `procedure.sources == ()` today even with `source_keys`).
     - **LOAD-8** changes the `issues` table only if the unresolved entry shape or address tuples change. Today addresses are 3- or 4-tuples (`clinical.py:69-70`), and they surface in the `unresolved.address` column.
   - **Correction:**
     - State that Phase 2 commits keep issue codes, severities and unresolved addresses byte-identical, enforced by the golden loader-issue tests.
     - Move "LOAD-6 issue vocabulary: fixed codes, intended severities" to Phase 3 as one item.
     - Add LOAD-6 to the migration-policy list in §4.
     - Mark LOAD-5 as "additive output change (more populated `source`)".
     - Require LOAD-8 to keep address tuples unchanged, or list them in the migration table.

5. **§3 Phase 2.2 ordering: renaming issue codes before `Issue.subject` silently drops issues from partitions and selections.**
   - **What's wrong:** `partition`/`Selection` carry `load_issues` by attributing each issue through `tabular._issue_row`. That function special-cases `issue.code == "invalid_accession"` (`core/tabular.py:297`) and infers the grain with `candidate in issue.code.split("_")` (`:306`). A code rename lands *before* `Issue.subject` (TAB-3) in the current 2.2 order. Any issue that loses its grain-bearing code and has no `context["grain"]` then gets no entity key, so it is dropped from every partition.
   - **Correction:**
     - Reorder 2.2 to: `core/diagnostics.py` (CORE-11) → `Issue.subject` stamped by the loader (TAB-3) → issue registry and `emit()` (LOAD-6, now Phase 3 per point 4) → `_Diagnostics` (CORE-8).
     - Phase 0 LOAD-3's new `value_parse` issue must carry `context={"grain", "identity", "field", "value"}`, so today's `_issue_row` attributes it (`tabular.py:303` path).

6. **§4 D5: implementation precondition, not a reopening.**
   - **What's wrong:** "divert only identity tables" is correct, but simply *not diverting* breaks the contract in two ways.
     - **Images:** an image row with `acc_anon="999"` would reach `load_imaging`, which registers `Exam("999")` and records a claim on it (`imaging.py:76-82`). That is exactly what the sentinel rule exists to prevent.
     - **Histories and patients:** they would keep `"999"` as context accession. History anchoring then reports nothing, because `_report_history_anchors` filters `context_exam_not_loaded` (`loader.py:1216`), so those facts silently have no as-of date.
   - **Correction:** the LOAD-12/D5 item text should say: "For tables where the accession is context (patients, images, histories), load the row with the sentinel accession treated as missing, and emit one INFO `invalid_accession_context` issue per table with a row count. Identity tables (exams, findings, procedures, pathology, magview) keep the current diversion."

7. **§4 Migration policy: pickles cannot survive the no-shim moves. Document this rather than add shims.**
   - **What's wrong:** loaded graphs hold instances of `Issue` (`load_issues`), `InvalidAccessionRecord`/`UnkeyedFinding` (`clinical/incomplete.py`), `UnresolvedClinicalRecord`, `FindingNormalizationWarning` and `Code`. CORE-11, MODEL-3, MODEL-10 and MODEL-12 move or rename those classes without aliases. Pickle resolves `module.qualname` at load time, so every graph pickled under 0.3.x raises on load in 0.4.0. Phase 1 UX-8 meanwhile documents pickle as "the reuse path".
   - **Correction:**
     - UX-8 docs and the 0.4.0 CHANGELOG should state: "Pickled graphs are valid only for the library version that wrote them; rebuild from source after upgrading."
     - The UX-8 round-trip test should cover same-version round-trips only.
     - No shim is needed.

8. **§4 Migration policy: issue codes are resolved by string and fail silently, so the table must be exhaustive.**
   - **What's wrong:** a renamed import raises, and a renamed `columns=` semantic name raises `ValueError` (`columns.py` `resolve_columns`), so both are safe without shims. A renamed issue code just stops matching downstream filters, such as user-journeys' `"conflicting_exam" in issue.code`.
   - **Correction:** the migration-table entry for LOAD-6 lists every old code and family pattern next to its new code and context keys. Generate it from the LOAD-6 registry, with a test that every emitted code is registered, rather than writing it by hand.

9. **§3 Phase 2.4 / D8: making `magview` private orphans the clock-code path.**
   - **What's wrong:** `normalize_magview_location(clock_code=...)` is never passed by the loader (`loader.py:1551-1555`). It is exercised only by `tests/loading/test_magview_location.py:18-19`. Once the module is private, CONTRIBUTING requires tests through `load_embed`, so `_parse_clock_codes` (`magview.py:404`) becomes untestable dead code.
   - **Correction:** add to the LOAD-10 bullet: "Delete MagView clock-code parsing and its direct tests, or bind a clock column and test it through `load_embed`. Rewrite the remaining `test_magview_location.py` cases through `load_embed`."

10. **Missing: LOAD-11 is not in the roadmap.**
    - **What's wrong:** MagView rows are projected through the `patients`/`exams`/`findings`/`procedures`/`pathology` column maps (`loader.py:722`; `clinical.py:136,139,151`). So `columns={"findings": {"laterality": "x"}}` silently rebinds the MagView side too, and `columns={"magview": {...}}` accepts only 5 fields (`columns.py:243-251`).
    - **Correction:** add to Phase 1 next to UX-5: "LOAD-11: document that MagView inherits the grain column maps (`columns` docstring, user guide), and add a test pinning it." An optional `magview` per-grain override can go in Phase 3 if wanted.

11. **Missing: UX-3 appears only in the Diagnostics theme row, not in any phase. Its `unused_columns` issue needs a shape constraint.**
    - **What's wrong:** UX-3 changes loader output. Its INFO `unused_columns` issue would fire on *every* default EMBED MagView load, because most physical columns are unbound by default; the wide benchmark pads to 152 columns (`benchmarks/label_pipeline_loading.py:59-63`).
    - **Correction:** place UX-3 in Phase 3 beside LOAD-6, specified as "at most one INFO issue per table, listing unconsumed columns (capped list plus count)".

12. **§4 D7 consequence: the loader refactor loses its realistic performance guard.**
    - **What's wrong:**
      - Deleting `label_pipeline_loading.py` removes the only wide-MagView row generator. `benchmarks/graph_loading.py` builds narrow rows.
      - LOAD-4 rewrites the hot path the deleted note measured (`_combine_fields`, 11,700 calls per 6k rows).
      - Phase 2.1 schedules a benchmark only after the graph-index steps.
      - The periphery suggestion to keep a short design note on row reuse (`periphery.md:295`, commit `d774ed3`) did not reach the synthesis.
    - **Correction:**
      - Before the D7 deletion, port a `--wide` option (null-padded unbound columns) into `graph_loading.py`.
      - Add "benchmark `graph_loading.py --wide` before and after LOAD-4 and LOAD-9" to Phase 2.4.
      - Keep a short design note next to the loader that links `d774ed3`/`49420b0`.

13. **§3 Phase 2.5 / Phase 3, LOAD-13: small sequencing and merge fixes.**
    - `load_embed`'s public signature uses the private `_TableInput` from `core/tables.py` (`loader.py:105-117`), and TAB-2 moves that module in 2.5. Create the public `TableInput` alias at its final location in the TAB-2 commit, not later in Phase 3.
    - `LoadReport.counts` is additive and overlaps Phase 1 UX-1 `report.issue_counts()`. Move it to Phase 1, leaving only the `source_scope` question (if any) in Phase 3.

14. **§3 Phase 0, LOAD-2: "after conversion" is undefined for registry payloads.**
    - **What's wrong:** registry payload fields have no converters (`clinical.py:396`, `_combine` on raw cells), so "compare after conversion" does not say how `T_Stage` `2` vs `"2"` is resolved.
    - **Correction:** "Compare unboxed values with `identifier()`-normalized text for unconverted payload fields and `_values.same` for converted ones; store the first supplied value."
