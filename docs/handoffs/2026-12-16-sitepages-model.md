# Handoff: party names and source ids in the site views (2026-12-16)

Branch `sitepages-model`, from `main`. Worker: sitepages. Companion PR: branch `sitepages-render` (site page rendering).

## Done

- `src/ama/model/engine.py`: a party's name was chosen from its spellings only after the entity tables had been built from
  `run.ent`, so every party went to the canonical layer with a null name, and every site page said "N company records linked
  to this site carry no company name". The name is now set before the tables are built. `MODEL_VERSION` 1 to 2 so a rebuild
  does not reuse memoised results.
- `src/ama/model/views.py`: `documents` and `parties` rows carry `source_id` (the product) and `record_id`;
  `workings_summary` rows carry `source_ids` (every product that states or positions a working of that type). `src_of` read
  the jurisdiction (`au-qld`) as the product; it now reads the product. The site page fills its Source cells from these
  (companion PR); until the views are rebuilt the cells stay empty, as today.
- `tests/test_model_views.py`: builds a small canonical layer and gold, compiles the views and checks names, persons withheld,
  source ids and workings counts; one test runs the engine over synthetic MINOCC `Explorer` rows and checks the party names.
  4 of the 5 fail without the fixes.
- `.github/workflows/model.yml` (new, manual dispatch only, self-hosted runner): pulls the three QLD products the canonical
  layer needs from the private evidence bucket, stages, rebuilds the canonical layer, gold, the ledger, the views, the
  explorer data and the page manifest, runs `ama.checks`, and opens a pull request with the regenerated data.

## To regenerate the shards

1. Dispatch `model.yml` on `main` after this merges (needs `HUGGINGFACE_TOKEN` and `mdbtools` on the runner; the workflow
   stops with a message if `mdb-export` is missing).
2. Merge the pull request it opens (`model/<run id>`). The push to `main` touches `data/gold/**`, which runs `deploy.yml`;
   that regenerates the site shards with `ama.pages`. Production deploy stays a manual dispatch for the owner.

## Not verified

- `model.yml` has not run on the runner (no evidence bucket or runner here). The YAML parses.
- The rebuilt views themselves: the canonical layer is not available in this environment, so no real page has been seen
  with company names or Source cells. The code path is covered by the tests above.
