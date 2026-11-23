CONFIRM

# Graph-core final confirmation

- **D6 (§3)** now names `MutableEntity._check_update_names(values, allow_new)`.
  Two paths call it: `graph.update`, before `_prepare_update`
  (`core/graph.py:778`), and the unregistered branch of `entity.update`
  (`core/entity.py:161-166`). The row records the `Exam._prepare_update`
  bypass, and the Exam and Patient tests cover the registered and
  unregistered cases.
- **D1 (§3)** keeps today's `ValueError` for any different `patient_id`,
  whether explicit or claim-derived, and no extra migration row is needed.
- **The other sign-off fixes and the new Phase 2 step 4a.** None conflicts with
  the graph core:
  - Step 4a (MODEL-7 → MODEL-5) runs after the graph index work in step 1, so
    the CORE-9 hook declarations in `core/entity.py` land first.
  - The MODEL-5 field specs exist before D6 in Phase 3, so D6's "declared
    fields" can read from them.
