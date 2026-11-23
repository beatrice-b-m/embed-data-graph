# Graph-core reviewer: feedback on the synthesis (`reviews/README.md`)

**Verdict: agree with corrections.**

I reread the five sibling reports where they touch the graph core, and I
checked each point below against the code at `0b2a84f`. A point marked
*(probe)* was run against the installed package. D1–D8 stand. Point 3 does not
reopen D1. It corrects its wording, which rests on a factual error about
`add_exam`.

---

## 1. §3 Phase 1, UX-8: pickle is broken, so this is a code fix, not docs only

- **What's wrong.** Phase 1 proposes to "document pickle as the reuse path,
  with a round-trip test". Pickling has two defects in the graph core.
  UX-8's "works" result came from a graph with no load issues.
  - **(a) Any graph with a load issue cannot be pickled.** `Issue.context` is
    a `MappingProxyType` (`core/source.py:313`). A realistic EMBED load always
    produces issues.
  - **(b) An unpickled graph has stale indexes.** `_referrers`, `_scoped`,
    `_claimants`, `_registry_groups` and `_context` are keyed by `id(entity)`
    (`graph.py:93-100, 363, 371`). After unpickling, the ids are new, so
    `_unindex` misses every entry.
- **Evidence** *(probe)*.
  - Defect (a):

    ```
    load_embed(exams=[{"acc_anon": "A", "studydate_anon": "notadate"}, {"empi_anon": "P"}])
    → pickle.dumps(graph)  →  TypeError: cannot pickle 'mappingproxy' object   (LoadReport too)
    ```

  - Defect (b):

    ```
    g2 = pickle.loads(pickle.dumps(g)); g2.remove(g2.finding("A", "1"))
    g2.exam("A").findings          → (Finding,)   # still listed after removal
    g2.remove(g2.registry_entry("P", "R1"))
    g2.patient("P").registry_entries → 1 entry; g2.registry_entries → 0
    partition copy: is_context(patient) True before pickling, False after
    ```

- **Correction.** Move UX-8's pickle item to **Phase 0** as a fix:
  - Add `DatasetGraph.__getstate__` and `__setstate__`. The state holds:
    - entities in registration order, per kind;
    - context membership as `(kind, key)`, not `id`;
    - `source_scope`, `load_issues` and `unresolved_records`.

    `__setstate__` rebuilds every index through `_add`.
  - Add `Issue.__reduce__`, or store `context` as a plain dict and expose it
    read-only.
  - The round-trip test must include load issues, a partition with context,
    and **a mutation after unpickling** (remove, rekey).
  - Apply the same check to `copy.deepcopy(graph)`. It goes through the same
    `__dict__` copy and has the same stale-id problem.
  - Document that pickles are portable only within one minor version; see
    point 2.

## 2. §4 Migration policy: what no shims means for CORE-4 and CORE-11

Dropping the shims is safe for both items, with the following entries in the
migration table.

- **CORE-11** moves `Issue`, `IssueSeverity` and `UnresolvedReference` to
  `core/diagnostics.py`.
  - **Pickles.** Pickles store class paths, so 0.3.x pickles holding these
    classes will not load. So will the classes moved by MODEL-3, MODEL-4 and
    MODEL-12. This is acceptable only because of point 1: 0.3.x pickles of a
    real load already fail or come back corrupt.
  - **Correction for pickles.** The table should say "0.3.x pickles are not
    loadable; reload from source". No `copyreg` shim.
  - **`IssueSeverity` has no supported home.** It is not exported from the
    root or documented. Today `from embed_data_graph.core.source import
    IssueSeverity` is the only way to get the enum, so downstream code that
    builds `Issue`s for custom validators breaks when it moves.
  - **Correction for `IssueSeverity`.** Export it from the package root in
    the same commit (additive), and list the old path → root in the table.
    Comparisons against strings keep working because it is a `str` enum.
- **CORE-4** removes five graph methods: `assign_patient`, `claim_patient`,
  `set_patient_claims`, `set_linked_accessions` and `set_registry_assignments`.
  - Nothing in the repo resolves them dynamically: no `getattr` on these
    names in `src/`, `benchmarks/` or `tools/`.
  - They fail with `AttributeError` at call time, not at import.
    CONTRIBUTING flags that kind of failure as a silent risk.
  - `graph.assign_patient` appears in user-facing docs:
    `docs/contract.md:42`, `docs/api.md:55` and
    `docs/downstream-integration.md:121`.
  - **Correction.** Each method gets a table row with the `Exam` equivalent.
    In the same commit, update the loader callers (`loader.py:1363`,
    `sources/embed/clinical.py:479-481`), the three docs, and the tests:
    - `tests/graph/test_relationships.py` (13 references)
    - `tests/loading/test_patient_ownership.py`
    - `tests/loading/test_incomplete_contacts.py`
    - `tests/loading/test_clinical_associations.py`
  - Moving to `Exam` changes one contract: assigning an exam of another graph
    is rejected today (`test_assigning_an_exam_of_another_graph_is_rejected`).
    Exam methods would act on the exam's own graph. Record that in the table.

