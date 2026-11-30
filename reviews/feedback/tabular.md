# Tabular reviewer feedback on `reviews/README.md`

**Verdict: agree with corrections.**

The synthesis represents TAB-1 to TAB-11 accurately in scope and severity. It
merges TAB-3 with CORE-8, TAB-4 with CORE-7 and TAB-11 with REPO-10 correctly,
and it is right to keep TAB-5 separate from MODEL-5. I don't challenge any of
D1–D8. One factual premise behind D2 is inaccurate (point 2), but the decision
still stands. The corrections below are about sequencing, labeling and one
unsafe implementation reading.

Probes are reproducible from the repository root with `uv run`.

1. **§2 Reconciled approaches and Phase 2.1: `_subgraph(copy=False)` must not
   go through `_add`/`_index`.**
   - **Problem:** `DatasetGraph._index` runs
     `object.__setattr__(entity, "_graph", self)` (`core/graph.py:360`). A
     non-copying subgraph built with `_add` would therefore re-point every
     *live* selected entity at the temporary graph. After a single
     `sel.records(...)` call, `exam.findings` and similar accessors on the
     user's objects would read the throwaway graph. Today's `Selection`
     sidesteps this only by writing `_entities` directly, which is the fake
     graph that CORE-7 criticizes.
   - **Correction:** in the TAB-4/CORE-7 bullet, replace "one
     `DatasetGraph._subgraph(selected, copy=bool)`" with:
     > "`copy=True` builds a real graph (partition, `Selection.to_graph()`);
     > `copy=False` builds a read-only member index that never assigns
     > `_graph` (CORE-7 option (b) `_GraphIndex.from_members`, or option (a)
     > `project(graph, names, members=…)`)."
   - **Ordering consequence:** the `copy=False` path depends on the
     `_GraphIndex` extraction (CORE-13), which Phase 2.1 already orders before
     it. Add a regression test that `entity._graph is graph` holds after
     `sel.tables()`.

2. **§4 D2 premise and §3 Phase 0/2.6: "projection already accepts" these
   dates is only partly true, and the grammar has to be explicit.**
   - **Problem:** `tabular._date` relies on `datetime.fromisoformat`
     (`core/tabular.py:208-227`), whose grammar depends on the Python version.
     - Probe: `20200102` is a `ValueError` on 3.9 but 2020-01-02 on 3.12.
     - Probe: `2020-W01-1` is a `ValueError` on 3.9 but 2019-12-30 on 3.12.

     Projection output therefore already differs between the supported 3.9
     floor and current Python versions. Today, `YYYYMMDD` reaches the tables
     only on 3.11 and later.
   - **Correction:** keep D2(a), and add to D2 and to the Dates theme:
     > "`core/dates.py` implements the three formats explicitly (no
     > `fromisoformat` fall-through), so results are identical on 3.9–3.13.
     > CHANGELOG: on 3.9/3.10 projection newly accepts `YYYYMMDD`; on ≥3.11
     > ISO-week and other extended `fromisoformat` forms stop parsing."

3. **§3 Phase 0 LOAD-1 has a hidden dependency on the D2 parser.**
   - **Problem:** LOAD-1 proposes canonicalizing with the loader's
     `_date_value` (`loading.md` LOAD-1). That function accepts ISO and
     `YYYYMMDD` but not `MM/DD/YYYY` (`sources/embed/loader.py:1838-1860`).
     Landing LOAD-1 in Phase 0 and `core/dates.py` in Phase 2.6 changes
     procedure identities twice:
     - Phase 0 leaves `01/05/2020` and `2020-01-05` as two procedures.
     - Phase 2.6 then merges them.

     Each step also changes `entity_key` values in `procedures`, `pathology`
     and the link tables.
   - **Correction:** move "`core/dates.py` (D2 grammar, pure function plus
     tests)" into Phase 0 as the first row, and make LOAD-1 use it. Phase 2.6
     keeps only the remaining migrations (validation, entity properties,
     projection).

