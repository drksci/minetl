# "Send to...": exports to mapping apps and devices

**Status:** design only. What each app accepts, which claims were read in the vendor's
own documentation and which were not, and the library tests are in
[research/export-formats.md](research/export-formats.md). Four vendor help sites
(Garmin, Gaia GPS, onX, Avenza) refused automated requests, so their limits below are
marked unconfirmed until someone reads those pages in a browser.

For a site, an area, a saved set of targets or a trip, AMA produces a bundle that the
person's existing app or device can open. Open file formats only; no partner API, key
or account on AMA's side (DECISIONS D19).

## 1. What goes in a bundle

| Content | Geometry | Notes |
|---|---|---|
| Sites and targets | waypoints | name, status, commodities, the one-line "why here", confidence, access verdict, hazard note, source and licence attribution, the not-advice notice; plain text plus one link, since rich text survives only in some apps |
| Field travel lines | tracks or routes | |
| Areas: area of interest, tenure, fossicking areas, exclusion zones, hazard keep-clear rings | polygons | polygons do not survive GPX, so they go in KML and GeoJSON |
| Overlays: prospectivity, hillshade | raster tiles | historic imagery only where its licence allows redistribution in that form |
| `README.txt` | | what is inside, how to import it, attribution for every source, the notice |

**Licence rule.** A layer is included only if its source has `redistribute: true` and
no condition that forbids the form being exported. Excluded layers are listed in the
README with the reason, as in the mockup. Attribution is written into each file's
metadata and description fields, not only the README.

## 2. Presets

| Preset | Files | Limits to respect | Confirmed? |
|---|---|---|---|
| Generic | `.gpx` (waypoints, tracks), `.kmz` (points, lines, polygons, styles), `.geojson` | plain-text descriptions | GPX accepted by every app surveyed except Google Earth on the web, which takes KML, KMZ and GeoJSON: read in vendor docs for most apps |
| Garmin device | GPX, plus a Custom Map KMZ where the model supports it | each JPEG tile at most 1024 by 1024 pixels and under 3 MB, non-progressive, at most 100 tiles per device; split across files | limits **unconfirmed** (community sources); support is model-dependent (one current manual lists no KMZ) |
| Avenza Maps | GeoTIFF, plus a georeferenced PDF | at most 10,000 pixels per side | needs a paid Avenza plan for custom maps (pricing page read; the free-tier figure is third-party) |
| Gaia GPS | Generic, plus `.mbtiles` | files under about 15 MB | **unconfirmed**; overlays need Gaia Premium |
| OsmAnd | GPX, plus `.sqlitedb` tiles | Web Mercator, 256 pixel tiles | read in OsmAnd docs |
| Locus Map | Generic, plus `.mbtiles` | | read in Locus docs; overlays need Premium |
| onX | GPX only, split into parts | under 4 MB per import; no polygons, no raster | 4 MB read in an onX article; markup count unconfirmed |
| Google Earth | KMZ with a ground overlay | under 10,000 features and 250,000 vertices | read in Google docs |
| QGIS / QField | Generic, plus COG or MBTiles | | read in QField docs |
| Paper | A3 or A4 georeferenced PDF | | |

Most apps need only the generic bundle. Apps covered by it with no preset of their
own: Organic Maps, Garmin Explore, BaseCamp, CalTopo.

## 3. Libraries

`gpxpy` for GPX; the standard library for GeoJSON, KML (templates with `xml.etree`),
zip and SQLite; `rasterio` for GeoTIFF, COG, MBTiles and the georeferenced PDF; Pillow
for tile images. The rasterio wheel was tested in a clean environment and wrote a PDF
with standard georeferencing, MBTiles, COG and GeoTIFF without a system GDAL install.
Two writers have no maintained library and are written here: the Garmin Custom Map KMZ
(flat ground overlays within the tile limits) and the OsmAnd `.sqlitedb`. Rejected:
`rio-mbtiles` (pins an old dependency), `mbutil` and `pymbtiles` (unmaintained),
PyMuPDF (AGPL), `simplekml` (dormant).

## 4. Where exports run

Vector bundles for a site or a handful of targets are built in the browser from data
already loaded. Bundles with raster overlays are built by `python -m ama.export` in an
Actions job, or precomputed per area, and written through the storage port; the
interface shows an estimate of size and tile count before building, from the area and
zoom range.

```python
# src/ama/export/__init__.py
def build_bundle(selection: Selection, preset: str, store: Store) -> list[ObjectInfo]: ...
# one module per writer, each a pure function from features/raster to bytes:
# gpx.py, kml.py, geojson.py, garmin_kmz.py, mbtiles.py, osmand_sqlitedb.py, geotiff.py, geopdf.py
```

## 5. Acceptance tests

Automated, per writer, on the Palmer River fixture selection:

| Output | Check |
|---|---|
| GPX | validates against the GPX 1.1 schema (vendored); re-parses; counts and bounds equal the source |
| KML/KMZ | validates against the KML 2.2 schema; `doc.kml` at the zip root; every link resolves inside the zip |
| Garmin KMZ | every tile within the pixel, size and count limits and not progressive; no network links; tiles cover the source bounds without gaps |
| GeoJSON | a FeatureCollection in longitude, latitude order |
| MBTiles | required metadata rows; tile table columns; row order; image type matches metadata |
| OsmAnd sqlitedb | `info` and `tiles(x, y, z, image)` tables per the OsmAnd specification |
| GeoTIFF / COG | reopens with the right CRS, transform and overviews |
| Georeferenced PDF | the page carries a geographic viewport whose corner coordinates match the source bounds within tolerance |
| Every file | contains the attribution of each included source and the notice |

Manual, once per release, recorded in the pull request by a person: import the fixture
bundle into Gaia GPS, a Garmin handheld and Avenza Maps, and check that positions are
right. These cannot be automated and the limits above cannot be trusted until they are
done.
