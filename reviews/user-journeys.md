# User journeys review: `embed-data-graph` from the researcher's side

Reviewed at `0b2a84f` (main, v0.3.1) on 2026-11-23. This review is read-only. Every
journey below was run with small synthetic rows through `uv run --frozen python`. The
scripts live outside the repository, and the snippets here are trimmed copies of what ran.
All 27 Python blocks in `README.md`, `docs/user-guide.md` and
`docs/downstream-integration.md` pass, as do both `examples/` modules. `docs/api.md`,
`docs/contract.md` and `docs/tabular.md` contain no runnable blocks.

Sibling reviews cover the implementation (`reviews/loading.md`, `graph-core.md`,
`tabular.md`, `periphery.md`). Where a UX symptom has a root cause there, this report
cross-references it rather than re-deriving it.

---

## 1. Executive summary

The library's semantics are careful, and its documentation is long and correct
where it makes claims. The friction is mostly about **discoverability and feedback**,
not missing capability. A researcher can do everything in the brief: load,
incrementally refresh or merge, remap columns, navigate, look up by ID, path or SOP UID,
select, project to DataFrames, curate, partition, validate, build by hand, and feed
pixel and label pipelines. The difficulty comes from five things:

1. **Nothing prints usefully.** No entity, `DatasetGraph` or `Selection` defines
   `__repr__`, so the source has no `__repr__` anywhere outside dataclasses. In a
   notebook every object prints as `<...Exam object at 0x…>`, including `Exam` objects
   nested inside `BreastSide` reprs. This is the single largest day-one tax.
2. **Some silent outcomes look like success.** `validate(graph)` returns
   `valid=True` with no issues even when an exam inside it is invalid. `exam.update(descripton=…)`
   (a typo) silently adds an attribute. A typo'd physical column (`descr`) is silently
   ignored. `exams="file.csv"` becomes one ERROR `row_not_mapping` issue instead of a
   `TypeError`. `assessment == "S"` is always `False`. This last one is documented, but
   no guard catches it.
3. **There are four issue channels with no map.** These are `LoadReport.issues`,
   `graph.load_issues`, `graph.records("issues")` (which adds projection diagnostics,
   e.g. an ERROR `missing_date` for a report date the caller never supplied), and
   `validate(...).issues`. No document says which one to read for which question.
4. **The object view and the table view diverge.** `exam.pathology` resolves
   pathology through procedure→finding→exam. The `pathology_exams` link table holds only
   *supplied* links, so an exam-level label from tables takes three joins over opaque
   JSON keys. Derived image facts (`dbt_form`, `view_modification`, `recovered_*`) exist
   only on objects. Histories exist only in the long `values` table. Dates are `str` on
   entities, `datetime` in tables and `datetime.date` inside attribute observations. The
   largest real consumer, the label pipeline, uses *only* `load_embed` followed by 17
   `graph.table(...)` calls (`benchmarks/label-pipeline-loading.md`). That makes the
   tabular journey the dominant one in practice.
5. **The docs are reference-shaped, not task-shaped.** The user guide is a tour of
   semantics, and no page says "to do X, call Y". Several capabilities that researchers
   need are reachable only through docstrings or tests. Examples are pickling a graph
   to reuse it, `partition` key `[]` to drop an item, `graph.get`, `image_at_path`,
   `claim_patient` and `set_patient_claims`.

The top recommendations (§6) are almost all additive: reprs, a `LoadReport`
summary, guards against silent typos, a `validate(graph)` fix, "did you mean"
error messages, a task index in the docs, and a few derived or resolved table
columns. None removes a capability.

---

## 2. Personas and journey map

**Personas**

- **R — clinical researcher in a notebook.** Uses pandas and knows EMBED columns.
  Wants cohorts and DataFrames quickly. Reads the README and the first screens of the
  user guide, then works from tab completion.
- **E — ML engineer building a pixel loader.** Needs an image manifest (path, side,
  view, ROIs, label) and a leakage-safe patient split. Pickles the result.
- **C — data curator / pipeline maintainer** (e.g. the label pipeline). Loads tables
  incrementally, audits issues, fixes ownership and links, re-runs, and pins versions.

Friction rating: **L** (low) means it works the first time. **M** means it works with a
detour or needs knowledge from deep in the docs. **H** means a silent wrong answer is
likely, or the path is undiscoverable.

