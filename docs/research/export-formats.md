# "Send to..." export formats — research memo (2026-12-13)

**[V]** doc read today; **[S]** search snippet of the official page only (host blocked); **[U]** unverified (memory/community).
Blocked (HTTP 403): `support.garmin.com`, `help.gaiagps.com`, `support.onxmaps.com`, `support.avenzamaps.com`.

## 1. What each app imports

| App | Vector | Raster / overlay | Styling, limits, mechanism |
|---|---|---|---|
| **Gaia GPS** | GPX, KML, KMZ, GeoJSON (FeatureCollection, .json/.geojson), FIT [S] | MBTiles + GeoTIFF import, Premium only [S]; TMS URL as custom source [S] | KMZ photos dropped; older article says 15 MB cap [S]. Account required. No public API [U]. help.gaiagps.com/hc/en-us/articles/360052763513, /360024366293, /115003639088 |
| **Garmin handhelds** | GPX waypoints/routes/tracks, GPX geocaches, GPI, FIT; "files from Garmin Explore" [V, GPSMAP 67 manual] | Custom Maps KMZ. Limits **not readable from Garmin** (FAQ blocked): ~1 MP per JPEG tile (1024x1024), <3 MB, 100 tiles per device (500 on newer Montana/Oregon/GPSMAP 64+), non-progressive JPEG, WGS84 [U, consistent community sources] | GPSMAP 67 file-type list has **no KMZ** [V] — custom maps are model-dependent. USB copy to `Garmin/GPX`, `Garmin/CustomMaps` [U]. www8.garmin.com/manuals/webhelp/GUID-5724F4C0-7557-4C51-BF07-54A567FA4600/EN-US/GUID-7A0A0748-A379-4FE5-9D3A-277C4B406A1E.html |
| **BaseCamp** | .gpx .fit .gdb .tcx .loc [V] | Garmin Custom Map .kml/.kmz [V] | Desktop, no account. …/webhelp/basecamppc/EN-US/GUID-43E0D8E9-E720-4895-827E-530751793EF3.html |
| **Garmin Explore (web)** | GPX, KML, KMZ + Connect courses [V] | None; KMZ map images not imported [U, forum] | Account. …/webhelp/explorewebsiteInd/EN-US/GUID-5F906255-6086-4CD6-9D8F-A038C01C2FB9.html |
| **Garmin Connect / watches** | GPX, FIT, TCX [U, forum] | None | Account. Courses API needs partner approval [U]. |
| **Avenza Maps** | KML/GPX layers; shapefile is Pro [V pricing, partly] | Geospatial PDF, TerraGo GeoPDF, GeoTIFF, JPG+world+prj zip [S]. PDFs are rasterised on import [S] | **Free = 0 custom imports since ~Mar 2026 [U, third-party]; Plus = 20, Pro = unlimited [V]**. Only documented size figure: 10 000 px per side / 250 MB (Map Store guideline, not user import) [S]. store.avenza.com/pages/pricing |
| **OsmAnd** | GPX, KML, KMZ (converted to GPX) [V]; GeoJSON not listed [V] | `.sqlitedb` tiles [V]; tile URL template; GeoTIFF heightmaps only [V]; MBTiles not mentioned [V] | Deep link `https://osmand.net/add-tile-source?name=&min_zoom=&max_zoom=&url_template=` [V]. osmand.net/docs/user/personal/import-export/, /docs/user/map/raster-maps/, /docs/technical/osmand-file-formats/osmand-sqlite/ |
| **Locus Map** | GPX ("all valid tags"), KML, KMZ, TCX; GeoJSON import only [V] | MBTiles, SQLiteDB (RMaps), TAR, GEMF, Orux [V]; overlays are **Premium** [V] | Import from file manager, cloud, URL [V]. docs.locusmap.app/doku.php?id=manual:user_guide:tracks:import, …:maps_external, …:maps_tools:overlays |
| **Organic Maps** | KML, KMZ, KMB, GPX, GeoJSON [V] | None [U] | Open-with/share sheet; free, no account [V]. Polygons unstated. organicmaps.app/faq/bookmarks/how-to-import/ |
| **CalTopo** | GPX, KML, GeoJSON (.json; keeps folders/styles) [V]; KMZ described, not confirmed [V] | Custom source Tile/TMS/WMS, **Pro+** [V]; map-sheet image import Pro+ [S]; WMS not offline [U] | Styles kept where equivalents exist [V]. training.caltopo.com/all_users/import-export/import, /base-layers/custom-source |
| **onX** | Web map: GPX, KML; app: GPX only [V blog]. KMZ unsupported [S] | None | **4 MB** per import [V]; <3 000 markups, Premium/Elite to import [S]; colours/notes lost via web map [V]. onxmaps.com/hunt/blog/back-up-your-data-using-web-map-export-and-import-function |
| **Google Earth web/mobile** | KML, KMZ, GeoJSON, shapefile zip, CSV; **GPX must be converted** [V] | GroundOverlay undocumented [V]; Pro desktop takes KMZ overlays [U] and GPX/LOC drag-drop [V] | 10 000 features / 250 000 vertices per import, else read-only data layer; custom icons and balloon templates dropped in data layers [V]. developers.google.com/maps/documentation/earth/import-data, /import-kml |
| **QField / QGIS** | GeoPackage, GeoJSON, KML/KMZ, GPX, shapefile, FlatGeobuf [V] | GeoTIFF, **Geospatial PDF**, JP2, PNG, WebP, VRT; MBTiles; COG+JPEG recommended [V] | Import dataset(s)/folder/zip [V]. docs.qfield.org/how-to/advanced-how-tos/standalone-datasets/, /reference/data-format/ |

