# Terrain / hydrology / imagery spike — sources and prototype

Date: 2026-12-13. Fixture: lon 138.8719, lat -33.7025, 2 km box. "Verified" means fetched in this session.

## 1. Sources

| Source | Access (observed) | Res / coverage | Licence → redistribute derived stats? | Verified |
|---|---|---|---|---|
| GA SRTM 1″ DEM / DEM-S / DEM-H | One national COG each: `https://data.dea.ga.gov.au/projects/elevation/ga_srtm_dem1sv1_0/{dem,dems,demh}1sv1_0.tif` (206 range reads, anonymous; DEM-H 762 MB). Found via DEA STAC `ga_srtm_dem1sv1_0` (1 item) | ~30 m, national | CC-BY-4.0 (STAC `license`) → yes | YES |
| GA WCS | `services.ga.gov.au/gis/services/DEM_SRTM_1Second_Hydro_Enforced_2024/MapServer/WCSServer`, `…/DEM_LiDAR_5m_2025/…` (GetCoverage → GeoTIFF, ~1 s) | 1″ national; 5 m patchy: **all-zero at fixture**, real data at Adelaide | "CC BY 4.0" in capabilities → yes | YES |
| ELVIS | SPA calls `api.elevation.fsdf.org.au/elevation/{downloadables,initiateJob}` (order job). Direct call → 403 CloudFront | LiDAR tiles, point clouds | per-custodian (JS references CC BY-NC for some) | UI only; API unusable from CI |
| Copernicus GLO-30 | `copernicus-dem-30m.s3.amazonaws.com` COG 200/206 anonymous; Element84 + Planetary Computer STAC 200 | 30 m DSM, global 1° tiles | bucket readme: free "under the terms of the Licence" (spacedata.copernicus.eu; licence text not opened) → yes with attribution | YES (access) |
| LiDAR COPC/EPT | No COPC/EPT strings in ELVIS app; OpenTopography catalogue returns 3 AU point-cloud datasets | negligible | — | none found |
| Geofabric (AHGF) V3x | ArcGIS FeatureServer on Digital Atlas: `services-ap1.arcgis.com/ypkPEy1AmwPKGNNv/…/Geofabric_Surface_Hydrology_{Network,Cartography}/FeatureServer` (2000 rec/query); 1.5 GB FGDB download | national | CC BY 4.0, © Commonwealth (BoM) 2022 → yes | YES |
| BoM-hosted Geofabric | `geofabric.bom.gov.au` WFS → 502 via proxy; `*.wsapi.cloud.bom.gov.au` → 403; download page lists FTP only, CC BY 4.0 | national | CC BY 4.0 | NO |
| OSM waterways | `api.openstreetmap.org/api/0.6/map` 200 (4 streams in ~10 km box). `overpass-api.de` reset, `overpass.kumi.systems` 500 | sparse | ODbL (not opened) | partial |
| SA watercourses | data.sa.gov.au lists CC-BY; host `waterconnect.sa.gov.au` → empty reply | SA | CC-BY | NO |
| Sentinel-2 L2A | Element84 STAC 200; `sentinel-cogs` COGs 206 anonymous. DEA `ga_s2{a,b,c}m_ard_3` COGs 206 anonymous | 10 m, 2015→ | Sentinel legal notice (linked, not opened); DEA CC-BY-4.0 → yes | YES |
| Landsat | Element84 `landsat-c2-l2` STAC 200 but assets `s3://usgs-landsat` → **403 anonymous**. DEA `ga_ls{5t,7e,8c,9c}_ard_3` 206 anonymous | 30 m, 1986→ | USGS policy / DEA CC-BY-4.0 → yes | YES |
| GA Historical Aerial Photography | FeatureServer `…/HAP_DAA_DIST_Mar26_gdb/FeatureServer` — 1,195,013 photo centres, 44,748 flight lines; film, dates, scale, scanned flag | national | CC BY 4.0 (item licence) → yes | YES |
| SA | Photo-centres SHP (18.6 MB, CC BY 4.0) on data.sa.gov.au. WMTS `imagemap.geohub.sa.gov.au`: "intended for Location SA subscribers only" | SA | index yes; tiles no | YES |
| NSW | `NSW_Imagery_Dates` / `NSW_Imagery_Theme` polygons with `BlockStartDate`, `Resolution_cm` (current mosaic only); historical-viewer index not found | NSW | © DCS; terms not captured | partial |
| QLD | `spatial-gis.information.qld.gov.au/…/Imagery/ImageryFootprint` — frame centroids + project extents | QLD | © State of Queensland; licence not captured | index exists |
| TAS | `services.thelist.tas.gov.au/…/AerialPhotoViewer/Aerial_Photo_Centres` (FLY_DATE, SCALE) | TAS | LIST Web Services T&Cs (not read) | index exists |
| VIC / WA / NT | VIC WMTS `base.maps.vic.gov.au`: "licensed service… annual license fee". WA public folder: one bushfire service. NT `imagery.ntlis.nt.gov.au` → 502 via proxy | — | tiles no; no index found | VIC closed; WA, NT nothing |
| Mapbox | Product Terms PDF, "Last Updated: October 20, 2026", linked from mapbox.com/legal/product-terms | — | **basemap only** | YES |

Mapbox quotes: §1.9 "Customer shall … (ii) not perform bulk or automated queries, (iii) not scrape or systematically download Licensed Map Content … (v) not export, download, cache or store Licensed Map Content". §1.6 "Customer shall not trace or otherwise derive or extract content, data and/or information from the Service Offerings". §1.5 bars use "to train, operate or improve machine-learning". No rate limits were found documented for any source above.