| # | Journey | Persona | Entry API | Minimal steps | Docs coverage | Friction |
|---|---|---|---|---|---|---|
| J1 | Load full EMBED tables | R, C | `load_embed(magview=, images=, registry=…)` | 1 | README, guide §Load | **L** (M without reprs) |
| J2 | Partial/incremental load (`into=`, refresh) | C | `load_embed(..., into=g)` | 2 | guide §Refresh, integration | **L** |
| J3 | Merge mode | C | `mode="merge"` | 2 | guide, integration | **M** (conflict → None) |
| J4 | Load into a subset (`parents="existing"`) | E, C | `partition` → `load_embed(into=part, parents="existing")` | 3 | guide §Load later tables | **L** |
| J5 | Column remapping / source keys | C | `columns=`, `source_keys=` | 1 | guide, integration | **M** (silent typos) |
| J6 | Inspect load issues | C | `report.issues` | 1–3 | api.md, scattered | **H** (4 channels) |
| J7 | Navigate patient→exam→finding→procedure→pathology | R | properties | n | guide §Construct | **M** (no upward nav from pathology) |
| J8 | Navigate image/ROI | E | `exam.images`, `image.rois` | n | guide §Images | **M** (`y_max` is exclusive) |
| J9 | Lookups by ID / path / SOP | R, E | `graph.exam`, `source_image`, `roi_at_source`, `image_at_path`, `get` | 1 | partial | **M** |
| J10 | Build a cohort | R | `graph.select(level=, predicate=)` | 1 | guide §Selection | **M** (dead-end view, `Code` ≠ str) |
| J11 | DataFrames | R, C | `records` / `table` / `tables` | 1 | tabular.md, guide | **M** (opaque keys, multi-join) |
| J12 | Labels for a pipeline | C, E | objects or tables | 3–6 | none task-oriented | **H** |
| J13 | Curate (update/rekey/attach/detach/claims) | C | entity `update`/`rekey`, graph methods | 1 | api.md, guide | **M** (typo-unsafe `update`, overlapping paths) |
| J14 | Partition, e.g. train/test | E | `graph.partition(level="patient", key=…)` | 1 | README, guide | **L** |
| J15 | Validate | C | `validate(entity)`, `partition_by_validation` | 1 | guide, api limitation note | **H** (`validate(graph)` silently valid) |
| J16 | Construct objects by hand | R, tests | constructors, `add_*` | n | guide §Construct | **M** (argument order, `ProcedureIdentity` typing) |
| J17 | Persist / reuse a loaded graph | E, C | `pickle` (undocumented), `to_dict` | 1 | none / wrong | **H** |
| J18 | Longitudinal history and attributes as of a date | R | `attribute_as_of`, `history_as_of` | 1 | guide | **M** (naming: hormone vs medication) |
| J19 | Pixel-loader manifest | E | `graph.images` + derived properties | 1 loop | coordinate doc only | **M** |

---

## 3. Per-journey detail

Shared fixture (abridged; it was used for J1, J7–J14 and J19):

```python
MAG = [
 {"empi_anon":"P1","acc_anon":"A1","numfind":1,"side":"L","desc":"MG Screening Bilateral","asses":"A","studydate_anon":"2020-01-02","tissueden":2,"GENDER_DESC":"F"},
 {"empi_anon":"P1","acc_anon":"A2","numfind":1,"side":"L","desc":"MG Diagnostic Left","asses":"S","recc":"B","studydate_anon":"2020-02-01",
  "procdate_anon":"2020-02-10","type":"B","bside":"L","path_severity":0,"path1":"IDC","linkedaccession_anon":"A1","cancer_outcome_registry_id":7},
 {"empi_anon":"P2","acc_anon":"A3","numfind":1,"side":"R","desc":"MG Screening","asses":"N","studydate_anon":"2021-03-03"},
 {"empi_anon":"P2","acc_anon":"A3","numfind":2,"side":"L","desc":"MG Screening","asses":"B","studydate_anon":"2021-03-03"},
]
IMG = [ {"anon_dicom_path":"/d/cohort1/P1/S1/SE1/U1.dcm","empi_anon":"P1","acc_anon":"A1","ImageLateralityFinal":"L","ViewPosition":"CC",
         "FinalImageType":"2D","Rows":100,"Columns":80,"ROI_coords":"[(10, 20, 30, 50)]"}, ...two more... ]
REG = [{"empi_anon":"P1","cancer_outcome_registry_id":7,"LATERALITY":2,"HISTOLOGY_ICDO3":8500,"BEHAVIOR_ICDO3":3,"DATE_OF_DIAGNOSIS_ANON":"2020-03-01"}]
```

### J1 — Load full tables

```python
r = load_embed(magview=MAG, images=IMG, registry=REG)
# issues: 0
# counts {'patients': 2, 'exams': 3, 'findings': 4, 'procedures': 1, 'pathology': 1, 'images': 3, 'rois': 1, 'registry_entries': 1}
repr(r.graph.patient("P1"))   # '<embed_data_graph.clinical.patients.Patient object at 0x108b09940>'
repr(r)                       # 'LoadReport(graph=<...DatasetGraph object at 0x...>, issues=(), source_scope='in-memory')'
```

