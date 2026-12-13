# Cartography / map-art reuse memo (2026-12-13)

**Access.** `curl` to `github.com` and `api.github.com` returned 403; `raw.githubusercontent.com`, `pypi.org`, `registry.npmjs.org`, `gdal.org` worked; repo HTML pages were read through the web-fetch tool. Licences below were read from each repo's LICENSE file; release dates from PyPI/npm registries unless noted.

## A. The two named repos

**GISense/CartoAgent — BORROW-IDEAS.** Paper code (IJGIS 2025, arXiv 2505.09936) plus UT Austin teaching material. MIT (LICENSE read). 17 commits, no releases; code folder `research/` last touched 2 Jun 2025. Code: one 368-line script (`research/map_style_transfer.py`) and three prompt strings (`research/utils/prompt.py`: appreciator, designer, reviewer).
- Input: a reference image and a Mapbox style JSON. Output: restyled PNGs and an agent dialogue log.
- It only edits paint values (colours, opacity) of an existing style; the reviewer returns `Accept` or a revised stylesheet. Geometry is untouched.
- Hard dependencies: OpenAI (GPT-4o) and the **Mapbox Styles and Static Images APIs** (token and username required). Not usable as-is with MapLibre and no key.
- Reusable: the pattern (style separated from data; propose, render, review loop) and the reviewer's two criteria, "informative" and "visually appealing". There is no numeric rubric, legend or symbol logic, or skill definition in the repo. Any use would be design-time only, rendering with MapLibre locally and committing the reviewed style JSON.

**claudaff/generative-ai-mapmaking — SKIP.** Paper code (ACM, doi 10.1145/3748636.3764154): ControlNet on Stable Diffusion 1.5, trained to turn colour-coded vector rasters into 512 px map tiles in Swisstopo, Siegfried and Old National styles, with a Gradio web app. 52 commits, 5 stars.
- **No LICENSE file** (five filenames probed, all 404), so no reuse rights.
- Output is diffusion raster imagery: non-deterministic across hardware, GPU-bound, labels are masked because the model invents text. This conflicts with the reproducibility and "no LLM in geometry" constraints.

## B. Topic pages

Both pages show 20 repos by stars, mostly noise (`topics/map` leads with Redis clients). Relevant ones listed there (bertin is stale, skip; three awesome-lists are indexes only):

| Repo | Licence | Latest | Use here |
|---|---|---|---|
| gboeing/osmnx | MIT | 2.2.0, 2026-11-18 | Fetch OSM roads/tracks for print-map context layers |
| geopandas/contextily | BSD-3 | 1.7.1, 2026-07-10 | Basemap tiles under matplotlib; drafts only, tile fetches are not reproducible |
| chrieke/prettymapp | MIT | 0.7.0, 2026-07-08 | MIT alternative to prettymaps for OSM poster styling; ideas for flat fills |
| domlysz/BlenderGIS | **GPL-3** | topic page: Dec 2025 | Avoid in code; fine as a separate manual tool for shaded relief |

Adjacent and verified:

| Repo | Licence | Latest | Use here |
|---|---|---|---|
| maplibre/maputnik | MIT | v3.1.0, 6 Jul (year not shown) | Design-time style editor; commit the JSON |
| @maplibre/maplibre-gl-style-spec | ISC | 27.3.0, 2026-12-13 | `gl-style-validate` in CI for both styles |
| protomaps/basemaps | BSD-3, tiles ODbL | 5.7.2, 2026-03-10 | Style generator with colour themes; `--area` builds a regional PMTiles |
| protomaps/PMTiles | BSD-3 | js 4.5.0, 2026-08-10; py 3.8.2, 2026-12-11 | Single-file tiles on static hosting, range requests |
| hyperknot/openfreemap | MIT, data ODbL | not shown | Hosted OpenMapTiles-schema tiles, no key, no limits stated; third-party runtime dependency |
| versatiles-org/versatiles-style | MIT | 9.1.3, 2026-11-25 | Alternative style generator (Shortbread schema) |
| onthegomap/maplibre-contour | BSD-3 | 0.2.0, 2026-11-22 | Contour lines in the browser from raster-DEM tiles |
| felt/tippecanoe | BSD-2 | 2.79.0, 24 Jul (year not shown) | Vector MBTiles/PMTiles export; C++ build |
| ppinard/matplotlib-scalebar | BSD-2 | 0.9.0, 2025-01-17 | Scale bar |
| adjustText | MIT | 1.4.0, 2026-06-08 | Label de-collision in matplotlib |
| cmcrameri | MIT | 2.0.2, 2026-12-01 | Crameri ramps |
| abey79/vpype, vsketch | MIT (vsketch docs CC BY-NC-SA) | 1.15.0 and 1.2.0, Aug 2025 | SVG line optimisation and pen layers |
| three | MIT | 0.187.0, 2026-10-30 | 3D scene |
| geotiff.js | MIT | 3.0.5, 2026-03-11 | Read COG windows in the browser for a three.js height mesh |
| pikepdf | **MPL-2.0** | 10.18.4, 2026-12-05 | Inject the geospatial viewport into a PDF |
| gpxpy | Apache-2.0 | 1.6.2, 2023-11 | GPX export |

