# Memo: opengeos/geoai and antvis/L7 for the mine-site atlas

Date: 2026-12-13. Sources: raw.githubusercontent.com, PyPI JSON, npm registry, unpkg, Hugging Face model API, l7.antv.vision, web-fetched repo pages, Context7. Blocked: `github.com` via curl and `api.github.com` (both 403). [U] = unverified.

## 1. opengeos/geoai (PyPI `geoai-py`)

**What it is.** A high-level convenience layer over PyTorch, torchgeo, transformers, timm and segmentation-models-pytorch, with about 50 modules.

- Tasks (README, docs nav): semantic and instance segmentation, object detection, classification, change detection (torchange with SAM, ChangeStar, embedding differencing), SAM/SAM3/CLIPSeg text prompts, foundation backbones (DINOv3, Prithvi), training-chip generation, tiled GeoTIFF inference with uncertainty maps, mask vectorising, COG/GeoParquet writers, ONNX export, STAC download, CLI, QGIS plugin.
- Version: 0.44.2, released 2026-11-30; 93 releases since 2023-08; six releases since July 2026. Repo page: 3.5k stars, 511 forks, 2 open issues, 715 commits. JOSS paper (2026). Pre-1.0, one named author.
- Requires Python >= 3.12. Hard dependencies (not extras) include torch >= 2.10, torchgeo, transformers, timm, spacy, leafmap, jupyter-server-proxy. The default Linux x86_64 torch wheel alone is 539 MB (PyPI, torch 2.15.0); total environment size not measured [U].
- Licence: code MIT. Weights vary per model (Hugging Face tags): the maintainer's own models (`giswqs/geoai`: buildings, cars, ships, solar, water, wetland, parking) MIT; CLIPSeg, SAM v1, Prithvi-EO-2.0, moondream2 Apache-2.0; DINOv3 sat493m and SAM3 are "other" (Meta custom licences) and gated behind manual approval; moondream3-preview "other".
- GPU: device auto-selects CUDA > MPS > CPU, with a `GEOAI_DEVICE` override. The mining notebook says CLIPSeg runs on CPU but GPU is "substantially faster". No per-tile timing or cost found.
- Determinism: training functions set torch/numpy/random seeds and `cudnn.deterministic=True`; k-fold is seeded. Bit-identical inference across torch versions or runner CPUs is not promised [U].
- Accuracy evidence: none found. The evidence is notebooks and screenshots, not benchmarks.

**Judgement.**

- (a) Mine features. There is no pretrained mine-feature model. The one mining example (`mining_footprint_mapping`) is zero-shot CLIPSeg with the prompt "open pit mine" on 0.6 m NAIP over Bingham Canyon, a very large pit, with no accuracy figure. Plausible for large pits, tailings and broad disturbance. For shafts, adits and small waste dumps, and for LiDAR hillshade (out of distribution for RGB models), labelled data and fine-tuning are required. geoai's chip generation, spatial splits and tiled inference help; the labels are the real cost.
- (b) Change detection. The documented path is bi-temporal high-resolution imagery (NAIP) with SAM ViT-H. Sentinel-2 appears for water and embedding differencing; Landsat only as a download source. At 10 to 30 m, an index differencing pass (NDVI/BSI) in rasterio is simpler, deterministic and explainable, and should be tried first.
- (c) Scanned mine plans: not its job. No scan georeferencing, line-work or text extraction.
- (d) Pipeline fit. Too heavy for the core pipeline. Small models (CLIPSeg, a U-Net exported to ONNX) can run per site on a CPU runner, and the result memoises cleanly if the key includes model hash, package version, prompt and threshold. SAM ViT-H change detection, any training, and DINOv3/Prithvi backbones need a GPU runner or an external job that writes COG/GeoParquet back through the storage port.
- (e) Licence. MIT code is compatible. Outputs under CC BY are fine with MIT/Apache weights; avoid DINOv3 and SAM3 weights until their terms are read [U]. Imagery terms are a separate constraint.

