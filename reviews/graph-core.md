# Graph core review

Scope: `src/embed_data_graph/core/graph.py` (`DatasetGraph`), `core/entity.py`,
`core/source.py`, `core/validation.py`, `core/selection.py`. The tabular
methods (`records`, `table_schema`, `table`, `tables`) are covered only where
they affect class organization. Reviewed at `0b2a84f`. This was a read-only
review: no source changed.

Every behavioral claim marked **(verified)** was checked by running a probe
against the installed package. Line numbers refer to `0b2a84f`.

---

## 1. Summary and verdict

The design is sound. Entities store keys, the graph resolves them through
indexes, and a key change cascades through a planned, collision-checked update.
That design gives order-independent loading, unresolved references and a safe
rekey. The generic `Reference(field, kind, role, many)` machinery is **not**
overengineered. It is what lets eight kinds share one indexer, one traversal
and one rekey cascade, and a simpler design would need per-kind code.

The problems came from accretion around that core:

1. **Special cases leak into the generic machinery.** Registry "group
   pointer" semantics are hard-coded in about 7 places, and Exam patient
   claims use `isinstance(Exam)` checks in the indexer (CORE-1, CORE-9).
2. **Indexes are duplicated.** A later commit (`5278736`) added an incremental
   patient-scope index, but the older full-scan `_patient_scope()` and its
   threaded `scope` parameter are still there (CORE-2).
3. **Mutation semantics are inconsistent.** Three documented ways to give an
   exam to a patient give three different ownership and claim states
   **(verified)** (CORE-3). Exam-specific verbs live on the graph, while other
   per-entity verbs live on entities (CORE-4, CORE-5).
4. **Private internals cross module boundaries.** `Selection` builds a
   half-indexed `DatasetGraph` by assigning private dicts directly. On that
   graph `children()` silently returns `()` **(verified)** (CORE-7). The graph
   imports tabular private helpers to filter issues (CORE-8). `Patient` reads
   `graph._claimants` and `graph._scoped_to`.
5. **Domain knowledge sits in the core.** `validation.py` is a duck-typed
   rule list that knows clinical and imaging field names (CORE-10).
   `source.py` mixes source-row identity with general diagnostics (CORE-11).

**Verdict:** keep the public surface almost unchanged. Fix the one semantic
inconsistency (CORE-3) and the small bug (CORE-12). Move the five Exam-specific
graph verbs onto `Exam`, keeping the graph names as aliases. Internally, split
`DatasetGraph` into a private index component and a private copy/move
component behind the existing façade. The class would drop from about 1200
lines to about 550 without losing any capability. No finding needs a breaking
change before 1.0. CORE-3 is a behavior change and needs a CHANGELOG entry and
a minor-version bump under CONTRIBUTING's 0.x policy.

---

## 2. Map of the current surface

### Public members of `DatasetGraph`, by responsibility