GPX 1.1 is accepted everywhere except Google Earth web. Polygons do not survive GPX; ship them as KML and GeoJSON. Keep descriptions plain text plus one URL; HTML is reliable only in Google Earth [U].

## 2. Python libraries (PyPI JSON API, read today)

| Package | Latest | Released | Licence | Note |
|---|---|---|---|---|
| gpxpy | 1.6.2 | 2023-11-29 | Apache-2.0 | pure Python |
| simplekml | 1.3.6 | 2021-09-16 | LGPL-3+ | sdist only, dormant; has GroundOverlay `latlonbox`, `draworder`, `icon.href` [V] |
| fastkml | 1.4.0 | 2025-11-04 | LGPL | needs pygeoif |
| GDAL (bindings) | 3.13.4 | 2026-12-11 | MIT | sdist only, needs system libgdal |
| pyogrio / fiona | 0.13.0 / 1.10.1 | 2026-06-26 / 2024-09-16 | MIT / BSD-3 | wheels ~34 / ~25 MB, bundle GDAL |
| rasterio | 1.5.2 | 2026-09-30 | BSD-3 | wheel ~39 MB, bundles GDAL 3.12.2 |
| rio-mbtiles | 1.6.0 | 2021-07-28 | MIT | **pins shapely ~=1.7 — unusable** |
| mbutil / pymbtiles | 0.3.0 / 0.5.0 | 2017 / 2019 | ? / ISC | dead |
| reportlab | 5.1.3 | 2026-12-01 | BSD | — |
| PyMuPDF | 2.2 | 2026-11-25 | **AGPL**/commercial | avoid |
| pypdf | 7.3.1 | 2026-12-08 | BSD-3 | for PDF inspection |
| xmlschema / lxml | 4.3.2 / 6.2.1 | 2026 | MIT / BSD-3 | XSD validation |

Tested here in a clean venv (no system GDAL):

- rasterio's wheel wrote **PDF, MBTiles, KMLSUPEROVERLAY, COG and GTiff**. The PDF contained `/VP`, `/Measure`, `/GPTS` (ISO 32000 georeferencing). GDAL docs: PDF write needs no backend; ISO32000 is the only encoding since 3.11 [V, gdal.org/en/stable/drivers/raster/pdf.html].
- The wheel **cannot read** PDF back (no poppler/pdfium).
- KMLSUPEROVERLAY output is a NetworkLink/Region pyramid, **not** a flat Garmin Custom Map.

No maintained PyPI package writes Garmin Custom Maps (`tf198/gdal2custommap` is Python 2 era) or OsmAnd sqlitedb; hand-write both.

**Recommended set: `gpxpy` + `rasterio` + Pillow + stdlib (`json`, `zipfile`, `sqlite3`, `xml.etree`).**