**Verdict: ADOPT FOR A SPECIFIC JOB** — an optional, isolated "inferred footprints" job, not a core dependency.

What changes: a separate optional environment and workflow (never in the default install); a per-site component producing candidate disturbance/pit polygons, with status INFERRED, model id and hash, prompt, threshold and score stored on every row and shown as such in the app; a small hand-labelled validation set before anything is published; weights pinned by hash.

## 2. antvis/L7 (`@antv/l7`)

**What it is.** AntV's (Ant Group) WebGL geospatial visualisation engine, MIT. Mid-rewrite.

- 2.x (`latest` = 2.29.1, 2026-07-13): Scene plus chained Layer API on its own renderer; point, line, arc, polygon, heatmap (classic, grid, hexagon), cluster, raster, image and tile layers. Basemap adapters in `@antv/l7-maps`: GaodeMap (key), Mapbox (token), Maplibre (no token), and a bare `Map` with no basemap. `@antv/l7-maps` depends on maplibre-gl ^3.5.2 and mapbox-gl ^1.2.1, both old majors. UMD `dist/l7.js` is 1.47 MB, 346 kB gzip (measured); npm unpacked 1.48 MB.
- 3.0 (`alpha` = 3.0.0-alpha.2, 2026-12-11; the repo's displayed branch is now `v3`): rewritten on luma.gl 10 / WebGL 2, with supercluster and apache-arrow. Declarative `map.addLayer({type})`. Adds COG, terrain, glTF model, LAS/LAZ point cloud and MVT layers. Basemaps: none, Cartesian `simple`, globe, MapLibre (passed in by the caller), Mapbox (token), AMap (key), Tianditu (token). UMD `l7.min.js` is 1.04 MB, 291 kB gzip (measured). The ESM entry has bare imports (luma.gl, math.gl, apache-arrow), so no-build ESM needs an import map or esm.sh; the UMD file works from a script tag. npm unpacked 3.5 MB.
- Docs: the 3.0 site (l7.antv.vision) is English-first; I read only the quick start. The 2.x `master` README is Chinese, with an English variant that mentions only Mapbox.
- Maintenance: 4.1k stars, 96 open issues, 5,520 commits; no stable release since July 2026 while 3.0 alphas ship days apart.

**Comparison with the current stack** (MapLibre GL JS 6.22.0 ESM measured at 305 kB gzip plus a 150 kB worker; deck.gl 9.4.2 standalone 580 kB gzip; three.js not measured [U]).

- 120k clustered points: MapLibre does this natively from GeoJSON or vector tiles; L7 3 uses the same supercluster library, so no gain.
- Prospectivity line/heat layer: MapLibre heatmap and line layers suffice; L7 adds grid and hexagon aggregation, which deck.gl also offers if ever needed.
- 3D terrain and wireframes: L7 3 has terrain, model and point-cloud layers, but they are alpha, and a local-coordinate per-site wireframe is more directly done in three.js.
- Bundle weight: L7 is additive. With a MapLibre basemap it adds about 290 kB gzip on top of MapLibre; it does not replace it.
- Basemap independence: achievable in both.
- Junior developers: MapLibre and three.js have far more English tutorials and answers; L7 3's API is days old and will change.

**Verdict: WATCH** (3.0); reject 2.x for new work. Revisit when 3.0 is stable, if its COG/terrain/point-cloud layers could replace deck.gl. Nothing changes in the project now.

## Not verified

- Full geoai install size; CPU inference timing; cross-machine bit-reproducibility.
- Terms of the DINOv3, SAM3 and moondream3 licences (only the "other"/gated tags were read).
- geoai accuracy on any mining feature; whether CLIPSeg works on hillshade.
- Last-commit dates and contributor counts for both repos.
- Whether L7 2.x UMD bundles its basemap libraries; L7 3 behaviour under a Worker subpath; L7 3 performance at 120k points; three.js bundle size.
