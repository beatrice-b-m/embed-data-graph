OBJECT

Revision 2 applies all 12 of my feedback points correctly, and I accept the
§7 resolutions that touch tabular:

- all date rewiring lands in Phase 0;
- the UX-3 split, with the severity change in Phase 3 under my rule;
- UX-6 at the end of Phase 2 step 6, after TAB-6, with named tables and
  structural columns only;
- `source_y_max`/`source_x_max` keep their names.

One blocking gap remains. It was introduced by the decision to move all date
rewiring into Phase 0.

## Blocking

1. **§3 D2 constraints and §5 Phase 0 step 5: the shared parser's return type
   and its timestamp handling are unspecified.**
   - **Problem:** Phase 0 step 5 rewires `tabular._date` to
     `parse_clinical_date`. Today `_date` (`core/tabular.py:208-227`) does
     three things:
     - it keeps time of day;
     - it converts ISO offsets to naive UTC;
     - it nulls values outside 1678–2262, matching the documented projection
       contract (`docs/tabular.md` "Dates, codes and diagnostics";
       `docs/contract.md`).

     `domain-model.md:176` specifies `-> Optional[date]`. Implemented that
     way, every projected datetime column would silently lose its time and
     offset normalization. That change is not among the §4 item 5 silent
     changes. The domain sign-off raises the same issue as its point 2; one
     fix resolves both.
   - **Fix:** append to the D2 constraints:
     > "`parse_clinical_date` returns a naive-UTC `datetime`, preserving ISO
     > time and offset as projection does today. The 1678–2262 range check
     > stays in projection. Day-level consumers (validation,
     > `history_known_on`/`history_as_of`, LOAD-1 identity text, `*_day`
     > properties) take the calendar day as reported, before UTC conversion.
     > A golden case with `2020-01-02T23:30:00-05:00` pins both readings."

## Record (non-blocking; corrects my own evidence)

- The Phase 1 TAB-1 figure of about 19% is right. The figures in my
  `tabular.md` TAB-1 and in feedback point 11 (0.855 s vs 0.205 s) were a
  cold-start artifact: the first `table()` call paid the pandas import.
- Re-run warm on `fixture(400)`:
  - 20× `table()`: 0.236 s against `tables()`: 0.199 s, a 16% gain.
  - At `fixture(1000)`, 19 tables without `values`: 0.363 s per table
    against 0.294 s batched, a 19% gain.
- TAB-1 stands on the UX case, and as a guard against future per-call
  overhead. The benchmark extension in Phase 1 should report warm medians.

OBJECT: one blocking point. D2 must make `parse_clinical_date` return a naive-UTC `datetime` that preserves time, so the Phase 0 rewiring of `tabular._date` does not silently drop timestamps. Everything else in revision 2 is applied correctly.
