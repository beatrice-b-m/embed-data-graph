OBJECT

All 12 of my feedback points are applied correctly, and I accept every §7
resolution that touches my area. That includes UX-6 as narrowed: named resolved
tables, structural parent columns only, and no exam columns on pathology rows.

I re-walked J6, J12, J15 and J17 against revision 2 and found no ordering
conflicts. The order now lands each fix as follows:

- **J15:** fixed in Phase 0. Step 5, the date rewiring, lands before step 10,
  UX-2, so there is no `date_format` noise.
- **J17:** fixed in Phase 0, by steps 11 and 12, with the documentation in
  Phase 1.
- **J6:** gets its map, `issue_counts` and `unused_columns` in Phase 1, and its
  severities in Phase 3 with LOAD-6.
- **J12:** gets the recipe and TAB-1 in Phase 1, and `exam_pathology` at the end
  of Phase 2.6.

I have one blocking point.

1. **§4 CHANGELOG requirements, items 2 and 5: `to_dict` output changes are not
   covered.** This is the J17 JSON-export persona.

   **What's wrong.** The schema diff in item 2 lists tables only. Revision 2
   changes the `to_dict` keys and value types, and nothing in §4 requires listing
   that. A consumer that reads exported dicts with `d.get(...)` gets `None` and no
   error. That is exactly the silent class this policy exists to catch.

   **Evidence.** The current keys were probed on `main`:

   - `RegionOfInterest.to_dict()` has `frame_indices`, which Phase 3 MODEL-11
     renames to `source_frame_indices`.
   - `MammogramImage.to_dict()` has `landmarks`, which D3 removes.
   - MODEL-13 replaces the single `source` with a `sources` tuple.
   - UX-8a turns `date` values, for example in patient attribute observations,
     into ISO strings.

   Phase S already golden-tests `to_dict`, so the diff will be known.

   **Exact fix.**

   - In §4 item 2, change the heading to "Per-table schema diff **and per-entity
     `to_dict` key/value-type diff**". Generate it from the Phase S `to_dict`
     golden tests at release.
   - In §4 item 5, add to the silent-changes list: "`to_dict` key renames and
     removals (MODEL-11 `frame_indices`, D3 `landmarks`, MODEL-13
     `source`→`sources`) and UX-8a date→ISO text".

A correction to my own report: J17 in `reviews/user-journeys.md` said pickling
works. That holds only for graphs without load issues. I re-probed it: a graph
with a merge conflict fails with `TypeError: cannot pickle 'mappingproxy'
object`. Revision 2 already reflects this correctly in Phase 0, step 12.

OBJECT: one blocking point. §4 must list the `to_dict` key and type changes
(MODEL-11, D3, MODEL-13, UX-8a) in the schema diff and in the silent-changes
list. Everything else is signed off.
