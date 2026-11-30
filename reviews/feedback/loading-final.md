OBJECT

Both requested checks pass:

1. **Phase 0 order:** LOAD-3 is step 6 and LOAD-1 is step 7. The LOAD-1 text cites the LOAD-3 `value_parse` code with `grain="procedure"` and `field="performed_date"`. Confirmed.
2. **LOAD-9 dependency:** step 4a (MODEL-7 → MODEL-5) runs before the loader steps, and LOAD-9 stays at 5.8. That resolves the dependency I raised. Confirmed.

One sign-off fix conflicts with loading and is blocking.

**§3 D2: the new naive-UTC return contract cannot supply the reported calendar day that LOAD-1 and the loader need.**

- **Location:** §3, D2 implementation constraints: "`parse_clinical_date` returns a naive-UTC `datetime` … Day-level consumers (validation, `history_known_on` and `history_as_of`, LOAD-1 identity text and the `*_day` properties) take the calendar day as reported, before UTC conversion."
- **Problem:**
  - A naive-UTC `datetime` has already discarded the offset, so the reported day cannot be recovered from it. For `2020-01-02T23:30:00-05:00`, `.date()` on the return value gives `2020-01-03`, which is the reading the constraint forbids.
  - Phase 0 step 5 rewires the loader's `_date_value` (patient attribute `context_date`, body-measurement dates; `loader.py:1838-1861`) to this parser. Step 7 (LOAD-1) builds identity text with it. Following the contract literally, both would key and date by the UTC day.
  - This also changes today's loader behavior for tz-aware pandas timestamps. `_date_value` currently calls `value.date()` and gets the reported day.
- **Exact fix:** in the D2 row, after the sentence beginning "`parse_clinical_date` returns a naive-UTC `datetime`", add:

  > "`core/dates.py` also exposes `parse_clinical_day(value) -> Optional[date]`, the calendar day as reported (no UTC conversion), sharing the same grammar. Day-level consumers, including the loader's `_date_value` sites and LOAD-1 identity text (`parse_clinical_day(v).isoformat()`), call it; only projection calls `parse_clinical_date`."

  Make the same change to the Phase 0 step 4 text: "`parse_clinical_date` and `parse_clinical_day`".

OBJECT: Phase 0 order and the LOAD-9 dependency are confirmed, but D2's naive-UTC return cannot give the reported calendar day, so add `parse_clinical_day` for LOAD-1 and the loader date sites.

## Rev 2.2

CONFIRM

- **§3, D2 row:** adds `parse_clinical_day(value) -> Optional[date]`, which uses the same grammar and returns the day as reported, without UTC conversion. Only projection calls `parse_clinical_date`. The loader's `_date_value` sites and LOAD-1 identity text (`parse_clinical_day(v).isoformat()`) are named as callers of `parse_clinical_day`, and a parser test pins both readings. This matches the proposed fix.
- **§5, Phase 0 step 4:** names both functions and their return contracts.

CONFIRM: the D2 row and Phase 0 step 4 carry the `parse_clinical_day` fix as proposed. Loading signs off on revision 2.2.