4. **§3 Phase 2 heading "outputs unchanged" is wrong for some items in it.**
   - **Problem:** the following Phase 2 items change outputs:
     - 2.6 shared dates (TAB-7/MODEL-6). `validate()` stops reporting
       `date_format` for `01/02/2020`. Probe: `validate(exam).issues` yields
       `date_format`, while `records("exams")` parses the same value. Point 2
       adds the per-version projection changes.
     - 2.6 MODEL-10, "finding warnings as `Issue`", adds issue rows.
   - **Correction:** label Phase 2 as "internal consolidation (outputs
     unchanged except items marked *Behavior*)". Mark TAB-7/MODEL-6 and
     MODEL-10 as *Behavior* with CHANGELOG rows.

5. **§3 Roadmap preamble: the golden tests are too thin for the tabular
   refactors.**
   - **Problem:** "all 20 table schemas" pins column lists only. TAB-3, TAB-5,
     TAB-6, CORE-7/CORE-8 and LOAD-8 all claim *row-level* parity, including
     `issues`/`unresolved` key joins and `Selection` vs `partition` output.
     Today only one hand-written parity test covers that
     (`tests/graph/test_tabular.py:67`).
   - **Correction:** replace the bullet with:
     > "all 20 schemas **and the `records()` output of every table** for (a)
     > a fixture graph with unkeyed, invalid-accession, ambiguous and
     > unresolved-pathology rows, (b) its patient partition, (c) the
     > equivalent `Selection`."

     Land these after Phase 0, because LOAD-1, LOAD-3 and LOAD-6 change
     rows. Regenerate them deliberately in the D4 commit.

6. **§3 Phase 2.5: TAB-6 has a cross-stream dependency.**
   - **Problem:** TAB-6's `_issue_rows` and `_unresolved_rows` builders read
     `Issue` addresses and unresolved-entry shapes. Phase 2.2 (`Issue.subject`,
     `_Diagnostics`) and Phase 2.3 (the LOAD-8 unresolved store) both change
     those (`tabular.py:295-321`, `:402-406`). If TAB-6 lands first, it gets
     rewritten twice.
   - **Correction:** in 2.5, write "TAB-2 → TAB-5 → **(after 2.2 and 2.3)**
     TAB-6". TAB-2 and TAB-5 can proceed independently.

7. **§4 D4: the digest must be one shared value.**
   - **Problem:** `issues.entity_key` for unresolved-date issues equals
     `unresolved.record_key`, and tests join on it
     (`tests/loading/test_incomplete_contacts.py:138`,
     `test_duplicate_finding_numbers.py:233`). Also, `issue_key` is
     `_encode(row)` including `entity_key` (`tabular.py:320`), so every
     affected `issue_key` changes too.
   - **Correction:** append to the D4 decision:
     > "compute the digest once per record and use it for
     > `unresolved.record_key`, `unresolved_values.record_key` and
     > `issues.entity_key`; CHANGELOG lists `issue_key` values as changed for
     > those rows."

8. **Cross-area UX-3: projection cannot tell an unsupplied column from a
   supplied null.**
   - **Problem:** UX-3 proposes downgrading `missing_date` only for
     *unsupplied* optional columns. The projection cannot make that
     distinction.
     - Probe: loading MagView with no `pdate_anon` column and with
       `pdate_anon=None` both give
       `('missing_date', 'error', 'report_documented_date')`.
     - The `error` severity is accidental. `tabular.py:361` constructs `Issue`
       without a severity, so it inherits the default `ERROR`
       (`core/source.py:292`).
   - **Correction:** in Phase 3 UX-3, replace that clause with:
     > "projection `missing_date` becomes INFO for every row (projection has
     > no binding knowledge) and `invalid_date` becomes WARNING; the loader's
     > `unused_columns`/binding report, not projection, tells the user which
     > date columns were never supplied."

     This also lets TAB-6 move date diagnostics into a single pass without
     needing binding knowledge.