- **Works.** One call, all inputs optional, keyword typos get "Did you mean 'magview'?".
- **Friction.**
  - No repr or summary. The first thing a notebook user does is print the result. They
    have to write a `len(getattr(g, k))` loop to learn what loaded.
  - `DatasetGraph` has no `len`, iteration or `in`. `LoadReport` has no summary of
    counts or issue codes.
  - The user guide's list of accepted inputs (§"Load semantic snapshots") omits
    `body_measurements` and `cancer_history`, although both are documented further down
    and appear in the signature.

### J2–J3 — Incremental refresh and merge

```python
g = load_embed(magview=MAG).graph
load_embed(images=IMG, into=g)                                     # adds 3 images, no issues
r = load_embed(exams=[{"acc_anon":"A1","desc":"X"}], mode="merge", into=g)
g.exam("A1").description                                           # None
[(i.code, i.severity) for i in r.issues]                           # [('conflicting_exam_description', WARNING)]
```

- **Works.** Refresh and merge semantics behave exactly as documented, and the doc
  examples pass.
- **Friction.**
  - A merge conflict erases the existing curated value to `None`, which is correct by
    contract but surprising. The issue context keeps both values
    (`context={'identity':'A1','field':'description','values':[...]}`), but nothing
    points the user there.
  - Issue codes are built dynamically (`conflicting_{grain}_{field}`), so users have to
    match on substrings. The integration guide itself does
    `"conflicting_exam" in issue.code`. See `reviews/loading.md` LOAD-6.

### J4 — Load later tables into a subset

The guide example (partition to screening, then `images=` with `parents="existing"`)
runs as documented and reports one `rows_outside_graph` INFO issue with
`context={"table","rows"}`. `parents="existing"` without `into` raises a clear
`ValueError`. **Low friction.** This is a well-designed journey.

### J5 — Column remapping and source keys

```python
load_embed(patients=[{"pid":"1"}], columns={"patient":{"patient_id":"pid"}})
# ValueError: Unknown columns table(s): patient
load_embed(patients=[{"pid":"1"}], columns={"patients":{"pid":"patient_id"}})      # reversed direction
# ValueError: Unknown patients semantic column(s): pid
load_embed(patients=[{"pid":"1"}]).issues           # forgot the mapping entirely
# [('missing_patient_identity', {'table': 'patients', 'ordinal': 0})]
load_embed(exams=[{"acc_anon":"A","descr":"typo col"}]).issues   # []  — column silently ignored
load_embed(exams="file.csv").issues                 # one row_not_mapping ERROR issue, no exception
```

- **Works.** Mapping validation happens before any rows are read, and unbinding a
  required field is refused clearly.
