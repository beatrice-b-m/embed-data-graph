OBJECT

# Graph-core sign-off on revision 2

Ten of my 12 feedback points are applied correctly:

- Phase 0 item 12 (the pickle fix);
- CORE-8 narrowed to issues only;
- the `copy=False` guards;
- the Phase 2 order, with the subgraph at step 4;
- the CORE-2 golden test in Phase S;
- CORE-6 marked ◆;
- CORE-4 removing the graph methods;
- the `IssueSeverity` root export in Phase 1, with the CORE-11 move in
  Phase 2.2;
- CORE-10 in Phase 2.7;
- the UX-2 scope.

I accept every §7 resolution that touches my area.

Two implementation constraints in §3 are wrong as written. Both errors came
from my own feedback, and the lead transcribed them faithfully. Each would
cause a bug or an unlisted behavior change if implemented literally. Neither
reopens a decision.

## 1. §3 D6: the guard placement skips `Exam`, the main curation target

**Location:** §3, D6 row, "The check happens once, in
`MutableEntity._prepare_update`".

**Evidence:**

- `Exam._prepare_update` overrides the base method without calling `super()`
  (`clinical/exams.py:275-280`). A check in the base `_prepare_update` would
  never run for exams.
- `Exam._prepare_update` also adds `_owner_explicit` to the values. A check
  placed after that hook would see names the caller never passed.

**Fix:** replace the sentence with:

> The check runs once, on the caller's names, in a base-class step that
> subclasses do not override, for example
> `MutableEntity._check_update_names(values, allow_new)`. Both
> `graph.update`, before `_prepare_update` at `core/graph.py:778`, and the
> unregistered branch of `entity.update` at `core/entity.py:161-166` call it.
> A test covers `Exam.update(typo=…)` and `Patient.update(typo=…)`, both
> registered and unregistered.

## 2. §3 D1: "explicitly owns" narrows today's error, and no migration row covers it

**Location:** §3, D1 row, "Keep the `ValueError` when another patient
explicitly owns the exam".

**Evidence:**

- Today, both `attach` and `add_exam` raise when the exam has *any* different
  `patient_id`, explicit or not (`core/graph.py:614-617`,
  `clinical/patients.py:296-297`).
- Read literally, the D1 constraint changes that. An exam owned through a
  single source claim Q would accept `attach(P)` and silently become contested
  and unowned. None of the three D1 migration rows lists that change.

**Fix:** replace the sentence with:

> Keep the current `ValueError` whenever the exam's `patient_id` is set to a
> different patient, whether explicit or claim-derived. Only an unowned exam,
> including a contested one, accepts the new claim.

This keeps today's behavior, so no extra migration row is needed.
