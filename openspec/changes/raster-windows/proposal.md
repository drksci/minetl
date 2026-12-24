# Proposal

## Why

The cutover waits until the rebuild does everything the current pipeline does. `docs/minetl/rebuild/PARITY.md` (S9, P10,
H8, gap 3) finds that it cannot read pixels, and that no change says how it will. The four raster sources are
`au_qld_dem_latest`, `au_qld_dem_timeseries`, `au_qld_aerial_latest` (`arcgis_image`) and `xx_copernicus_dem_glo30`
(`cog_grid`).

**What is there.** Both kinds are read by reference: the service's description, its items, or its list of files, each
with an address and a footprint. That part is complete, and stays as it is.

**What is missing in the source layer** is one thing: the bodies behind those addresses. "Only landing touches a
publisher", so no layer above can fetch them for itself. Choosing sites, joining windows, measuring slope and drawing
scenes are above the source layer, and are not proposed here.

**Part of milestone M8** (layer 1 closed; the lead gives it a row of its own in `OPERATING.md`). It demonstrates that
the source layer fetches the windows it is asked for, stores them as served, and asks for none of them twice.
**Time target:** two hours. **Implementer:** Sonnet, one worker. **Lead and reviewer:** Opus.

## What Changes

- Two collection kinds, in one module, beside the listings they read, as `ckan_files` is beside `ckan`:
  - `arcgis_image_windows`: for each envelope of the entry and each listed item under its centre, or the one the entry's
    rule picks, the image as the server drew it, at the item's own cell unless the entry says another;
  - `cog_grid_files`: each listed file whose footprint touches an envelope, whole.
- Both give one table, `raster`: a row for each stored body with what its GeoTIFF header states. Pixels stay in the body.
- The envelopes are the `envelopes` option, written in the entry or named by `study_area`, as `arcgis` has them today.
- They ask for what the frozen pipeline asks for, and not more: the same items, cell sizes and boxes.
- Two rules for every collection: a unit whose listing gives no change marker is asked for again after the entry's
  cadence, and a unit fetched twice has one row.
- Five new catalogue entries. The four entries the live pipeline reads are not edited.

## Out of scope

Each belongs to a layer that is on hold, or to another change:

- choosing which sites get a window, and falling back from a finer source to a coarser one (`views.beyond`);
- hillshade, slope, relief, no-data share, whether a surface is LiDAR, joining exports, resampling to another grid;
- `site_terrain`, `site_ground`, `site_scene`, and everything else in `s9-app-tables`;
- deleting the capture code, which the frozen pipeline uses until the cutover;
- loading the windows. This change proves one window of each source; how many are fetched is the run's business.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: windows and files of raster sources, as collections.

## Impact

Files this change may touch: `src/minetl/connectors/rasters.py` (new), `src/minetl/connectors/{arcgis,arcgis_image,
ports}.py`, `src/minetl/landing/{connector,land,collection}.py`, `src/minetl/runner/{fill,cycle,run,__main__}.py`, `catalog/sources/{au,xx}.yaml` (new entries only),
`catalog/minetl/study_areas.yaml` (three new areas), `tests/minetl/rebuild/{serving,test_adapter_raster,
test_adapter_kinds,test_option_names,test_connector_shared,test_fill}.py`, `docs/COSTS.md`, `docs/minetl/rebuild/**`.

- **Frozen pipeline (D172):** `connectors` is shared with it. No entry it reads changes, no request it sends changes, and
  its own tests pass unedited (`test_views_capture.py`, `test_minetl_cog_grid.py`, `test_live_entries.py`). Merging
  touches shared code and `catalog/`, so it is batched with other such merges.
- **Built after** `cocoindex-sources` 3.4, which moves collections into the engine. Nothing here depends on how: a kind
  imports no engine. Building first would only mean testing the collection path twice.
- **Dependencies:** none new. `rasterio`, `pyproj` and `shapely` are here.
- **Money:** none. Requests to two public hosts.
- **Owner decisions touched, none contradicted:** two datasets, licence on each file (ADR 0005); non-commercial items are
  published and labelled (D107); native pixels, none averaged (D124); no satellite fill (D90); source data unaltered
  (D176); nothing twice (D79). PLAN.md section 17: "Delta fetch, raw before snapshot"; "Rerun does nothing".

## Success

| Command, on the iMac | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_adapter_raster.py tests/minetl/rebuild/test_adapter_kinds.py` | all pass, no network | 60 s |
| `pytest tests/minetl/test_views_capture.py tests/minetl/test_minetl_cog_grid.py tests/minetl/rebuild/test_live_entries.py` | all pass, files unedited | 60 s |
| `land au_qld_dem_latest_windows --units 1`, twice (lead, live) | the first fetches one window; the second sends no request | 2 min |
| `openspec validate --all --strict` | passes | 30 s |

## Approval

Approved by the architect, 2026-12-24, with the rulings in design section 6. Built after `cocoindex-sources` 3.4 is merged.