- **Friction.**
  - The errors do not list valid names. "Unknown patients semantic column(s): pid"
    should suggest `patient_id` and point out the reversed direction, which is the most
    likely mistake.
  - `missing_patient_identity` does not name the physical column it looked for
    (`empi_anon`). The user cannot tell a mapping error from bad data.
  - Physical columns that no binding consumed are not reported. A misspelled column
    therefore loses data silently.
  - A `str` or `Path` input should raise `TypeError` ("pass rows or a DataFrame; this
    library does not read files").
  - `source_keys` provenance reaches only the core grains (`reviews/loading.md`
    LOAD-5), which limits its value in the audit journey it exists for.

### J6 — Inspect issues

| Channel | Contents | When populated |
|---|---|---|
| `LoadReport.issues` | this call's load diagnostics | per call |
| `graph.load_issues` | deduplicated history of load diagnostics | accumulates |
| `graph.records("issues")` | `load_issues` + projection diagnostics (dates) | computed on demand |
| `validate(x).issues` | plausibility checks | explicit call |

Observed: one load produced `report.issues == ()`. For the same graph,
`records("issues")` returned an **ERROR** `missing_date` for
`pathology.report_documented_date`, because the fixture had no `pdate_anon` column.
The projected `context` is tagged canonical JSON
(`'["map",[["[\"str\",\"field\"]",...'`), which is hard to read or `json.loads` usefully.

- **Friction.**
  - Nothing explains the four channels.
  - Severities are not a reliable filter (LOAD-6).
  - There is no `report.summary()` or `Counter` by code.
  - An optional column the user never supplied becomes an ERROR row.
- **Recommendation:** UX-3.

### J7 — Navigate clinical structure

```python
for ex in g.patient("P1").exams:
    for f in ex.findings:
        for pr in f.procedures:
            for pa in pr.pathology: ...
# exam A2 finding 1 → ProcedureIdentity(P1, '2020-02-10', Code('B','Needle biopsy pathology'), LEFT) → pathology severity 0, IDC
pa = g.pathology[0]
hasattr(pa, "procedures"), hasattr(pa, "findings"), hasattr(pa, "exam")   # (False, False, False)
[type(x).__name__ for x in g.parents(pa)]                                 # ['Procedure']
```

- **Works.** Downward navigation and patient-level rollups (`patient.findings`,
  `.procedures`, `.pathology`) are good.
- **Friction.**
  - Navigation is asymmetric. `Finding.exam`, `Exam.patient` and `ROI.image` exist, but
    `Pathology` has only `*_references` key tuples, and `Procedure` has `.findings` but
    no `.exams`. The user has to know about `graph.parents(entity)`, which `api.md` names
    once but no example shows.
  - `exam.breast_sides` reprs show raw `<Finding object at …>`.

### J8 / J19 — Images, ROIs, pixel-loader manifest

```python
manifest = [dict(path=im.source_path, side=im.laterality.value, view=im.view_position.value,
                 standard=im.view_modification is ViewModification.STANDARD,
                 boxes=[(r.y_min, r.x_min, r.y_max, r.x_max) for r in im.rois],
                 acc=im.exam.accession_number) for im in g.images]
# {'path': '/d/cohort1/P1/S1/SE1/U1.dcm', 'side': 'L', 'view': 'CC', 'standard': True, 'boxes': [(10.0, 20.0, 31.0, 51.0)], ...}
roi.y_max, roi.coordinates   # (31.0, (10.0, 20.0, 31.0, 51.0))   ← y_max is the EXCLUSIVE stop
```

- **Works.** The loop is short. Path-derived SOP identity, `source_image` and
  `roi_at_source` all work, and rekeying an image keeps source lookup.
- **Friction.**
  - **Off-by-one trap.** `RegionOfInterest.y_max` and `x_max` return the half-open
    stop, while `Box` names the same value `y_stop`, the `rois` table names it `y_stop`,
    and `source_y_max` is inclusive. A consumer who crops `img[y_min:y_max+1]` (the
    usual habit for "max") is wrong by one pixel.
  - `image.source_paths` is a set, and `source_path` picks one. With several aliases,
    which one is not documented in the guide.
  - The `images` table lacks `dbt_form`, `view_modification`,
    `recovered_laterality` and `recovered_view_position`. Table users have to drop to
    objects for exactly the filters (standard CC/MLO, DBT projection vs reconstruction)
    that a pixel pipeline needs. `exams` does carry the derived `imaged_laterality`, so
    the rule is inconsistent.

### J9 — Lookups

| Want | Call | Notes |
|---|---|---|
| exam by accession | `graph.exam("A1")` | `Optional`; every doc example needs `assert x is not None` |
| finding | `graph.finding("A1", 1)` | int and str both work |
| image by model ID / SOP / path | `graph.image`, `graph.source_image`, `graph.image_at_path` | `image_at_path` is undocumented |
| ROI | `graph.roi("U1","0")`, `graph.roi_at_source(path, 0)` | `roi("U1", 0)` with an int also works |
| procedure | `graph.procedure(ProcedureIdentity(...))` | a plain tuple silently returns `None` |
| pathology | `graph.get("pathology", key)` | `graph.pathology` is the *collection*; `get` is undocumented |
| registry | `graph.registry_entry(p, r, record_id=None)` | exact match only (documented) |

- **Friction.**
  - Naming is irregular. Singular names are lookups (`exam`, `finding`, `procedure`),
    except `pathology`, which is both singular and plural and so is the collection.
  - There is no "require" variant that raises a helpful `KeyError`.
  - The tuple-vs-`ProcedureIdentity` silence.

### J10 — Cohorts with `select`

```python
sel = g.select(level="patient", predicate=lambda p: any(f.interpretation.assessment is not None
                                                        and f.interpretation.assessment.code == "S" for f in p.findings))
[p.patient_id for p in sel]                   # ['P1']
g.select(level="finding", predicate=lambda f: f.interpretation.assessment == "S")   # len 0 — silently
sel.select(...)      # AttributeError: 'Selection' object has no attribute 'select'
sel.partition(...)   # AttributeError
g.select(level="patients", ...)               # ValueError: Unknown selection level: patients
```

- **Works.** Predicates get typed objects, as mypy confirmed: `Finding` is revealed in
  the callback. `sel.records/table/tables` project the selection with ancestors.
- **Friction.**
  - A `Selection` is a dead end. It has no chaining, no set operations, no
    `partition`, and no materialization into an independent graph (users must
    re-`partition` the parent graph with a key that reproduces the predicate).
  - `.objects`, `.graph` and `.level` are public but undocumented.
  - `Code == "S"` returning `False` is a documented but silent trap. A `Code.__eq__`
    that warns, or a `Code.is_("S")` helper, would catch it.
  - The level error does not list the eight valid levels.

### J11 — DataFrames

```python
list(g.tables())   # 20 names: patients … issues
g.records("finding")     # ValueError: Unknown projection table: finding
g.records("findings")[0]["entity_key"]   # '["tuple",[["str","A1"],["str","1"]]]'
"exam_date" in g.records("findings")[0]  # False → join exams for the study date
```

- **Works.** Schemas are stable and documented, dtypes are correct
  (`StringDtype`/`Int64`/`datetime64[ns]`), and `table_schema` works without data.
- **Friction.**
  - The only way to list table names is `tables()`, which builds all 20. A
    `TABLE_NAMES` constant or `graph.table_names()` is missing, and the error does not
    list them.
  - `entity_key` and link-table keys are tagged JSON strings. Pathology keys run to
    hundreds of characters (see J12), and `unresolved_values.record_key` averaged
    5,068 characters per row in the benchmark.
  - Histories (medication, procedure, cancer) and attribute observations appear only as
    JSON-pointer leaves in `values` (e.g. `/history_observations/0/category`). An
    analyst has to pivot them.

### J12 — Labels for a pipeline (the dominant real journey)

Object route, three lines:

```python
sev = [p.severity for p in exam.pathology if p.severity is not None]   # exam A2 → [0]
```

Table route, which the label pipeline uses:

```python
g.records("pathology_exams")   # []   ← empty, although exam.pathology has 1 item
g.records("pathology_findings")# []
g.records("pathology_procedures")
# [{'source_key': '["tuple",[["str","procedure"],["ProcedureIdentity",[["patient_id",["str","P1"]],["performed_date",...]]]]]',
#   'target_key': '["ProcedureIdentity",[...]]'}]
# → pathology_procedures ⋈ procedure_findings ⋈ findings(accession_number) to reach an exam
```

- **Friction (H).**
  - Link tables are "supplied relationships only" by contract, while the object
    accessors resolve transitively. The same question gets different answers depending
    on the view, unless the user reads the tabular contract carefully.
  - Pathology rows carry no `accession_number`, so a three-way join over long opaque
    keys is required.
  - No document shows an end-to-end label recipe, although this is what the main
    downstream consumer does.
- **Recommendation:** UX-6.

### J13 — Curation

```python
ex.update(descripton="x")            # OK — silently creates attribute `descripton`
ex.update(exam_date=date(2020,1,3))  # stored as datetime.date; loader stores str → mixed types in one graph
ex.update(patient_id="P2")           # re-owns (owner_explicit stays False)   vs  g.assign_patient(ex, "P1") (explicit)
ex.rekey(accession_number="A2")      # ValueError: Distinct objects cannot share key ('finding', ('A2', '1'))
g.detach(ex, finding)                # ValueError: finding.accession_number is part of its key; pop or rekey it instead  (good)
g.claim_patient(ex, [...])  vs  g.set_patient_claims(ex, [...])   # add vs replace, by name
g.set_linked_accessions(ex, [...], merge=True)                     # add vs replace, by flag
setattr(ex, "accession_number", "A1y")   # also a full propagated rekey
```

- **Works.** Rekey propagation and collision checks are excellent. Plain assignment,
  `update` and `rekey` all route through the graph.
- **Friction.**
  - **`update(**fields)` is not typo-safe.** Consumer attributes are a feature, but an
    unknown name should go to `metadata`, warn, or need opt-in. mypy accepts the typo,
    because `**fields` is intentionally open.
  - There are three ways to change a key and two ways to change ownership, with
    different `owner_explicit` outcomes. `reviews/graph-core.md` also notes that
    `graph.attach(patient, exam)` and `patient.add_exam` set different ownership flags.
  - The "add vs replace" convention is split between method names
    (`claim_patient`/`set_patient_claims`) and a flag (`merge=True`).
  - A cascaded collision reports the child key (`('finding', ('A2','1'))`) rather
    than the exam the user tried to rekey.
  - `api.md` "Graph methods" omits `claim_patient`, `set_patient_claims`, `get`
    and `image_at_path`.

### J14 — Partition (train/test)

```python
split = lambda p: "test" if int(hashlib.md5(p.patient_id.encode()).hexdigest(), 16) % 2 else "train"
parts = g.partition(level="patient", key=split)      # {'test': <graph>, ...}
pe = g.partition(level="exam", key=lambda e: e.accession_number)
pe["A1"].is_context(pe["A1"].patient("P1"))          # True — ancestors come along as context
pe["A1"].unresolved_references                       # (UnresolvedReference(exam A1 → exam A2, 'missing endpoint'),)
```

- **Works.** This is a good journey. Patient-level partitions are leak-safe by
  construction, and ancestor context and cross-boundary links are visible.
- **Friction.**
  - Returning `None` as a key creates a `None` group. Dropping an item needs `[]`,
    which only the docstring documents.
  - There is no stratification or ratio helper. That is reasonable to leave to
    consumers, but a recipe in the docs would help.
  - An empty `partition_by_validation` side loses `source_scope` (graph-core note).

### J15 — Validation

```python
g = load_embed(exams=[{"acc_anon":"Z","studydate_anon":"2999-01-01","empi_anon":"P"}]).graph
validate(g)               # ValidationResult(issues=())   valid=True   ← silent
validate(g.patient("P"))  # valid=False
validate(g.exam("Z"))     # valid=False (date_plausibility ERROR)
g.partition_by_validation(level="exam")   # invalid side contains Z
```

- **Friction (H).** `validate(graph)` is the obvious first call and returns a
  clean pass. The limitation is documented in `api.md` §Current limitations, but the
  API should not return "valid" for an input it did not inspect.
- **Recommendation:** UX-2.

### J16 — Construct by hand

```python
Finding("A1", Laterality.RIGHT, "9")                       # accession, side, number
RegionOfInterest(Box(0, 0, 10, 10), "U2", "m")             # coordinates FIRST, then image_id, roi_key
RegionOfInterest("U2", "m", Box(...))                      # ValueError: ROI coordinates must contain four values
RegionOfInterest(Box(10, 10, 0, 0), "U2", "m")             # accepted (inverted box; caught only by validate)
ProcedureIdentity("P1", "2020-03-01", "B", Laterality.LEFT)  # runs; mypy: Argument 3 has incompatible type "str"; expected "Code"
Pathology()                                                # TypeError: Pathology requires an identity or both patient_id and record_id (good)
```

- **Friction.**
  - Positional order is inconsistent. `Finding` and `Exam` take keys first, while ROI
    takes geometry first.
  - The ROI arity error ("must contain four values") misdiagnoses a swapped-argument
    call.
  - `ProcedureIdentity` is lenient at runtime but strict in its annotation (`Code`).
    Typed users must build a `Code` for something the loader accepts as text.

### J17 — Persist or reuse a loaded graph

```python
pickle.loads(pickle.dumps(g))     # works (3 exams)
json.dumps(g.to_dict())           # TypeError: Object of type date is not JSON serializable
                                  #   at patient.to_dict()["attribute_observations"][0]["context_date"]
hasattr(DatasetGraph, "from_dict")# False
```

- **Friction (H).**
  - The benchmark doc's first recommendation is "reuse loaded inputs", because
    loading took 22 minutes clinically. Yet no document says a graph can be pickled,
    or what the pickle compatibility guarantees are across versions.
  - `to_dict` is documented as JSON-ready (user guide §Serialization; the `entity.py`
    docstring says "JSON-compatible"), but `Patient.to_dict()` contains
    `datetime.date`. This is a doc–code contradiction and a bug.
  - `to_dict` is one-way, with no `from_dict`.

### J18 — History and attributes as of a date

```python
p.medication_history                      # input was hormone_history=
p.hormone_history                         # AttributeError
p.history_as_of(date(2021,1,1), kind="hormone")  # TypeError: history kind must be 'medication', 'procedure', 'cancer' or a history class
g.exam("A").exam_date < date(2021,1,1)    # TypeError: '<' not supported between 'str' and 'datetime.date'
```

- **Works.** The `as_of` semantics are leakage-aware and well explained (an
  `AttributeResolution` status).
- **Friction.**
  - The input name (`hormone_history`) and the accessor name (`medication_history`)
    differ, with no alias.
  - `exam_date` is a string, while the `as_of` APIs take `date`. Users must parse it
    themselves to compare. `reviews/loading.md` LOAD-1 shows the same split causes
    duplicate procedure identities.

---

## 4. Cross-cutting friction themes

1. **Invisible objects.** There are no reprs on 8 entity classes, `DatasetGraph` or
   `Selection`, and `LoadReport` and `BreastSide` reprs embed them. This affects every
   journey.
2. **Silent success on likely mistakes.** These are `validate(graph)`,
   `update(typo=)`, unconsumed physical columns, `str` table inputs, `Code == "str"`,
   `graph.procedure(tuple)` and `partition` key `None`. The library is otherwise strict
   (`ValueError` on collisions, unknown mapping names and levels). The silent cases are
   the exceptions to that rule and should follow it.
3. **Error messages that don't offer the fix.** Unknown table, column, level, kind and
   projection names should list the valid choices, as the `load_embed` keyword typo
   already does via Python.
4. **Four issue channels; unreliable severities and dynamic codes.** Merging is not
   needed, but a map and a summary are (UX-3). Root causes are in LOAD-6.
5. **Two views, two truths.** Objects resolve relationships transitively and expose
   derived properties. Tables keep supplied links only and omit several derived
   facts. Both are defensible, but the docs do not put them side by side, and label
   builders pay for it.
6. **Three date representations** (`str` on entities, `date` in observations,
   `datetime` in tables). Comparisons fail, and procedure identity can split (LOAD-1).
7. **Overlapping ways to do one thing**, each with slightly different side effects:
   - key change: `rekey`, `update` and assignment;
   - ownership: `update(patient_id=)`, `assign_patient`, `attach` and `add_exam`;
   - add vs replace: a method-name pair in one place, a `merge=` flag in another;
   - lookup: typed lookups and `get(kind, key)`.
8. **Reference-shaped docs.** About 2,800 lines describe *semantics* precisely, but
   there is no journey index. Key facts live in one place each: `api.md` (no examples),
   the docstrings (`[]` drops, `image_at_path`, `get`), the benchmark doc (reuse
   inputs), or nowhere (pickle, `graph.parents`). The same paragraph on
   `ambiguous_finding_reference` appears verbatim in api.md, the user guide and
   contract.md.
9. **Naming seams.** These are `hormone_history` vs `medication_history`, `y_max` vs
   `y_stop`, `graph.pathology` (collection) vs `graph.exam` (lookup), and
   `claim_patient` vs `set_patient_claims` vs `set_linked_accessions(merge=)`.

---

## 5. Unreachable or rarely used surface

| Surface | Docs | Tests | Observation |
|---|---|---|---|
| `imaging.landmarks.BreastGeometry`, `LandmarkType`, `MammogramImage.add_landmark`, `.breast_geometry` | 0 (ImageLandmark named once) | 0 | Computes `depth_third_for_point` and `continuous_position_for_point`. That is localization, which `contract.md` and the coordinate doc assign to consumers. No journey reaches it. Decide whether to document and test it or move it downstream. |
| `core.primitives.PatientOrientation`, `FovRotation`, `FovHorizontalFlip`, `OrientationDirection` | 0 | 1 file | No loader binds them, so they are reachable only by hand construction. |
| `core.anatomy.ContinuousAnatomicalPosition`, `ClockFacePosition`, `Quadrant` | 0 | 1–3 | Populated by MagView normalization but not explained in the docs; tables flatten them (`quadrant_ml`, `clock_hour`). |
| `DatasetGraph.get`, `image_at_path`, `children`, `parents`, `claim_patient`, `set_patient_claims` | 0 | 0–2 | Useful (J7, J9, J13) but undiscoverable. |
| `Patient.set_history_snapshot`, `update_history`, `replace_history`, `Procedure.add_source` | 0 | 0–2 | Curation hooks with no journey. Confirm they are intended public API. |
| `RegionOfInterest.iou`, `center_distance`, `containment_ratio`, `intersection_area` | `iou` only | 1–2 | Geometry helpers for matching, which is again a consumer concern per the contract. They are fine to keep but should be documented as such. |
| `Selection.objects`, `.graph`, `.level` | 0 | — | The only way to use a selection beyond projection. |
| `core.tables.iter_records`, `TableNormalizationError`, `sources.embed.load_clinical`, `load_imaging`, `normalize_*`, `core.graph.ensure_graph` | 0 | 0–1 | They have public-looking names but are adapter internals. Prefix them with `_` or exclude them from `__all__` so editor completion stops offering them. |
| `tools/visualization/graph_assembly.py` | — | — | A good teaching artefact (step-through of J4) that the docs do not link. |

---

## 6. Ranked recommendations

Impact: how many journeys improve, and how much a silent error drops. Effort: XS
(<2 h), S (≤1 day), M (2–4 days). API impact: **additive**, **behavior** (observable
change, needs a CHANGELOG entry), or **rename** (with a deprecation alias).

| ID | Recommendation | Impact | Effort | API impact |
|---|---|---|---|---|
| **UX-1** | Add concise `__repr__` to every entity (`Exam('A1', patient='P1', 2020-01-02, 1 finding, 2 images)`), `DatasetGraph` (counts per kind, unresolved count), `Selection` (level, n) and `LoadReport` (counts + issue codes). Add `DatasetGraph.summary()` → dict of counts, and `LoadReport.issue_counts()` → `Counter` by (severity, code). | High (all journeys; notebook persona) | S | Additive |
| **UX-2** | Make `validate(graph)` traverse every registered root, or raise `TypeError` pointing to `partition_by_validation`. Never return "valid" for an uninspected graph. | High (silent pass) | XS–S | Behavior |
| **UX-3** | Issue ergonomics. Write a single "Diagnostics" doc section mapping the four channels to questions. Add stable code constants or an `IssueCode` enum with static codes plus `context["field"]` (with LOAD-6). Emit an INFO `unused_columns` issue listing physical columns no binding consumed. Make missing-identity issues name the expected physical column. Downgrade projection `missing_date` for *unsupplied* optional columns to INFO, or omit it. | High (curator; J5, J6) | M | Additive + behavior (codes/severities, with mapping table) |
| **UX-4** | Fail fast on likely mistakes: `str`/`Path`/`Mapping` table inputs raise `TypeError`; `graph.procedure(tuple)` coerces or raises; `Code.__eq__(str)` emits a one-time warning (or add `Code.matches("S")`). Make `update()` with an unknown non-field name raise unless `allow_new=True` (or require consumer state in `metadata`). | High (silent wrong answers) | S | Behavior (update guard is the largest; stage it behind a deprecation warning first) |
| **UX-5** | "Did you mean / valid choices" in every name error: columns table and semantic names (and detect a reversed direction when the value is a known semantic name), selection levels, projection names, history kinds. Add `hormone` as an alias kind, `Patient.hormone_history` as an alias property, and a public `TABLE_NAMES`. | Med-high | XS | Additive |
| **UX-6** | Close the gap between objects and tables for labels. Add `accession_number`, `finding_number` and `exam_date` convenience columns where a single resolved parent exists. Add **resolved** link tables (e.g. `exam_pathology_resolved`), or an opt-in `records(name, resolved=True)` mirroring `exam.pathology`. Add `dbt_form`, `view_modification` and `recovered_*` to `images`. Add history tables (`medication_history`, `procedure_history`, `cancer_history`, `attribute_observations`). Document a label recipe in both views. | High (dominant real journey; J11, J12, J19) | M | Additive (new columns are a schema minor version per tabular.md) |
| **UX-7** | Task index at the top of `docs/user-guide.md` (and README): "I want to… → call … → section". Merge the repeated `ambiguous_finding_reference` paragraphs into one canonical place. Add short runnable examples to `api.md`, or link each section to its guide example. Fix stale lists: guide inputs (add `body_measurements`, `cancer_history`), the public-surface import block (add `Code`, `DbtForm`, `ViewModification`, `UnkeyedRegistryEntry`, `UnresolvedClinicalRecord`), and the api.md Graph-methods list. | High (discoverability) | S | Docs only |
| **UX-8** | Persistence. Document pickle as the supported way to reuse a loaded graph, with a version caveat, and test round-trips. Fix `to_dict` JSON-readiness (`date` in attribute observations), or correct the docs. Optionally add `DatasetGraph.from_dict`. | High for J17 (22-min clinical load) | S (+M for `from_dict`) | Bug fix + additive |
| **UX-9** | Rename the ROI half-open accessors: add `y_stop`/`x_stop` to `RegionOfInterest`, and deprecate `y_max`/`x_max` (or make them inclusive after a deprecation cycle). | Med (silent off-by-one in pixel crops) | XS | Rename with alias |
| **UX-10** | Make `Selection` composable: `select`, `partition`, `copy()`/`to_graph()` (independent graph with partition semantics), `&`/`|`, `__iter__`/`__len__` documented, `.objects` documented. | Med (J10) | S–M | Additive |
| **UX-11** | Symmetric navigation and lookup. Add `Pathology.procedures`/`.findings`/`.exams` and `Procedure.exams` resolved properties. Document `graph.parents`/`get`/`image_at_path`. Add `graph.require(kind, key)`, or a `strict=True` variant, that raises `KeyError` with near matches. | Med (J7, J9) | S | Additive |
| **UX-12** | One canonical curation path per intent. Document `rekey` for keys and `assign_patient` for ownership. Unify add/replace naming (e.g. `set_patient_claims(..., merge=True)`, with `claim_patient` kept as an alias). Fix the `attach` vs `add_exam` ownership-flag divergence (graph-core). Make cascaded-collision errors name the entity the user changed. | Med | S | Additive alias + behavior (flag fix) |
| **UX-13** | Canonical dates: keep ISO text on entities (with LOAD-1), and add typed `exam.exam_day`/`performed_day` properties returning `date`. Make `as_of` APIs accept ISO strings. | Med (J18, J12) | S–M | Additive (+LOAD-1 behavior) |
| **UX-14** | Constructor ergonomics: make ROI arguments keyword-friendly (`RegionOfInterest(image_id=, roi_key=, coordinates=)`), or give swapped arguments a targeted error. Widen `ProcedureIdentity.procedure_type` to `Union[Code, str]` in the annotation to match runtime. | Low-med (J16) | XS | Typing / additive |
| **UX-15** | Decide the fate of unreached surface (§5). Document and test `BreastGeometry`/landmarks, or move them to a consumer package (they compute localization, which the contract scopes out). Underscore adapter internals. Link `tools/visualization/graph_assembly.py` from the guide as a visual walkthrough of J4. | Low-med (coherence, editor noise) | S | Rename/move (deprecation) |

**Suggested order:** UX-2, UX-1, UX-5, UX-9 and UX-7 are cheap and remove the most
silent or undiscoverable pain. Next come UX-3/UX-4, together with the loading
reviewer's LOAD-6. UX-6 and UX-8 then serve the label-pipeline consumer directly.