- GPX: gpxpy. GeoJSON: stdlib.
- KML/KMZ: hand-written ElementTree templates; simplekml (dormant, LGPL) as fallback.
- Garmin Custom Map KMZ: rasterio warp to EPSG:4326, cut to ≤1024x1024 baseline JPEGs, flat `GroundOverlay` + `LatLonBox` + `drawOrder`, cap at 100 tiles, zip.
- MBTiles: rasterio `driver="MBTiles"` plus overviews, or mercantile + sqlite3. OsmAnd sqlitedb: sqlite3 (`tiles(x,y,z,image)`, `info`; spec [V]).
- GeoTIFF/COG: rasterio.
- GeoPDF: rasterio `driver="PDF"`.

**Is GDAL unavoidable for GeoPDF?** In practice yes, but only as the copy bundled inside the rasterio wheel; the `GDAL` PyPI bindings and a system install are not needed. reportlab plus a hand-built `/VP /Measure` dictionary is feasible but unproven against Avenza. Add pyogrio only for GeoPackage/shapefile output.

## 3. Contract tests without the apps

| Output | Automated check |
|---|---|
| GPX | `xmllint --schema gpx.xsd` (topografix GPX 1.1 XSD, vendored) or `xmlschema`; gpxpy re-parse; counts and bounds equal source |
| KML/KMZ | OGC KML 2.2 XSD (vendored); zip has `doc.kml` at root; every `href` resolves inside the zip |
| Garmin KMZ | each JPEG ≤1024x1024, ≤1 MP, <3 MB, baseline (Pillow `info["progressive"]` absent); ≤100 overlays; no NetworkLink/Region; LatLonBox tiles the source bounds without gaps |
| GeoJSON | RFC 7946: FeatureCollection, lon/lat order, right-hand rule, `json.loads` |
| MBTiles | sqlite: `metadata(name,value)` has `name`,`format`,`bounds`,`minzoom`,`maxzoom`; `tiles` columns; TMS row flip; blob magic matches `format` (spec 1.3 [V]). OsmAnd sqlitedb: `info` + `tiles(x,y,z,image)` |
| GeoTIFF/COG | rasterio reopen: CRS, transform, overviews |
| GeoPDF | pypdf: page has `/VP` → `/Measure` `/Subtype /GEO`, `/GPTS` corners within tolerance of source bounds. Optional CI job with system `gdalinfo`/`ogrinfo` for true read-back |

**Must stay manual** (one fixture bundle per release): Gaia (KML styles, MBTiles); a real Garmin handheld (tile count, draw order, model support); Avenza (georeferencing accepted, position correct); onX web import; Google Earth web rendering; OsmAnd deep link.

## 4. Presets

| Preset | Bundle | Respect | Needs |
|---|---|---|---|
| **Generic (GPX + KMZ)** — enough for Organic Maps, Garmin Explore, BaseCamp, CalTopo, Google Earth, QGIS/QField, and vectors in Gaia/Locus/OsmAnd | `site.gpx` (wpt + trk/rte), `site.kmz` (points, lines, polygons, styles), `site.geojson` | plain-text `<desc>`; polygons only in KML/GeoJSON | nothing |
| **Garmin** | GPX (also as Connect course for watches) + `*-custommap.kmz` on handhelds | ≤1024x1024 baseline JPEG, <3 MB, ≤100 tiles total, split into several KMZ | model with Custom Maps; limits [U] |
| **Avenza** | GeoTIFF (preferred) + GeoPDF | ≤10 000 px per side, <250 MB; one map per AOI | **paid Plus/Pro** |
| **Gaia** | Generic + `.mbtiles` | files <15 MB [S] | account; Premium for MBTiles |
| **OsmAnd** | Generic GPX + `.sqlitedb` (or add-tile-source link if tiles are hosted) | Web Mercator, 256 px | none |
| **Locus** | Generic + `.mbtiles` | — | Premium for overlay use |
| **onX** | GPX only, chunked | <4 MB, <3 000 markups; no polygons, no raster | Premium/Elite |
| **Google Earth** | Generic KMZ + ground overlay | <10 000 features, <250 000 vertices | none for local KML |
| **QGIS / QField** | Generic + COG or MBTiles | — | none |

No preset needs an API key or partnership. Push-to-account flows would (Garmin Connect Courses API; Gaia/onX/CalTopo have no documented open API [U]).

Open items: read the blocked Garmin, Gaia, onX and Avenza help pages in a browser to confirm the [S]/[U] limits, especially Avenza's free tier.
