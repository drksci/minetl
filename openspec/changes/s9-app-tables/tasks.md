# Tasks

Group 1 is sprint 3, task 3.4 of `docs/minetl/rebuild/SPRINTS.md`, after task 3.1 (the seam mended). One worker, one
pull request. The other groups are written at sprint 3's review.

## 1. `site_profile`, the pathfinder (sprint 3)

- [x] 1.1 Bring #255 onto `main`: `producers/profile.py` runs the current `site_profile` rule unchanged. Verify: its four fast tests pass; ruff and pyright are clean on its files.
- [x] 1.2 Wire it: `runner/derived/profile.py` with one step that reads `site`, `site_member`, every `statement` partition and the table the rule names, by column; one line of the list; the facet's text in `facets.yaml`. Verify: `run` on the fixtures builds and publishes `site_profile` and gives it a card with no edit to `run.py` or `publish_facets.py`; a second run calls nothing; a changed rule file runs only this producer.
- [ ] 1.3 (lead) The slow like-for-like test against `facets/derive/site-profile` of edition 2026-12-22.13. Verify: zero differences by key on every old column, or each difference is written in `CUTOVER.md` as intended or as a defect; time and peak memory in `MEASUREMENTS.md`.
- [ ] 1.4 `CUTOVER.md` (the row's state) and `README.md`. Verify: `openspec validate --all --strict`; the fast tier once, with the result in the pull request.

## 2. The other tables (sprint 4, in outline)

- [ ] 2.1 `site_geography`, `vocabulary`, `site_neighbours`.
- [ ] 2.2 `site_land`, `site_access`.
- [ ] 2.3 `site_ground`, `site_scene`: the lead first measures what the rasters need (bytes, time, where they are kept).
- [ ] 2.4 The five place tables, from OpenStreetMap, with ODbL on their files only.
- [ ] 2.5 `registry/sources` read from `catalog_source`; every row of `CUTOVER.md`'s table says "proven equal" or names an intended difference.