Flagged: **marceloprates/prettymaps is AGPL-3** in the repo (PyPI metadata says MIT; trust the repo). **PyMuPDF is AGPL/commercial.** **simplekml is LGPL-3+** and last released 2021; write KML through OGR or as plain XML instead.

## C. Recommended short stack

1. **Web basemap, no key.** A regional Protomaps PMTiles extract hosted beside the app under the same subpath, read with `pmtiles` 4.x. Generate two style JSONs (light, dark) from `@protomaps/basemaps` at design time, recolour to house tokens, validate with the style-spec validator, commit. Maputnik for hand edits. Self-host glyph PBFs; Inter and JetBrains Mono glyph sets must be generated (font-maker, not verified). OpenFreeMap is the fallback if hosting the extract is too heavy.
2. **Hillshade and contours.** Web: one raster-DEM (Terrarium) PMTiles built in the pipeline from the DEM; MapLibre's native `hillshade` layer plus `maplibre-contour` for lines. Print: precompute with `gdaldem hillshade` and `gdal_contour` so the output is byte-stable.
3. **Print PDF.** Two vector-preserving routes:
   - *Preferred:* matplotlib PDF backend (vectors stay vectors, hillshade embedded as an image, hatch patterns, embedded Inter via `pdf.fonttype 42`), `matplotlib-scalebar`, own grid; then pikepdf adds a `/VP` viewport with a `/Measure` `/GEO` dictionary (WKT, GPTS, LPTS, BBox) per ISO 32000. Fix `SOURCE_DATE_EPOCH` and metadata for determinism. This post-processing step is my design, not tested here.
   - *Alternative:* GDAL's PDF driver is not raster-only. The docs confirm `COMPOSITION_FILE` (GDAL 3.0+) builds a PDF from XML with `Vector`, `VectorLabel`, `Raster`, a layer tree and a `Georeferencing` element, default encoding ISO32000, and no PDF library needed for writing. Weaker typography and legend control; needs the `gdal` CLI or bindings, not rasterio.
4. **Prospectivity ramp.** `cmcrameri` **batlow** (or matplotlib's built-in `cividis`): perceptually ordered, colour-vision-deficiency safe, lightness monotonic so it survives greyscale. Bin to 5 classes, commit the hex list as tokens shared by web and print.
5. **Plotter aesthetic.** Plain matplotlib/SVG with a fixed pen-width set and the five pen hues; vpype for line merging/sorting and per-pen layers if real SVG plots are wanted.

**Avoid:** Mapbox GL JS v2+ and Mapbox APIs (proprietary, token); MapTiler/Stadia hosted styles (keys); prettymaps and PyMuPDF (AGPL); BlenderGIS/rayshader in the pipeline (GPL); diffusion or LLM output in any shipped artefact; Planetiler/Java builds unless a custom tile schema is truly needed.

## D. Design-time review checklist

Neither repo defines agent skills. CartoAgent's reviewer prompt has two broad criteria; the list below extends them with standard practice.

1. Visual hierarchy: thematic layer reads first, basemap recedes.
2. Figure-ground: site and prospect symbols separate from hillshade at arm's length.
3. Colour semantics: water, hazard and exclusion colours intuitive and never reused for another class.
4. Legend completeness: every symbol, hatch and ramp class on the map is in the legend, and nothing extra.
5. Scale bar, north arrow, grid labels with CRS and datum stated.
6. Label legibility: minimum 6 pt in print, halo or knockout over relief, no collisions or clipped labels.
7. Colour-vision check: simulate deuteranopia and protanopia; classes stay distinguishable.
8. Greyscale print check: ramp order and hatches survive a mono print.
9. Line weights: at least 0.1 mm in print; contour index lines distinct from intermediates.
10. Light/dark parity: same layers, same order, contrast ratio met in both.
11. Sources, licence attributions (OSM ODbL, DEM), date and data version printed.
12. Margins, bleed and page size correct for A3 and A4; georeferencing reads back within tolerance.

## E. Not verified

- Latest top-level commit dates of both named repos (the fetch reported 13 Dec 2025 for both; treat as uncertain).
- Years of the tippecanoe and Maputnik releases; OpenFreeMap release date.
- Protomaps custom-flavour API details; Inter glyph generation; MapLibre hillshade options — from prior knowledge, not re-read.
- That pip rasterio/GDAL wheels include the PDF driver; whether GDAL's `<PDF>` composition element preserves vectors.
- The pikepdf viewport route end to end, including reading back in QGIS, Avenza or Acrobat.
