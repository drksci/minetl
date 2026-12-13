# Per-site terrain, hydrology and imagery products

**Status:** design, plus a one-site prototype that ran. The source survey, licences,
exact observations and failures are in [research/terrain-imagery.md](research/terrain-imagery.md);
the prototype script is [research/prototypes/terrain_site.py](research/prototypes/terrain_site.py)
(run three times with identical output; not part of the pipeline and not covered by
tests).

For every site in gold, AMA commits small **derived** rows: terrain statistics,
hydrology context, and an index of which imagery covers the site. Rasters and point
clouds are never stored in git. They are read remotely as Cloud Optimized GeoTIFF by
range request, or downloaded once per job to the runner's disk.

## 1. Sources

Chosen for v1, all verified by fetching:

| Need | Source | Access | Licence |
|---|---|---|---|
| Elevation, Australia | Geoscience Australia 1 arc-second DEM-H (hydrologically enforced), about 30 m | one national COG on `data.dea.ga.gov.au`, anonymous range reads | CC BY 4.0 |
| Elevation, anywhere | Copernicus GLO-30, about 30 m, a surface model | 1 degree COG tiles in a public bucket, anonymous | free under the Copernicus licence; the licence text itself was not opened |
| Streams, Australia | Geofabric Surface Hydrology (network and cartography) | ArcGIS feature service, or one 1.5 GB file download | CC BY 4.0 |
| Satellite time series | Sentinel-2 and Landsat through STAC (Digital Earth Australia; Element84 for Sentinel-2) | STAC search; DEA COGs are anonymously readable | DEA CC BY 4.0 |
| Historic aerial photography index, Australia | Geoscience Australia historical aerial photography: 1.2 million photo centres with film, date, scale and a scanned flag | ArcGIS feature service | CC BY 4.0 |

Not usable, and why:

- **LiDAR.** The national 5 m LiDAR coverage is patchy (all zero at the fixture site);
  the ELVIS ordering API refuses direct calls, so it cannot run in CI; no public
  COPC or EPT point clouds were found. `lidar_available` is recorded per site and the
  30 m model is the baseline.
- **State aerial imagery tiles.** South Australia and Victoria tile services are
  licensed or subscriber-only. Only index rows (which flights cover a point) are used,
  never frames. Queensland, Tasmania and New South Wales have indexes whose terms were
  not read: not used until they are.
- **Mapbox.** Its product terms (read 2026-12-13, clauses 1.5, 1.6 and 1.9) forbid
  deriving or extracting data, machine-learning use, bulk queries, and caching or storing
  its content. It is used for display in the live map only and is never an input to
  analysis (DECISIONS D39; research/mapbox-terms.md). The owner's suggestion to use
  Mapbox satellite and Terrain-DEM for analysis was checked and cannot be adopted.

Global structure: the elevation source for a country comes from the catalogue
(`catalog/rasters.yaml`: a default of Copernicus GLO-30 and per-country overrides such
as DEM-H for `AU`). Hydrology and aerial indexes are per-country sources with their
own licence fields, exactly like site sources.

## 2. Products

Every table has `ama_id`, `source_id`, `source_version`, `method`, `method_version`,
`licence`. There is no timestamp column: outputs must be deterministic.

**`terrain_stats`**, one row per site and elevation source, over a square window of
half-width `box_half_m` (default 1,000 m):
`dem, box_half_m, n_px, nodata_px, elev_min_m, elev_max_m, elev_mean_m, relief_m,
slope_mean_deg, slope_max_deg, aspect_dominant, aspect_hist (8 bins), lidar_available`.
Slope is computed after scaling pixel size to metres at the site's latitude.

**`hydrology`**, one row per site:
`nearest_dist_m, nearest_hydro_id, nearest_name, hierarchy, perennial,
nearest_named_dist_m, nearest_named_name, upstream_area_m2, search_radius_m`.
The Geofabric has no stream order; `strahler_order` is added only when a flow network
derived from the DEM exists (SPEC-PROSPECTING).

The pixels themselves (dated chips and aerial frames, with provenance) are specified in
[SPEC-IMAGERY.md](SPEC-IMAGERY.md); the index below is the summary kept on the site.

**`imagery_index`**, long form, one row per site and collection or film:
`kind (s2 | landsat | aerial), collection_or_film, n_items, n_dates, first_date,
last_date, cloud_lt, scale, scanned, licence`.

Later, not v1: change through time (vegetation and bare-ground series), disturbance
footprints, volume estimates from LiDAR differencing, small per-site overlay tiles.
Overlays in the UI are drawn client-side from COG or PMTiles hosted through the storage
port; nothing raster is committed.