9. **Cross-area UX-6: I agree with the additions, with two constraints.**
   - **(a) Name resolved links as tables, not a flag.** Use named tables such
     as `exam_pathology` that mirror `exam.pathology`, not
     `records(name, resolved=True)`. A flag makes one name carry two schemas
     and two semantics. It also complicates `table_schema`, `tables(names)`
     (TAB-1) and the generated reference (TAB-5).
   - **(b) Add parent columns only where the parent is structural.** That
     covers, for example, `findings.exam_date`, since a finding has exactly
     one exam. Do not put `accession_number`/`exam_date` on `pathology` "where
     a single resolved parent exists".
     - It creates row-dependent nulls, set when more than one parent exists.
     - It co-locates exam time on pathology rows. The EMBED semantics
       guardrails warn against reading co-located values as co-available or
       temporally ordered.
     - The resolved link table answers the same question without either
       problem.
   - **Ordering:** in Phase 3, write "UX-6 after TAB-5 and TAB-6", so new
     tables and columns go through the declarative spec rather than the
     monolith. Note that each history table also enlarges `tables()`.
   - **Correction:** amend the Phase 3 UX-6 bullet to "resolved link tables
     (named, mirroring object accessors), structural parent columns, derived
     image columns, history tables; after TAB-5/TAB-6".

10. **Migration policy: no-shim check for my items.**
    - **TAB-2 (moving `core/tables.py`) is safe without a shim.**
      - The module is not in the documented specialist modules
        (`periphery.md` REPO-3 list) or in `__all__`.
      - A grep of the sibling repos under `~/data/projects/embed`
        (embed-roi-curation, embed-mcp, embed-graph-vis, lunit-p2-eval)
        finds no import of `core.tables`. Only
        `tests/model/test_source_keys.py:6` imports it.
      - There is one coupling: LOAD-13's public `TableInput` alias (Phase 3)
        replaces `core.tables._TableInput`. Define `TableInput` at its final
        home in the TAB-2 commit, so the alias is not created and then moved
        again.
    - **TAB-8, TAB-1, TAB-11 and D8:** additive, so no shim question arises.
      For D8, `Selection` stays importable from `core.selection`.
    - **TAB-10/D4:** a value change, not a rename. It is a CHANGELOG entry per
      point 7.
    - **Correction:** in the Phase 2.5 TAB-2 bullet, add "introduce public
      `TableInput` at the new location (absorbs LOAD-13's alias)".

11. **D7 deletes the evidence behind TAB-1.**
    - **Problem:** the Phase 1 figure "13.2 s → 6.0 s" comes from
      `label_pipeline_loading.py` and `label-pipeline-loading.md`, which D7
      deletes. `benchmarks/tabular_projection.py` measures `records("exams")`
      and `tables()` but not the per-table `table()` loop. Probe on
      `fixture(400)`:
      - 20× `table()`: 0.855 s.
      - `tables()`: 0.205 s.
      - Records without `values`: 0.138 s.
    - **Correction:** in Phase 1 TAB-1, add "extend `tabular_projection.py`
      with per-table vs `tables(names)` cases before the D7 deletion", and
      cite that benchmark instead of the deleted one.

12. **Outside my area (§3 Phase 1 UX-9 and Phase 2.6 MODEL-12): wording still
    contradicts the migration policy.**
    - **Problem:** the bodies still say "deprecate `y_max`/`x_max`" and
      "module moves with re-exports". §4 overrides them by interpretation, so
      a reader of Phase 1 or Phase 2 alone gets the wrong instruction.
    - **Correction:** edit those bullets in place to "rename/move directly +
      migration-table row". For UX-9, that means adding `y_stop`/`x_stop`
      and removing `y_max`/`x_max` in the same 0.4.0 commit, with no alias.
