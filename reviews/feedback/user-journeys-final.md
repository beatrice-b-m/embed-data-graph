CONFIRM

Both requested fixes are in revision 2.1:

1. **§4 item 2 is applied as requested.** It now requires a per-table schema
   diff, including column order, and a per-entity `to_dict` key and value-type
   diff. Both are generated from the Phase S golden tests at release.
2. **§4 item 5 is applied as requested.** The silent-changes list now names:
   - the `to_dict` key renames and removals: MODEL-11 `frame_indices`, D3
     `landmarks` and MODEL-13 `source` → `sources`;
   - UX-8a's change from dates to ISO text.

I checked the other fixes from the sign-off round against the user journeys and
found no conflicts:

- **D6:** moving the guard to a base-class step keeps J13's typo guard on every
  update path.
- **D1:** keeping the `ValueError` leaves J13 ownership behavior loud.
- **D2:** returning a naive-UTC `datetime` matches the day-level `*_day`
  properties from UX-13, which use the reported calendar day (J18 and J12).
- **Commit reordering:** moving LOAD-3 before LOAD-1, REPO-7a before D3, the
  D7a/D7b split and the new Phase 2 step 4a do not move any UX item.