Paths: `data/analysis/<product>/<country>/<tile>.parquet`, where `<tile>` is the
1 degree cell of the site (for example `S34E138`), sorted by `ama_id`.

## 3. Pipeline

One CocoIndex component per (product, 1 degree tile), memoised on the list of site ids
and coordinates in that tile and on the raster's version. A tile re-runs only when a
site in it moves or appears, or the raster is re-released. Per-tile, not per-site,
because the measured cost is dominated by round trips:

| | Measured at the fixture | Plan |
|---|---|---|
| Terrain window from DEM-H | 0.7 to 0.9 s, about 1 MB transferred | read each tile's sites with a thread pool, one open dataset per tile |
| Nearest stream by per-site query | about 2 s | download the Geofabric once per job, join locally |
| Imagery index by per-site STAC search | 8 to 42 s on the DEA endpoint | search once per satellite tile or path/row, and fetch the aerial photo centres in bulk, then join locally |
| Whole prototype run | 8.1 to 9.2 s, about 3.7 MB | |

Budget arithmetic, with its assumptions: 200,000 sites at 0.8 s is 44 hours serial for
terrain; with 16 threads on one runner that would be about 2.8 hours, which assumes
linear thread scaling that was not measured. Shard by country and 10 degree block in a
workflow matrix, each job under the 30 minute cap of DECISIONS D15 where possible, and
never more than a few jobs in parallel against one publisher. The naive per-site design
(472 hours, about 740 GB transferred) is the thing to avoid.

Failure handling: a tile that fails leaves its previous Parquet in place and is
reported; a publisher outage fails the job without committing partial tiles.

## 4. Fixture

Gold site `AMA-2T645RTO4X` (Burra West, South Australia; 138.8719, -33.7025), 2 km box.
Values observed by the prototype on 2026-12-13, to be reproduced by the built pipeline
within the stated tolerance:

| Quantity | DEM-H | Copernicus GLO-30 | Tolerance |
|---|---|---|---|
| Elevation min / max / mean (m) | 469.29 / 536.47 / 496.95 | 465.95 / 536.04 / 494.15 | 0.5 m |
| Relief (m) | 67.18 | 70.09 | 0.5 m |
| Slope mean / max (degrees) | 2.57 / 7.29 | 2.92 / 9.18 | 0.2 |
| Dominant aspect | SW | SW | exact |
| Nearest stream | 665.1 m, unnamed, minor, non-perennial (Geofabric) | | 5 m |
| Nearest named stream | Burra Creek, 6,318 m | | 20 m |
| Sentinel-2 scenes under 20% cloud | 1,603, from 2017-01-17 | | count may only grow |
| Landsat scenes | 1,807, from 1986-08-15 | | count may only grow |
| Historic aerial films | 1945 (1:34,000) and 1972 (1:90,000) | | exact |

The prototype noted that this point may sit west of the main Burra mine; it is used
here only as a reproducible test point.

![Hillshade of the fixture window from Copernicus GLO-30](img/fixture-hillshade.png)

## 5. Function signatures (task T9)

```python
# src/ama/analysis/terrain.py   pure, no network: takes an elevation window
def terrain_stats(elev: np.ndarray, nodata: float | None, px_m: tuple[float, float]) -> dict: ...

# src/ama/analysis/rasters.py   the only place that opens remote rasters
def read_window(raster_uri: str, lon: float, lat: float, half_m: float) -> tuple[np.ndarray, float | None, tuple[float, float]]: ...

# src/ama/analysis/hydrology.py pure: takes stream geometries already loaded
def nearest_streams(lon: float, lat: float, streams: "StreamIndex", radius_m: float) -> dict: ...

# src/ama/analysis/imagery.py   pure: takes pre-fetched catalogues
def imagery_rows(lon: float, lat: float, catalogues: "Catalogues") -> list[dict]: ...
```

Acceptance tests: unit tests for the pure functions on synthetic arrays (a tilted
plane has a known slope and aspect; a flat array has zero relief); the fixture test
above, marked as a network test and run in a scheduled job, not on every pull request.

## 6. Risks

- Government endpoints sit behind web application firewalls and were slow or refused
  from this environment; prefer bucket COGs and bulk downloads to per-site API calls.
- Copernicus GLO-30 is a surface model: it includes vegetation and buildings, and its
  mean slope differed from DEM-H by 0.35 degrees at the fixture.
- The historic aerial footprint test is approximate (photo centres and scale, not true
  footprints).
- Unverified: the Copernicus and Sentinel licence texts, GitHub job limits.