## 2. Prototype results

Script: `/tmp/claude-0/s/819758459140/scratchpad/terrain/prototype_site.py` (rasterio 1.5.2 / GDAL 3.12.2). Run three times; outputs identical apart from timings. Outputs beside it: `result_fixture-burra.json`, two hillshade PNGs (low contrast: gentle terrain).

| | Copernicus GLO-30 (DSM) | GA DEM-H 1″ |
|---|---|---|
| Pinned input | tile `Copernicus_DSM_COG_10_S34_00_E138_00_DEM` | asset `dem_h` |
| Window | 65×78 px (25.7 × 30.7 m) | same |
| Elevation min / max / mean (m) | 465.95 / 536.04 / 494.15 | 469.29 / 536.47 / 496.95 |
| Relief (m) | 70.09 | 67.18 |
| Slope mean / max (°) | 2.92 / 9.18 | 2.57 / 7.29 |
| Dominant aspect | SW | SW |
| Time | 1.2–1.4 s | 0.7–0.9 s |
| Bytes (GDAL network stats) | 1,359,872 in 2 GETs | 1,048,576 in 10 GETs |

Slope: `np.gradient`, degrees scaled to metres by cos(lat). Aspect: modal 8-way bin where slope > 1°.

Hydrology (Geofabric V3x, distances in EPSG:32754): nearest network stream 665.1 m (HydroID 43409214, unnamed, Minor, Non Perennial, upstream area 5.11 km²); nearest mapped stream 667.5 m (HydroID 41405731). Nearest named: BURRA CREEK, Major, 6,318 m. No Strahler order field exists; `Hierarchy` and upstream area are the proxies. 1.7–2.3 s, 525 kB.

Imagery index (window to 2026-12-01): Sentinel-2 L2A cloud < 20 %: 1,603 items, 673 unique dates, 2017-01-17 → 2026-11-24 (two overlapping MGRS tiles). Landsat C2 L2, all cloud: 1,807 items, 1,377 dates, 1986-08-15 → 2026-11-26 (L5 367, L7 594, L8 614, L9 232). GA HAP frames whose footprint (half a 9-inch frame at film scale — an approximation) reaches the point: SVY28 1945-12-19 1:34,000 (3 frames); CAE/M7 1972-07-01 and CAE/M12 1972-08-05 1:90,000 (5 and 2); all flagged scanned. 3.9–5.1 s, 744 kB.

Whole run: 8.1–9.2 s, ~3.7 MB.

Note: the fixture point is 6.3 km from Burra Creek, so it may sit west of the actual mine — worth checking the coordinates.

## 3. Recommended v1 products

Every table carries `site_id string`, `source string`, `source_version string`, `method string`, `computed_at timestamp`.

- **terrain_stats** (DEM-H primary, GLO-30 as a second row): `dem string`, `box_half_m int32`, `n_px int32`, `nodata_px int32`, `elev_min_m`, `elev_max_m`, `elev_mean_m`, `relief_m`, `slope_mean_deg`, `slope_max_deg float32`, `aspect_dominant string`, `aspect_hist list<int32>[8]`, `lidar_5m_available bool`.
- **hydrology**: `nearest_dist_m float32`, `nearest_hydro_id int64`, `nearest_name string`, `hierarchy string`, `perennial string`, `upstream_area_m2 float64`, `nearest_named_dist_m float32`, `nearest_named_name string`, `search_radius_m int32`.
- **imagery_index** (long form, one row per site × collection or film): `kind string` (s2 / landsat / aerial), `collection_or_film string`, `n_items int32`, `n_dates int32`, `first_date date`, `last_date date`, `cloud_lt int8`, `scale int32`, `scanned bool`, `licence string`.

No hillshades or tiles in git.

## 4. Compute budget (~200k sites)

Measured serial cost: 8.5 s and 3.7 MB per site. Naive: 200,000 × 8.5 s ≈ 472 h and ≈ 740 GB. Batch instead:

- Terrain, DEM-H only: 0.8 s × 200k = 44 h serial; at 16 threads per runner ≈ 2.8 h, one job. Egress ≈ 200k × 1.05 MB = 210 GB worst case. Thread scaling is an assumption, not measured.
- Hydrology: download the 1.5 GB FGDB once per run to runner disk and join locally. Per-site queries would be 2 s × 200k = 111 h.
- Imagery: query STAC once per MGRS tile and Landsat path/row, and bulk-fetch the 1.2 M HAP centres, then join locally — thousands of requests instead of roughly 200k × 14.

Assumed GitHub limits (not checked here): 6 h per job, standard hosted runners.

## 5. Risks and gaps

- Historic aerial: only GA HAP and the SA index have a confirmed open licence. QLD, TAS and NSW indexes exist but their terms were not read; VIC and SA tiles are licensed; WA and NT have nothing verified. Index rows only — never frames.
- The HAP footprint test is approximate.
- 5 m LiDAR is absent at the fixture; expect most remote sites to fall back to 30 m. ELVIS has no CI-usable API and no open COPC/EPT was found.
- GLO-30 is a surface model (0.35° mean-slope difference from DEM-H here).
- Government endpoints sit behind WAFs (GA REST directory, ELVIS API, BoM: 403/502); DEA STAC took 8–42 s per point search. Prefer bucket COGs and bulk downloads over per-site API calls.
- Element84 Landsat assets are not anonymously readable; use DEA ARD if pixels are ever needed.
- Unverified in this session: Copernicus, Sentinel and ODbL licence texts, Planetary Computer asset signing, GitHub limits.
