# Tasks

After `unify-layer` milestone 3. One pull request a task.

- [ ] 1.1 The views that give the new tables in the old shape, and the adaptor: a rule file is declared with one line. Check: `site_neighbours` is built, published, carded and a no-op on a second run with no edit to `run.py`; a changed rule file runs only its producer; an input not yet published builds nothing and names it; the manifest's catalogue hash changes when a rule file does.
- [ ] 1.2 `site_neighbours`, `heritage_links`, `site_land`, `site_access`. Check: each equals edition 2026-12-22.13 by key on every old column, or the difference is in `CUTOVER.md`.
- [ ] 1.3 `site_places`, `place_places`, `site_public_places`, `nearest_cities`. Check: equal to the edition; those with OpenStreetMap rows carry ODbL, by a test; `place_places` peaks under half the machine's memory or is partitioned.
- [ ] 1.4 (lead) The imagery measured: rows, bytes, hosts and time of `imagery/terrain_products` and `imagery/elevation_tiles`. Check: the numbers and one recommendation are in `measurements.md` of this change.
- [ ] 1.5 `nearest_state_watercourse`, `site_terrain`, `site_ground`, `site_scene`. Check: equal to the edition.
- [ ] 1.6 `registry/sources` read from `catalog_source`; every row of `CUTOVER.md`'s table says "proven equal" or names an intended difference.
