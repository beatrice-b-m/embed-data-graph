OBJECT

Domain-model reviewer, sign-off on `reviews/README.md` revision 2.

All 13 of my feedback points are applied correctly. I checked: the D3 move and
stay lists; the dates landing entirely in Phase 0 (including integer
`YYYYMMDD`); the MODEL-5/7 tightenings in Phase 3; the LOAD-10 + MODEL-10
merge; LOAD-8 superseding the MODEL-3 setters; MODEL-13 placed before LOAD-5;
the MODEL-11 remainder; the placement of MODEL-14 and MODEL-16; and the pickle
policy.

I accept every §7 resolution and the Q2 recommendation to drop
`PatientOrientation`. The catalog's "unresolved" status for V1c DICOM
attributes is a sound basis, and binding it later would be additive.

**Record-type home: confirmed, use `clinical/incomplete.py`.** It is the
documented path (`docs/contract.md:210`, `docs/api.md:391`,
`tests/typing/public_api.py`), so this saves a migration row. Update the module
docstring to cover keyless registry rows, not only "incomplete" identities.

Two blocking points, both introduced or left unresolved by revision 2:

1. **§5 Phase 2: LOAD-9 is ordered after MODEL-5, but the steps run the other
   way.**
   - **Problem:** step 5.8 reads "LOAD-9, after MODEL-5 and following the
     boundary rule". MODEL-5 (field specs) sits in step 7, which comes after
     step 5. Taken in order, LOAD-9 either lands before the `Field` specs it
     must call, or it blocks step 5.
   - **Fix:** move "MODEL-7 helpers (no key stripping) → MODEL-5 field specs (no
     source tightening)" out of step 7 into a new step 4a, before **Loader**.
     They depend only on `core/entity.py`, not on the loader or tabular steps.
     Step 7 then begins at "MODEL-12 module moves".

2. **§2 Dates / §3 D2: the shared parser's return type and timestamp semantics
   are unspecified, and the two source reports conflict.**
   - **Problem:** `domain-model.md:176` proposes `parse_clinical_date -> Optional[date]`,
     while `tabular.md:211` proposes `-> Optional[datetime]`. Phase 0 step 5
     rewires `tabular._date` to the shared parser. The documented projection
     contract (`docs/contract.md:234-235`) is "strict ISO (including
     timestamps) … normalized to naive UTC". A `date` return would silently
     drop time-of-day and the offset normalization from every projected date
     column. That change is not in the §4 silent-changes list.
   - **Fix:** add this to the D2 constraints: "`parse_clinical_date` returns a
     naive-UTC `datetime` that preserves ISO time and offset, exactly as
     projection does today. The 1678–2262 range check stays in projection.
     Day-level consumers (`history_known_on`, validation, LOAD-1 identity text,
     `*_day` properties) use `.date()` of the parsed value **before** UTC
     conversion, so an offset timestamp never shifts the clinical day."
     Pin it with a parser test for `2020-01-02T23:30:00-05:00`: projection
     gives `2020-01-03 04:30`, and the day is `2020-01-02`.