| Responsibility | Members | Lines |
|---|---|---|
| Configuration and diagnostics state | `source_scope`, `load_issues` (public tuple, reassigned by loaders), `unresolved_records` (public dict, mutated by loaders), `unresolved_references` (computed) | 90–100, 337–350 |
| Collections | `patients`, `exams`, `findings`, `procedures`, `pathology`, `registry_entries`, `images`, `rois` | 107–145 |
| Lookup by key | `get(kind, key)` (8 typed overloads plus a `str -> Any` catch-all), `patient`, `exam`, `finding`, `procedure`, `image`, `roi`, `registry_entry`. **No per-key pathology accessor**, because the name `pathology` is taken by the collection property | 147–223 |
| Lookup by source alias | `source_image(sop_uid)`, `image_at_path(path)`, `roi_at_source(path, position)` | 225–245 |
| Traversal | `children`, `parents`, `descendants`, `ancestors`, `linked_exams` | 290–335 |
| Membership | `register`, `pop`, `remove`, `replace_rois` | 444–582, 839–858 |
| Containment | `attach`, `detach` | 595–663 |
| Exam-specific relationships | `claim_patient`, `set_patient_claims`, `assign_patient`, `set_linked_accessions`, `set_registry_assignments` | 665–744 |
| Field mutation | `update`, `rekey` | 748–806 |
| Tabular (owned by another reviewer) | `records`, `table_schema`, `table`, `tables` | 860–971 |
| Views and copies | `select` (8 overloads), `partition` (8 overloads), `is_context`, `partition_by_validation` | 975–1167 |
| Export | `to_dict` | 1169–1175 |
| Module level | `KINDS`, `Level`, `ensure_graph` (used by every entity's `add_*`) | 42–45, 1193 |

### Private machinery

| Component | Members | Notes |
|---|---|---|
| Primary store | `_entities[kind][key]` | Registration-ordered dicts |
| Reverse reference index | `_referrers[(kind, target)][(id, field)]` | Drives `parents`, `children`, the rekey cascade and `linked_exams` |
| Alias index | `_aliases[index][alias]` | Filled from `_source_aliases` (images and ROIs only) |
| Patient-scope indexes | `_scoped[patient][id]` (incremental), `_claimants[patient][id]` (incremental, Exam only), `_patient_scope()` (full rebuild) | Duplicated; see CORE-2 |
| Registry groups | `_registry_groups[(patient, registry)][id]` | See CORE-1 |
| Partition context | `_context: Set[id]` | |
| Index plumbing | `_index`, `_unindex`, `_check_available`, `_add`, `_targets`, `_reference`, `_resolve_reference`, `_referenced`, `_referring`, `_walk`, `_scoped_to` | |
| Mutation | `_plan` (rekey cascade) | |
| Moves and copies | `_extract`, `_members`, `_copy`, `_record_index`, `_require_member`, `_link` | |

### Entity-side contract (`core/entity.py`)

- **Public:** `graph`, `key`, `kind`, `update`, `rekey`, `descendants`,
  `to_dict`, and `__setattr__` interception, which routes indexed fields
  through `graph.update`.
- **Hooks the graph relies on:** `__key_fields__`, `_references`,
  `_alias_fields`, `_indexed_fields`, `_coerce`, `_assign`, `_prepare_update`
  (Exam only), `_renamed_reference` (Exam only), `_scope_patient_id`
  (Procedure, Pathology, Registry), `_key_with` (Registry overrides),
  `_to_dict_data`, and `_source_aliases`. **`_source_aliases` is not declared on
  `MutableEntity`**; the graph fetches it with `getattr` (`graph.py:1189`).

### Ways to mutate a relationship today

| Intent | Paths |
|---|---|
| Exam owned by patient | `graph.attach(p, e)`, `p.add_exam(e)`, `e.patient_id = …`, `e.update(patient_id=…)`, `graph.update(e, …)`, `graph.assign_patient(e, …)`, `graph.claim_patient(e, …)`, `graph.set_patient_claims(e, …)` |
| Finding/image/procedure/etc. under an exam | `graph.attach(e, x)`, `e.add_finding(x)` (and the other `add_*`), or construct with the key and `register` |
| Linked exams | `graph.set_linked_accessions`, `update(linked_accessions=…)` |
| Registry assignment | `graph.attach(e, entry)` (exact key), `e.add_registry_entry`, `graph.set_registry_assignments` (pairs or triples) |
| Rekey | `graph.rekey`, `entity.rekey`, `graph.update`, `entity.update`, attribute assignment |
| Removal | `remove` (one entity; contents left dangling), `pop` (subtree moved to a new graph), `detach` (containment only), `replace_rois` |

---

## 3. Ranked findings

### CORE-1: Registry group-pointer semantics are scattered through the generic index machinery

- **Category:** organization · **Severity:** high · **Effort:** M
- **Where:**
  - `graph.py:266` (`_resolve_reference`)
  - `graph.py:282-283` (`_referring`)
  - `graph.py:358-359` (`_index`)
  - `graph.py:376-377` (`_unindex`)
  - `graph.py:651-657` (`detach`)
  - `graph.py:820-825` (`_plan`)
  - `selection.py:52-53`
  - `tabular.py:391-396`
- **Evidence:** each site repeats a structural test such as
  `entity.kind == "registry" and isinstance(key, tuple) and len(key) == 2/3`
  to treat a two-part registry key as a pointer to a group of three-part tumor
  keys. The rule spans 8 sites in 3 modules. Commit `2d1c893` added most of it
  and changed `graph.py` by 114 lines for one domain rule. Any new grouped
  identity would add another set of `if kind == …` branches, and a reader
  cannot learn the rule from one place.
- **Proposed change:** give the index a single "group key" hook, for example
  `MutableEntity._group_key() -> Optional[Hashable]` (default None;
  `CancerRegistryEntry` returns `(patient_id, registry_id)`). The index keeps
  `_groups[(kind, group_key)]`. `_resolve_reference(kind, target)` falls back
  to the group when no exact key matches, and `_referring` adds
  `entity._group_key()` as a target. Keep the two genuinely registry-specific
  policies in a private `_registry.py` helper called from `_plan` and `detach`:
  "do not narrow a group pointer" and "expand a group pointer on detach".
  Expose `graph._resolve_reference` to tabular through one documented private
  function instead of a method plus a structural test.
- **API and behavior impact:** none. The change is internal, and existing
  `tests/loading/test_registry_tumors.py` (172 lines) pins the semantics.

### CORE-2: Two patient-scope indexes, one incremental and one rebuilt per call

- **Category:** duplication · **Severity:** high · **Effort:** S
- **Where:**
  - Incremental: `_scoped` and `_claimants` (`graph.py:95, 99, 366-371, 391-399`)
  - Rebuilt: `_patient_scope()` (`graph.py:558-570`)
  - `scope` threaded through `_members(…, scope)` (`534-556`), `_copy(…, scope, …)` (`1094-1100`) and `partition` (`1075`)
- **Evidence:** `_patient_scope()` scans every registry, procedure and
  pathology entity for `_scope_patient_id()`, plus every exam's
  `asserted_patient_ids`. That is exactly the union of `_scoped[pid]` and
  `_claimants[pid]`, which `_index` and `_unindex` already maintain. Commit
  `5278736` added `_scoped` ("maintained wherever entities are indexed") for
  `Patient.registry_entries` but did not retire the older scan. Each `pop` or
  `register` of a patient pays an O(graph) rebuild, and `partition` threads a
  precomputed copy just to avoid paying it per group.
- **Proposed change:** add a private index method
  `_patient_members(pid) -> Iterable[entity]` returning
  `_scoped[pid] ∪ _claimants[pid]`. Use it in `_members`, delete
  `_patient_scope` and the `scope` parameters. `Patient.procedures`,
  `.pathology`, `.registry_entries` and `.claimed_exams` call the same method
  instead of `graph._scoped_to` and `graph._claimants` (`patients.py:159, 180,
  195, 212`).
- **API and behavior impact:** no public API change. **Order caveat:**
  `_patient_scope` yields kinds in the order registry → procedure → pathology
  → exam. The incremental index yields registration order. Member order
  decides registration order in popped and partitioned graphs, and
  "registration order" is documented. To keep it, order the result by
  `KINDS`-like kind order, or record the change in CHANGELOG. Rerun
  `tests/graph/test_partition.py` and the loading tests.

### CORE-3: Three ways to give an exam to a patient produce three different states (verified)

- **Category:** API UX / behavior inconsistency · **Severity:** high · **Effort:** S
- **Where:**
  - `graph.py:612-624` (`attach`)
  - `patients.py:296-303` (`Patient.add_exam`)
  - `graph.py:665-697` (`claim_patient`, `set_patient_claims`, `assign_patient`)
  - `exams.py:275-285` (`_prepare_update` forces `_owner_explicit=True`)
- **Evidence:** probe output:

  ```
  graph.attach(p, e)  -> patient_id='P', owner_explicit=True,  asserted_patient_ids=set()
  p.add_exam(e)       -> patient_id='P', owner_explicit=False, asserted_patient_ids={'P'}
  e.patient_id = 'P'  -> patient_id='P', owner_explicit=True,  asserted_patient_ids=set()
  ```

  `docs/api.md` lists patient/exam as a supported `attach` pair, and the
  user guide uses `patient.add_exam`. With `attach`, ownership becomes an
  explicit override that later source claims never reconcile. With `add_exam`,
  ownership is a claim that a conflicting later load can unset. Users cannot
  tell from the names that these differ. All other `add_*` methods are
  `ensure_graph(self).attach(self, x)` (`exams.py:407-433`,
  `findings.py:323-328`, `procedures.py:173`, `images.py:334`).
  `Patient.add_exam` is the only one that reimplements the logic.
- **Proposed change:** decide on one meaning and route every path through it.
  The recommended meaning makes `attach(patient, exam)` identical to
  `patient.add_exam(exam)`: add a claim and reconcile, without forcing an
  explicit owner. Make `add_exam` call `attach` like its siblings. Keep
  `assign_patient` and direct `patient_id` assignment as the explicit
  override, which is already documented for `assign_patient`. To keep the
  generic `attach` free of Exam logic, add a containment hook such as
  `child._attach_to(parent_key)` that Exam overrides.
- **API and behavior impact:** behavior change for `graph.attach(patient,
  exam)`, which would no longer mark ownership explicit. Needs a CHANGELOG
  entry, a minor bump, and a migration note: use `assign_patient` for an
  override. If the maintainers prefer `attach` to stay explicit, document the
  difference in both docstrings instead. The inconsistency should not stay
  silent either way.

### CORE-4: Exam-specific relationship verbs live on `DatasetGraph`, and most are undocumented

- **Category:** organization / API UX · **Severity:** medium · **Effort:** S–M
- **Where:**
  - `graph.py:665-744`
  - `docs/api.md:66-70`: the "Graph methods" list omits `claim_patient`,
    `set_patient_claims`, `set_linked_accessions` and
    `set_registry_assignments`. The last two appear only in
    `user-guide.md:442-443`.
- **Evidence:** five methods take an `Exam` as their first argument. Four
  are one-line wrappers over `update`: `claim_patient` calls
  `set_patient_claims`, and `set_linked_accessions` and
  `set_registry_assignments` each build a set and call `update`. Only
  `set_patient_claims` reconciles ownership. Other per-entity mutation lives
  on entities (`exam.add_finding`, `entity.update`, `entity.rekey`), so users
  must remember which object holds each verb. `claim_patient` duplicates
  `set_patient_claims` with a different style from the `merge=` keyword the
  other two setters use.
- **Proposed change:**
  - Add `Exam.assign_patient`, `Exam.set_patient_claims(ids, *, merge=False)`,
    `Exam.set_linked_accessions(…, merge=…)` and
    `Exam.set_registry_assignments(…, merge=…)`. They hold the logic and work
    on unregistered exams too, which is how `update` already behaves.
  - Keep the graph methods as documented one-line aliases for at least one
    minor release.
  - Deprecate `claim_patient` in favor of `set_patient_claims(…, merge=True)`,
    with a `DeprecationWarning` in 0.4 and removal by 1.0.
  - List every remaining graph verb in `docs/api.md`.
- **API and behavior impact:** additive, except the deprecation. Typing stays
  explicit because the methods are ordinary methods with static signatures.
  The loader call at `loader.py:1363` and the `set_*` calls at
  `sources/embed/clinical.py:479-481` can migrate in the same PR.

### CORE-5: Duplicate mutation implementations on graph and entity

- **Category:** duplication · **Severity:** medium · **Effort:** S
- **Where:** `graph.py:794-806` vs `entity.py:169-183` (`rekey`, with identical
  key-field validation and message); `graph.py:748-792` vs `entity.py:144-167`
  (`update`); `entity.py:91-96` (`__setattr__`).
- **Evidence:** `entity.update` delegates to `graph.update` when registered
  and otherwise applies `_prepare_update` and `_assign` itself. `graph.rekey`
  and `entity.rekey` each validate key fields separately. Five public spellings
  reach one operation: `graph.update`, `graph.rekey`, `entity.update`,
  `entity.rekey` and attribute assignment.
- **Proposed change:** make `graph.rekey(e, **k)` return `e.rekey(**k)`, so
  validation lives in one place. Document `entity.update` and `entity.rekey`
  as the primary spelling and the graph forms as equivalents, which they are.
  No removal needed; the graph forms are typed and tested in
  `tests/typing/public_api.py:36`.
- **API and behavior impact:** none.

### CORE-6: Lookup surface is asymmetric and loosely typed

- **Category:** API UX · **Severity:** medium · **Effort:** S
- **Where:** `graph.py:127-223`, `290-300`, `163-175`.
- **Evidence:**
  - **Pathology has no per-key accessor (verified).** `graph.pathology` is the
    collection tuple, so per-key lookup is only `graph.get("pathology",
    identity)`. Every other kind has a singular accessor. Registry uses a
    third naming pattern: `registry_entries` and `registry_entry`.
  - **`get` accepts any string.** The final overload, `get(kind: str, key) ->
    Any`, means a typo such as `get("exams", …)` type-checks and raises
    `KeyError` at runtime. `select` and `partition` reject an unknown kind
    with `ValueError`, so errors are inconsistent too.
  - **`children` and `parents` are untyped.** They take `kind:
    Optional[str]` and return `Tuple[Any, ...]`, although `Level` exists. In
    an editor, `graph.children(exam, "finding")` gives no `Finding` type.
- **Proposed change:**
  - Type `kind` as `Level` on `get`, `children` and `parents`.
  - Add `Literal` overloads to `children` and `parents` (8 each) mirroring
    `get`, or a smaller set for the kinds that actually have children.
  - Keep a runtime-tolerant implementation, but drop the `str -> Any`
    overload from the stub surface.
  - Make unknown-kind errors consistent: `get` raises `ValueError`, or all
    three raise `KeyError`.
  - Add a lookup table to `docs/api.md` that maps each kind to its
    collection, accessor and key shape, and point pathology users to `get`.
    Do not add more accessor methods. The three source-alias lookups
    (`source_image`, `image_at_path`, `roi_at_source`) have distinct
    semantics (original images only, positional ROI fallback) and should
    stay, grouped in docs under "source alias lookups".
- **API and behavior impact:** static typing only. Unless the exception type
  is unified, runtime is unchanged. Unifying it is a documented behavior
  change.

### CORE-7: `Selection` builds a half-indexed fake `DatasetGraph` and duplicates partition filtering

- **Category:** organization / duplication (latent correctness risk) · **Severity:** medium · **Effort:** M
- **Where:** `selection.py:42-63`; `graph.py:1122-1137`.
- **Evidence:** `_projection` creates a `DatasetGraph()` and assigns
  `_entities` and `_registry_groups` directly. `_referrers`, `_aliases`,
  `_scoped` and `_claimants` stay empty, and entity `_graph` pointers still
  point to the source graph. Graph methods on that object answer
  incorrectly. Probe, with the exam and finding both in the projection:

  ```
  source.children(exam) -> (finding,)    projection.children(exam) -> ()
  ```

  Tabular projection happens not to call those methods today, so the bug is
  latent. Any future tabular change that traverses through the graph argument
  will silently drop rows. The same block re-implements the
  unresolved-record and issue filtering from `_copy` (`selection.py:54-62` vs
  `graph.py:1125-1137`). Both import `tabular._encode` and
  `tabular._issue_row`.
- **Proposed change:** stop faking a graph. Either:
  - (a) pass an explicit member set to the projector, as in
    `project(graph, names, members=…)`; or
  - (b) build the snapshot through a private constructor that indexes
    without claiming membership, such as `_GraphIndex.from_members(members)`
    after the index split in section 4.

  Extract the shared diagnostics filter into one private function, as in
  `_diagnostics_for(source, addresses) -> (unresolved_records, load_issues)`,
  and use it from both `_copy` and `Selection`. Coordinate with the tabular
  reviewer.
- **API and behavior impact:** none. `Selection.records`, `.table` and
  `.tables` keep their outputs, which tests cover.

### CORE-8: Loader bookkeeping and tabular encoding leak into graph copying

- **Category:** organization · **Severity:** medium · **Effort:** M
- **Where:** `graph.py:1079-1092` (`_record_index`), `1133-1137`;
  `graph.py:68-72, 97-98` (public `unresolved_records`, `load_issues`);
  mutation in `sources/embed/clinical.py:345`.
- **Evidence:**
  - `_record_index` knows the loader's entry shape: entries are mappings with
    a `"record"` whose `accession_number` names an exam, and address tuples
    embed `(kind, key)` parts.
  - `_copy` decides which issues follow an entity by encoding the entity key
    with `tabular._encode` and comparing it with `tabular._issue_row(issue)`,
    so the core graph depends on tabular private row encoding to filter its
    own diagnostics.
  - `unresolved_records` is a public mutable dict that loaders `pop` and
    assign directly.
- **Proposed change:** introduce a small private `_Diagnostics` component
  owned by the graph. It holds `issues` and `unresolved_records`, indexes
  each item by the entity addresses it names when it is added, and exposes
  `subset(addresses) -> _Diagnostics`. Loaders call `graph._diagnostics.add_*`
  and `replace_*`. The public `load_issues` and `unresolved_records` stay as
  read-mostly properties returning the same types, so the documented
  attributes are preserved. `_copy` and `Selection` call `subset`.
- **API and behavior impact:** none if the attributes keep their current
  types. Making `unresolved_records` read-only would be a later, separately
  announced change.

### CORE-9: The entity–graph hook protocol is incompletely declared, and Exam claims use `isinstance`

- **Category:** organization · **Severity:** medium · **Effort:** S
- **Where:**
  - `graph.py:355, 366-368, 374, 391-393, 567-569` (lazy `Exam` import and
    `isinstance` in `_index`, `_unindex` and `_patient_scope`)
  - `graph.py:1188-1190` (`getattr(entity, "_source_aliases")`)
  - `exams.py:146-147` (`_indexed_fields` override to make
    `asserted_patient_ids` indexed)
  - `entity.py:61-126`
- **Evidence:** the graph's contract with entities consists of about 11
  private hooks. One, `_source_aliases`, is not declared on the base class.
  Exam claims bypass the hook pattern entirely through a type check in the
  hot indexing path, which `_index` reaches through a function-local import.
  `entity.py` documents hooks one at a time but never describes the protocol
  as a whole, so a contributor adding a kind cannot find what to implement.
- **Proposed change:**
  - Declare `_source_aliases(overrides)` on `MutableEntity` with a default of
    `()`.
  - Add `_patient_claims() -> Iterable[str]`, with a default of `()`; `Exam`
    returns `asserted_patient_ids`.
  - Index claims generically. CORE-2 then folds the claim index into the
    patient-scope index.
  - Add a short "Graph protocol" section to the `MutableEntity` docstring
    listing every hook and the graph operation it serves.
  - Remove the lazy imports from `graph.py`.
- **API and behavior impact:** none; the hooks are private.

### CORE-10: `validate` is a duck-typed, domain-aware rule list in `core/`

- **Category:** organization · **Severity:** medium–low · **Effort:** M
- **Where:** `validation.py:95-100` (aggregate traversal by hard-coded
  attribute names), `validation.py:107-203` (`_quality`).
- **Evidence:**
  - One 100-line generator applies every rule to every object through
    `getattr`. The rules cover `confidence`, `distance_from_nipple_cm`,
    `frame_count` with `modality`, ROI `coordinates` and frames,
    `raw_severity` with `severity`, `started` and `stopped`, and six age or
    date names.
  - The aggregate step hard-codes which nested attributes to descend into
    (`history_observations`, `landmarks`, `interpretation`,
    `clock_position`, …).
  - A field rename in `clinical/` or `imaging/` silently disables a rule.
    Unrelated objects that happen to carry an attribute with the same name
    get checked: any object with `age`, `year` or `hour` gets the fixed
    limits. `"hour": (1, 12)` is a clock-face rule applied to any attribute
    named `hour`.
  - The `limits` dict is rebuilt on every loop iteration (`validation.py:163`).
  - Passing a `DatasetGraph` is a documented no-op.
- **Proposed change:** keep `validate`, `ValidationResult` and `Validator` in
  `core/validation.py` with the same signature. Move the rules next to their
  types:
  - Each entity or value class provides `_quality_issues()`, or a type→rules
    registry is populated by the domain modules.
  - Each provides `_validation_children()` for the nested values it owns.

  The core then only traverses and collects. Either raise `TypeError` for a
  `DatasetGraph` argument or iterate its patients; choose one in the
  changelog.
- **API and behavior impact:** same issue codes, messages and emission order
  if rules move one-for-one. Write a golden test of issue codes per fixture
  before moving anything. Domain reviewers should own the rule content.

### CORE-11: `core/source.py` mixes source-row identity with general diagnostics

- **Category:** organization · **Severity:** low · **Effort:** S
- **Where:** `source.py:1, 13-24, 266-345, 347-402`.
- **Evidence:** the module docstring says "identities and issues for table
  ingestion", and `Issue` says it is "for the new loading surface". In fact
  `Issue` and `IssueSeverity` are also the vocabulary of `validate`, and
  `UnresolvedReference` is produced by the graph, not by ingestion. A reader
  looking for "what does validate return" lands in an ingestion module.
- **Proposed change:** move `IssueSeverity`, `Issue` and
  `UnresolvedReference` to `core/diagnostics.py`, and re-export them from
  `core/source.py` for compatibility. Root exports (`Issue`, `SourceRef`) do
  not change. Fix the stale "new loading surface" wording. `SourceRef`'s three
  alias properties (`scope`, `table`, `key`) are mild duplication but
  harmless; leave them.
- **API and behavior impact:** none with the re-exports.

### CORE-12: `partition_by_validation` drops `source_scope` for an empty side (verified)

- **Category:** bug · **Severity:** low · **Effort:** XS
- **Where:** `graph.py:1167`.
- **Evidence:** `parts.get(True, DatasetGraph())` creates a default graph.
  For a graph with `source_scope="s"` where everything is valid, the probe
  gave `valid.source_scope == "s"` but `invalid.source_scope == "in-memory"`.
  Loads into the empty partition then label `SourceRef`s with the wrong scope.
  The docstring also lacks the NumPy sections that AGENTS.md requires.
- **Proposed change:** use `DatasetGraph(source_scope=self.source_scope)`
  for both defaults and complete the docstring.
- **API and behavior impact:** bug fix; record it in CHANGELOG.

### CORE-13: `DatasetGraph` mixes five responsibilities in one 1200-line class

- **Category:** organization · **Severity:** medium (maintainability) · **Effort:** M–L
- **Where:** the whole of `graph.py`; see the section 2 map.
- **Evidence:** the class combines index maintenance (about 200 lines), rekey
  planning, move and copy semantics (`_extract`, `_members`, `_copy`,
  `_record_index`, about 200 lines), Exam-specific verbs, tabular
  delegators, and the public façade. CORE-1, -2, -7, -8 and -9 all stem from
  the lack of a component boundary: private state is reachable and reached
  from `patients.py`, `selection.py` and `tabular.py` (`_values`,
  `_resolve_reference`, `_members`, `_record_index`, `_claimants`,
  `_scoped_to`).
- **Proposed change:** see section 4. Prefer composition over mixins. A
  single class with delegating methods keeps one docstring per public method,
  one `help(DatasetGraph)` and straightforward editor navigation, as
  AGENTS.md asks.
- **API and behavior impact:** none.

### Considered and not recommended

- **Collapsing the `Reference` role system** (`parent`/`child`/`association`).
  Only `Exam.registry_references` uses `child` and only `linked_accessions`
  uses `association`, but the uniform role model is what makes
  `children`/`parents`, the rekey cascade, `detach` and partition copying
  generic. Keep it.
- **`_plan` and `_check_available`.** They are necessary for atomic,
  collision-checked cascading rekeys, and the tests pin that behavior
  (`test_collision_anywhere_in_the_cascade_changes_nothing`). Keep them.
- **Reducing `remove`, `pop` and `detach`.** These are distinct semantics:
  drop one, move a subtree, or unlink. The gap is documentation. Add a verb
  table to `docs/api.md`, and say that `pop` is also how to delete a subtree.
- **The typed accessors on top of `get`.** They give the best UX and are
  typed. Keep them, and make `get` the documented typed fallback (CORE-6).

---

## 4. Proposed target structure

```
core/
  entity.py        MutableEntity, Reference; declared graph protocol hooks
                   (_source_aliases, _patient_claims, _group_key, _attach_to), docs.
  _index.py        class _GraphIndex  (private)
                     entities, referrers, aliases, groups, patient members, context
                     index/unindex/check_available/resolve/referring/referenced
                     patient_members(pid), values(kind)
                     from_members(members) -> read-only snapshot for Selection
  _moves.py        extract / members / copy helpers (private functions over _GraphIndex)
  _diagnostics.py  class _Diagnostics (issues + unresolved_records, address-indexed,
                     subset(addresses))
  _registry.py     registry group-pointer rules used by rekey planning and detach
  graph.py         DatasetGraph façade (~550 lines):
                     collections, lookups, source-alias lookups, traversal,
                     register/pop/remove/attach/detach/replace_rois, update/rekey
                     (delegating), exam aliases (deprecated or alias), select,
                     partition(+_by_validation), is_context, to_dict, tabular
                     delegators, KINDS/Level, ensure_graph
  diagnostics.py   IssueSeverity, Issue, UnresolvedReference (re-exported by source.py)
  source.py        CanonicalKey, SourceRef, canonicalize_source_key, is_null_scalar,
                   optional_source
  validation.py    validate, ValidationResult, Validator: traversal and collection only
  selection.py     Selection, using _GraphIndex snapshot and _Diagnostics.subset
clinical/exams.py  Exam.assign_patient / set_patient_claims / set_linked_accessions /
                   set_registry_assignments (logic lives here)
```

### Suggested order

Each step is one commit, per AGENTS.md:

1. CORE-12 fix and test.
2. CORE-9 declared hooks; no behavior change.
3. CORE-2 single patient index, with an order-preserving check.
4. CORE-1 group-key hook.
5. Extract `_GraphIndex` (CORE-13, step 1).
6. CORE-8 `_Diagnostics`, then CORE-7 Selection snapshot.
7. CORE-5 rekey delegation.
8. CORE-4 Exam verbs with aliases and deprecation.
9. CORE-3 attach and add_exam semantics; behavior change, CHANGELOG.
10. CORE-6 typing.
11. CORE-11 module move with re-exports.
12. CORE-10 validation rules relocation, behind golden tests.

After each step, run `tests/graph/`, `tests/loading/`, `tests/model/` and the
typing checks in CONTRIBUTING.md. Steps 5–6 should also run the benchmarks:
the index is on the load hot path.

---

## 5. Cross-area notes

- **Tabular reviewer:**
  - `tabular.py:375-396` reads `graph._values` and `graph._resolve_reference`
    and repeats the registry-group structural test (CORE-1).
  - `graph._copy` and `Selection._projection` import `tabular._encode` and
    `tabular._issue_row` to filter issues (CORE-7, CORE-8).
  - `Selection` and `DatasetGraph` each carry the same four tabular methods.
    A shared private delegate is worth considering.
  - The `_projection` fake graph is a latent hazard for any traversal-based
    projection.
- **Loading reviewer:**
  - Loaders mutate `graph.unresolved_records` directly
    (`sources/embed/clinical.py:345`) and reassign `load_issues`.
  - `loader.py:1363` uses `set_patient_claims`.
  - `clinical.py:241` uses `graph.pop(existing)` as "delete subtree"; the
    semantics are correct, but the name obscures the intent.
  - CORE-3's choice affects how loaders and users attribute exams.
- **Domain-model reviewer:**
  - `Patient` reads `graph._claimants` and `graph._scoped_to`
    (`patients.py:159-212`).
  - `Patient.add_exam` diverges from the other `add_*` methods (CORE-3).
  - Exam's `_prepare_update` and `_renamed_reference` force explicit
    ownership on any `patient_id` write.
  - Validation rules should move into `clinical/` and `imaging/` (CORE-10).
- **Docs and periphery reviewer:**
  - The "Graph methods" list in `docs/api.md:66-70` is incomplete (CORE-4).
  - `docs/api.md` has no lookup table or mutation-verb table (CORE-6).
  - `tests/typing/public_api.py` does not cover `children` or `parents`
    typing, or `get` with an invalid kind.
  - The `partition_by_validation` docstring is not NumPy style.
- **Performance:** CORE-2 removes an O(graph) scan from every patient
  `pop`/`register`-move.