## 3. §4 D1: "the same as `add_exam`" copies a latent bug, and `detach` needs a matching rule

- **What's wrong.** `Patient.add_exam` does not reconcile claims
  (`patients.py:296-303`). On a contested exam it sets an owner that the
  contract's own rule would unset: "conflicting claims leave the exam
  unowned" (`graph.py:668`).
- **Evidence** *(probe)*:

  ```
  claim_patient(e, ["Q","R"])  → patient_id None
  p.add_exam(e)                → patient_id 'P', owner_explicit False, claims {P,Q,R}, contested True
  claim_patient(e, [])         → patient_id None   # the next reconcile silently undoes add_exam
  ```

  Under D1, `detach(patient, exam)` currently produces `patient_id None`,
  `owner_explicit True`, and **leaves claim P**. `patient.claimed_exams`
  still lists the exam *(probe)*.
- **Correction.** Implement D1 as follows:
  - `attach(patient, exam)` means "add the claim, then reconcile". That is
    `set_patient_claims(exam, claims ∪ {pid})`.
  - `Patient.add_exam` routes through `attach`, like every other `add_*`.
  - `detach(patient, exam)` removes that claim and reconciles.
  - Keep the existing `ValueError` when the exam has a different explicit
    owner.
  - Record the `add_exam`-on-contested-exam change and the `detach` change in
    the 0.4.0 table.

## 4. §2 "Overlapping verbs" row and the UX-12 text contradict the migration policy

- **What's wrong.** The theme table says "Exam-specific verbs move onto
  `Exam`, with graph aliases kept". UX-12, carried into Phase 3, keeps
  `claim_patient` as an alias. Phase 1 still says "deprecate `y_max`/`x_max`".
  The policy paragraph overrides all three, but the table and roadmap still
  read as instructions.
