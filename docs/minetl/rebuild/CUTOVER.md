# Cutover

How prospect moves from the old pipeline's tables to the rebuild's facets. One table at a time, through one
place, with both sides compared until they are equal. No compatibility layer, no migration of old data, and
one version of everything once a table has moved (PLAN.md section 1b).

## The switch

Prospect's atlas build reads every input through one reader: `atlas/src/input.ts` `openInput`, which creates
one DuckDB view per contract table from the files named in `atlas/catalog/input.yaml`, resolved by
`atlas/src/edition.ts`. That is the only place that changes. `--input <dir>` already points the build at a
local folder, which is how a new table is tried without touching anything live.

For each table: build it by the new path; compare with the old table of the same edition; point the reader
at the new file; run the atlas build on both and compare its output; delete the old read. The way back, at
any point before the old pipeline is deleted, is to point the reader at the previous edition.

## State, 2026-12-23

The comparison target is edition **2026-12-22.13** (`drksci/minetl` at `484a5969…`). Its inputs are frozen,
with checksums that match the edition manifest, on the iMac at `~/minetl-runs/rebuild-baseline/`
(`edition-13/`: the store that built it; `edition-12/`: the previous sites and aliases, which the registry
reads). The proof is `tests/minetl/rebuild/test_side_by_side.py` (slow tier, about 3 minutes).

Two claims, kept apart:

1. The old code reproduces edition 13 from the frozen inputs: yes, for all 22 harmonised sources and the four
   registry tables.
2. The new path (table resources, the `statement` and `site` producers as engine steps, stamping, compaction
   into the published layout on a `file://` store) gives the same rows: yes, zero differences by key on every
   old column; a second run calls nothing and writes nothing.

What claim 2 does not cover: the old store kept decoded tables, not page bodies, so the comparison starts at
imported tables (a test harness; nothing is migrated). The landing half (bodies as served, stored, decoded
with no network) is proven on recorded responses and on a live pin of `au_qld_minocc`, by the adapter
contract suite.

| App input (old table) | Rows | New facet | Proof | State |
|---|---|---|---|---|
| `registry/sites` | 141,646 | `site` (`facets/site/all`) | equal on all 107 columns, `site_id` read as `id` | **proven equal**; reader change drafted |
| `registry/site-members` | 191,427 | `site_member` | equal on all columns | proven equal (not read by the atlas build today) |
| `registry/conflicts` | 25,639 | `site_conflict` | equal | proven equal (not read by the atlas build) |
| `registry/aliases` | 49,801 | `site_alias` | equal | proven equal (not read by the atlas build); dropped at the cutover (D174) |
| `registry/sources` | 22 | `catalog_source` (S2, with the cards) | row for row | old pipeline |
| `derive/site-profile` | 55,521 | `site_profile` (`facets/site_profile/all`), by the current rule | row for row (`test_profile_side_by_side.py`, not yet run) | built by `run`; not yet compared |
| `geo/site-geography`, `geo/vocabulary`, `geo/site-neighbours` | 141,646; 545; 2,997,919 | derived facets | row for row | old pipeline |
| `access/site-land`, `access/site-access` | 26,234; 141,646 | derived facets | row for row | old pipeline |
| `ground/site-ground`, `terrain/site-scene` | 141,646 each | derived facets (rasters by reference) | row for row | old pipeline |
| `dossier/site-dossier` | 28 | kept as it is; existing dossiers and URLs stay | not rebuilt | old pipeline |
| `geo/places`, `geo/site-places`, `geo/place-places`, `places/site-public-places`, `geo/nearest-cities` (ODbL, own dataset) | 22,282 to 9,343,969 | place facets from OpenStreetMap (S5) | row for row | old pipeline |

The tables marked "old pipeline" are S9 (`openspec/changes/s9-app-tables`): `derive/site-profile` in sprint 3, the
others in sprint 4 ([SPRINTS.md](SPRINTS.md)). Until they have moved, the old edition keeps running and the app keeps reading
it for them. The old top list (Cairns, top 25) is configuration to be replaced by the site-selection facet,
not output to match.

`site_profile` is built only once `tables/au_qld_minocc_db/resources` is published: without that table every
site's `has_resource` would read as unknown.

## Differences that are intended

| Old | New | Why |
|---|---|---|
| `sites.site_id` | `site.id` | one name for a facet's own identity (NAMING.md section 4). The reader maps it once |
| `site-profile.site_id` | `site_profile.id` | the same |
| `facet`, `facet_version`, `inputs_id`, `executor`, `model`, `adapter` on `site-profile` | the provenance columns below | replaced by them |
| no provenance columns | `row_hash`, `source`, `licence`, `origin`, `producer`, `producer_version`, `input_hash` on every row | NAMING.md section 4. The reader ignores columns outside its contract |
| `drksci/minetl` `registry/sites/part-00000.parquet` | `drksci/minetl-facets` `facets/site/all/part-00000.parquet` | the layout of NAMING.md section 2; published in S2, with the owner's OK |

## Ready to start means

`site` built by the new path with zero unexplained differences (done); the reader change prepared on a
prospect branch as a draft pull request, not merged or deployed (see the pull request); nothing live changed
(true). Publishing to Hugging Face and switching the live app each wait for the owner's OK.

## Deleted at cutover

The pull request that moves the last table also deletes, in minetl: `jobs/harmonise.py`, `jobs/ingest.py`,
`jobs/minetl_ingest.py`, `jobs/release.py`, `publish/` and the old CLI commands that drive them; and the
three helpers the rebuild restates from `jobs/harmonise.py` so as not to import the frozen jobs
(`producers/statement.py` `mapping_tables`, `producers/site.py` `register_source`, `runner/catalogue.py`
mapping lookup) become the only copies. `harness/baseline.py` and the side-by-side test go with the baseline.
