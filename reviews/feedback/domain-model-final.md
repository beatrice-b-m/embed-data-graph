CONFIRM

Domain-model reviewer, final check of `reviews/README.md` revision 2.1. I
checked only the items listed in the request.

1. **Phase 2 step 4a** (`README.md:285-287`) runs MODEL-7, then MODEL-5, before
   **Loader**. Step 5.8 relies on it (`:297-298`), and step 7 now starts at
   MODEL-12 (`:311`). This resolves the ordering conflict. MODEL-13 (5.3) now
   lands after the `Field` specs exist, so it adds `sources` through them
   rather than by hand. That is consistent with the plan.
2. **D2** (`README.md:107`) now specifies:
   - a naive-UTC `datetime` that keeps ISO time and offset;
   - the 1678–2262 range check staying in projection;
   - day-level consumers taking the reported calendar day before UTC
     conversion;
   - the `2020-01-02T23:30:00-05:00` test with both readings.

   This matches my fix.
3. **MODEL-3** (`README.md:280-281`) consolidates into `clinical/incomplete.py`
   and widens its docstring to cover keyless registry rows. This matches my
   fix.

I checked the §7 "Sign-off round" fixes for conflicts with the domain model and
found none:

- The D6 base-class check can use the MODEL-5 declared fields from step 4a.
- `Exam._prepare_update`'s ownership rule is untouched.
- The D1 `ValueError`, REPO-7a before D3, LOAD-3 before LOAD-1, the D7 split
  and the `to_dict` key/type diff do not touch domain types beyond what is
  already planned.

## Rev 2.2

CONFIRM

The D2 row (`README.md:107`) and Phase 0 step 4 (`README.md:184-185`) are
correct.

- My rev-2 wording ("`.date()` of the parsed value before UTC conversion") could
  not be implemented on top of a naive-UTC return. A separate
  `parse_clinical_day` that uses the same grammar is the right contract.
- The consumer list is complete for the domain model: validation,
  `history_known_on`/`history_as_of`, `context_date`, LOAD-1 identity text and
  the `*_day` properties.
- When step 6 implements LOAD-1, guard the `None` return: an unparseable value
  keeps its stripped text, as §5 already states. Do not call `.isoformat()` on
  `None`.
