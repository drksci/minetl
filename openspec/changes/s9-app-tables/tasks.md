# Tasks

Group 1 is sprint 3, task 3.4 of `docs/minetl/rebuild/SPRINTS.md`, after task 3.1 (the seam mended). One worker, one
pull request. The other groups are written at sprint 3's review.

## 1. `site_profile`, the pathfinder (sprint 3)

- [ ] 1.1 Bring #255 onto `main`: `producers/profile.py` runs the current `site_profile` rule unchanged. Verify: its four fast tests pass; ruff and pyright are clean on its files.
- [ ] 1.2 Wire it: `runner/derived/profile.py` with one step that reads `site`, `site_member`, every `statement` partition and the table the rule names, by column; one line of the list; the facet's text in `facets.yaml`. Verify: `run` on the fixtures builds and publishes `site_profile` and gives it a card with no edit to `run.py` or `publish_facets.py`; a second run calls nothing; a changed rule file runs only this producer.
- [ ] 1.3 (lead) The slow like-for-like test against `facets/derive/site-profile` of edition 2026-12-22.13. Verify: zero differences by key on every old column, or each difference is written in `CUTOVER.md` as intended or as a defect; time and peak memory in `MEASUREMENTS.md`.
- [ ] 1.4 `CUTOVER.md` (the row's state) and `README.md`. Verify: `openspec validate --all --strict`; the fast tier once, with the result in the pull request.

## 2. The other tables (sprint 4)

- [ ] 2.0 (4.0) The adaptor: an existing rule file is declared with one line. Verify: `vocabulary` and `site_neighbours` are built, published, carded and a no-op on a second run with no edit to `run.py`; a changed rule file runs only its producer; an input not yet published builds nothing and names it; the manifest's catalogue hash changes when a rule file does.
- [ ] 2.1 (4.1) `vocabulary`, `site_geography`, `site_neighbours`, `heritage_links`, `site_land`, `site_access`. Verify: each equals edition 2026-12-22.13 by key on every old column, or the difference is in `CUTOVER.md`.
- [ ] 2.2 (4.2) `places`, `site_places`, `place_places`, `site_public_places`, `nearest_cities`. Verify: equal to the edition; these files and no others carry ODbL, by a test; `place_places` peaks under half the machine's memory or is partitioned.
- [ ] 2.3 (4.4a, lead) The imagery measured: rows, bytes, hosts and time of `imagery/terrain_products` and `imagery/elevation_tiles`. Verify: the numbers and one recommendation are in `MEASUREMENTS.md`.
- [ ] 2.4 (4.3) `nearest_state_watercourse`, `site_terrain`, `site_ground`, `site_scene`. Verify: equal to the edition.
- [ ] 2.5 (4.5) `registry/sources` read from `catalog_source`; every row of `CUTOVER.md`'s table says "proven equal" or names an intended difference.