- **Correction.** Edit the theme row to read: "move onto `Exam`, remove the
  graph methods, and add a migration-table entry". Change the Phase 3 CORE-4
  bullet to "remove `claim_patient`; use `exam.set_patient_claims(…,
  merge=True)`". Mark the Phase 1 UX-9 bullet "rename, table entry".

## 5. §3 Phase 2, track ordering: `_subgraph` runs before the components it needs

- **What's wrong.** Track 1 ends with `_subgraph` (CORE-7/TAB-4). But
  `_subgraph` must filter issues and unresolved records for the selected
  members. That filtering is what track 2 (`_Diagnostics`, CORE-8 with
  TAB-3) and track 3 (the graph-owned unresolved store, LOAD-8) rebuild.
  Done in the listed order, `_subgraph` is written against `_record_index`
  and `tabular._issue_row` (`graph.py:1079-1092, 1133-1137`) and then
  rewritten.
- **Correction.** Order the graph work as:
  1. Track 1 up to the `_GraphIndex` extraction (CORE-9 → CORE-2 → CORE-1 →
     CORE-13), plus CORE-5.
  2. Track 2.
  3. Track 3.
  4. CORE-7/TAB-4 `_subgraph` last. UX-10 in Phase 3 depends on it.

## 6. §2 Diagnostics and unresolved themes: the CORE-8 and LOAD-8 boundary is unset

- **What's wrong.** My CORE-8 put both `load_issues` and `unresolved_records`
  in one `_Diagnostics`. The synthesis creates `_Diagnostics` for issues
  (track 2) and a separate graph-owned unresolved store (track 3). It never
  says which one owns `unresolved_records` and `_record_index`, so both
  tracks could implement the record subset.
- **Correction.** Narrow CORE-8 to **issues only**: index by
  `Issue.subject`, `subset(addresses)`. LOAD-8's store owns
  `unresolved_records`, its entry shape, the address → entity index (today's
  `_record_index`), and its own `subset(addresses)`.
  - The public attributes keep their types: `load_issues: Tuple[Issue, ...]`
    and `unresolved_records: dict`.
  - **Related fix in my file** (`core/source.py`): `Issue.subject` (TAB-3)
    must be `compare=False` and stay out of `_fingerprint`
    (`source.py:302-324`). `load_issues` deduplicates by fingerprint, so
    otherwise its counts can change. Add a test that the counts are unchanged
    on the loader fixtures, and include `subject` in the point-1 pickling
    state.

## 7. §2 Reconciled approaches, CORE-7 with TAB-4 and UX-10: `copy=False` needs explicit guards

- **What's wrong.** `_subgraph(selected, copy=bool)` is underspecified, and
  reusing `_copy`'s path with `copy=False` would corrupt the live graph.
  - `_add` and `_index` set `entity._graph = self` (`graph.py:360`). They
    would move live entities out of the source graph.
  - The linked-exam inbound fix-up calls `copy.update(linked_accessions=…)`
    (`graph.py:1111-1121`). It would mutate live exams.
- **Correction.** Write into the reconciled approach:
  - `copy=False` builds a non-owning index, for example
    `_GraphIndex.from_members`. It never assigns `_graph`, runs no
    `_check_available`, and does no fix-up.
  - The result is private to projection and never returned to callers.
  - `Selection.to_graph()` (UX-10) always uses `copy=True`.
  - Keep `test_partition_and_selection_match_and_do_not_copy_consumer_state`
    and add a regression test that `select(...).tables()` leaves every
    `entity.graph` and `linked_accessions` unchanged.

## 8. §3 Phase 2 preamble: the golden tests would not catch CORE-2's ordering risk

- **What's wrong.** Phase 2 claims "outputs unchanged". CORE-2 replaces
  `_patient_scope()`, which lists kinds in the order registry → procedure →
  pathology → exam (`graph.py:558-570`), with registration-ordered indexes.
  That changes the registration order inside graphs from `pop(patient)` and
  `partition(level="patient")`, which is documented ("collections are tuples
  in registration order"). The listed golden tests would not detect it: they
  cover table schemas (rows sorted by key), `to_dict` of the source graph,
  and issue codes.
- **Correction.** Add one golden test to the Phase 2 prerequisites:
  `to_dict()` of the graphs produced by `pop(patient)` and
  `partition(level="patient")` on a fixture with unattached registry entries,
  procedures and pathology, plus a contested exam. Require CORE-2 to keep
  that order.

## 9. Missing from the roadmap: CORE-10, and the scope of UX-2

- **CORE-10 is in no phase.** It covers the domain field names hard-coded in
  `core/validation.py:95-203`, the clock-face `hour` rule applied to any
  attribute named `hour`, and the `limits` dict rebuilt per field.
  - **Correction.** Add it to Phase 2 track 6, after `core/dates.py`, because
    D2 changes the date rule in validation. Run it behind the "validate issue
    codes per fixture" golden test.
- **UX-2 (Phase 0) says "traverse every root" without defining roots.**
  Unowned exams, findings whose exam is absent, and registry entries with no
  registered patient are unreachable from patients.
  - **Correction.** `validate(graph)` visits every registered entity of every
    kind, using the existing seen-set in `validation.py:82-87` to
    deduplicate, and does not return a valid result for an uninspected
    graph.
  - Choose "traverse" rather than "raise". `partition_by_validation` is
    unaffected.

## 10. §3 Phase 1, CORE-6: unifying unknown-kind errors is a behavior change

- **What's wrong.** CORE-6 is in Phase 1, "no behavior change". But `get`
  documents `KeyError` (`graph.py:169-172`), while `select` and `partition`
  raise `ValueError` (`graph.py:1012-1013, 1068-1069`).
- **Correction.** Keep the static typing part in Phase 1. Make `get` raise
  `ValueError` with the valid choices (UX-5), and add a migration-table row
  for it.

## 11. §2 Graph-internals theme: no new public graph methods for patient scope

- **What's wrong.** The theme says "Public typed accessors replace
  `graph._claimants` and `graph._scoped_to`". Researchers already have the
  public results: `Patient.claimed_exams`, `.procedures`, `.pathology` and
  `.registry_entries` (`patients.py:147-212`). New public graph methods would
  duplicate that surface, which the synthesis elsewhere is trying to shrink.
- **Correction.** Read "a declared private index API":
  `_GraphIndex.patient_members(pid, kind)`, used by `Patient`. The leak is a
  module-boundary problem, not a missing user feature.

## 12. §4 D6: the `update()` guard must be implemented in one place, and internal callers must not trigger it

- **What's wrong.** D6 is not wrong, but the implementation sits in my code
  and the synthesis does not state its constraints.
  - **Two update paths.** `graph.update` (`graph.py:748`) and the
    unregistered branch of `entity.update` (`entity.py:161-166`).
  - **Internal callers pass a private field.** They pass `_owner_explicit`:
    `graph.py:684, 697` and `patients.py:300`.
  - **Consumer attributes are documented as updatable.** Examples are
    subclass attributes such as `ResearchPatient.sex` in
    `tests/typing/public_api.py:36`.
- **Correction.**
  - Perform the check once, in `MutableEntity._prepare_update`, so both
    paths share it.
  - Treat as known: declared fields, any attribute already in `__dict__`,
    and the private names the graph uses.
  - Internal calls never warn.
  - Add `allow_new` as keyword-only on both `graph.update` and
    `entity.update`, and document it as a reserved name.
