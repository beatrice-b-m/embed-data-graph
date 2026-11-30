CONFIRM

1. **D2 (§3, line 107): applied as requested.** The row now has:
   - a naive-UTC `datetime` return that keeps time and offset;
   - the 1678–2262 range check, staying in projection;
   - day-level consumers that take the reported calendar day before UTC
     conversion;
   - the golden case. Its stated values are correct:
     `2020-01-02T23:30:00-05:00` projects to `2020-01-03 04:30`, with day
     `2020-01-02`.
2. **Phase 1 TAB-1 (lines 224-228): applied as requested.** The text now has:
   - a gain of about 16–19% in warm runs;
   - warm medians reported by the benchmark;
   - the case for TAB-1 framed mainly as UX.
3. **"Sign-off round" items: no conflict with the tabular area.**
   - D7b's fallback ports `--compare-views` into `tabular_projection.py`
     before the script is deleted, so the TAB-6 parity guard survives either
     answer to Q1.
   - Moving MODEL-7 and MODEL-5 earlier (Phase 2 step 4a) leaves TAB-5's
     separate column spec and the TAB-2 → TAB-5 → TAB-6 → UX-6 order
     unchanged.
   - Moving LOAD-3 before LOAD-1 and the REPO-7a/D3 swap do not touch
     projection.

CONFIRM: the D2 return contract and the TAB-1 wording in revision 2.1 are correct, and none of the sign-off-round changes conflict with the tabular area.

## Rev 2.2

CONFIRM

- **D2 row (§3, line 107): correct.**
  - Splitting into `parse_clinical_date` and `parse_clinical_day` resolves
    the problem the loading reviewer found. Projection keeps its naive-UTC,
    time-preserving behavior and the 1678–2262 range check, and is the only
    caller of `parse_clinical_date`.
  - Every day-level consumer gets the reported calendar day: validation, the
    history as-of functions, the `_date_value` sites, LOAD-1 identity text and
    the `*_day` properties.
  - The golden case's values are unchanged and correct.
- **Phase 0 step 4: correct.** It lands both functions with tests before step
  5 rewires the callers. Read step 5's "the shared parser" as the split that D2
  defines.
- **Non-blocking note for the implementer:** both functions must treat pandas
  `NaT` and NaN as missing, as `_date_value` and `tabular._date` do today.

CONFIRM: the rev 2.2 split into `parse_clinical_date` (projection only) and `parse_clinical_day` (day-level consumers) is correct, and Phase 0 step 4 lands both before any caller is rewired.
