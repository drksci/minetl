# 3D mine-site modelling: research spike (2026-12-13)

Versions/dates are from PyPI/npm on 2026-12-13; licences from repo files/pages. **[U]** = unverified. Blocked hosts are listed at the end.

## A. Geological modelling

| Tool | Version (date), licence | Finding | Verdict |
|---|---|---|---|
| [LoopStructural](https://github.com/Loop3D/LoopStructural) | 1.12.0 (2026-11-18), MIT, ~309 stars | Input is a plain DataFrame (X,Y,Z,val,nx,ny,nz,feature_name), so drillhole intercepts + orientations map directly. FD / piecewise-linear / RBF interpolators, faults, folds. Exports vtk, geoh5, omf, gocad, csv, obj. Deterministic in principle (linear solves); bit-reproducibility across runners **[U]**. | **ADOPT** |
| [GemPy v3](https://github.com/gempy-project/gempy) | 2026.0.3 (2026-06-18), **EUPL-1.2**, ~1.4k stars | Contacts + orientations; PyTorch support listed. Docs site still shows 2024.2 text. Copyleft: fine as a build tool, awkward to vendor. | **TRIAL** |
| [map2loop](https://pypi.org/project/map2loop/) | 3.5.1 (2026-10-20), MIT | Needs geology map polygons; regional context, not site orebodies. Sibling `loopresources` is 0.0.1. | **WATCH** |
| [geoh5py](https://pypi.org/project/geoh5py/) | 0.13.1 (2026-08-21), LGPL-3.0+, py>=3.12 | HDF5 I/O for drillholes/surfaces; interchange only. | **TRIAL** |
| `subsurface` | 2024.2.2 (2024-09-16), Apache-2.0 | Stale for two years. | **AVOID** |
| Implicit neural representations (GeoINR-style) | arXiv: recent INR work is geophysical inversion ([2510.17876](http://arxiv.org/abs/2510.17876v2), [2608.08959](http://arxiv.org/abs/2608.08959v1)) and boundary extraction ([2602.16217](http://arxiv.org/abs/2602.16217v1)) | No packaged, maintained library found on PyPI; training is stochastic, hard to make deterministic in CI. | **WATCH** |

LoopStructural is the one that takes sparse intercepts + orientations, runs headless and is permissively licensed. Keep GemPy as a cross-check on the fixture.

## B. Formats

- **glTF/GLB**: **ADOPT** for delivery only (no CRS, float32; store local origin + CRS in `extras`).
- **GeoParquet**: [1.1.0](https://geoparquet.org/releases/v1.1.0/) allows 3D WKB (codes 1001-1007, `" Z"` suffix in `geometry_types`, six-element bbox, optional `zmin`/`zmax` in bbox columns). Only the seven simple-feature types: **no PolyhedralSurface/TIN**. The spec repo names [2.0.0](https://geoparquet.org/releases/v2.0.0/) as latest (Parquet native geometry types, pending OGC approval; date **[U]**). **ADOPT** 1.1; **WATCH** 2.0.
- **OMF**: PyPI `omf` is still 1.0.1 (2019). [omf-rust](https://github.com/gmggroup/omf-rust) README says file version 2.0-beta.1, "pre-release code", no GitHub releases; omf-python README says 2.0.0a0. `mira-omf` 3.4.0 (2026-07-01) is a maintained fork. **WATCH**.
- **geoh5**: **TRIAL** as an optional export for geoscientists.
- **3D Tiles 1.1**: only needed when a site outgrows one GLB; py3dtiles 12.1.1 (2026-03-20, Apache-2.0). **WATCH**.
- **DXF** (ezdxf 1.4.5, 2026-10-16): **ADOPT** for import and courtesy export. **OBJ**: export only. **LandXML, Surpac .str/.dtm, Datamine .dm, Leapfrog**: import adapters on demand; open readers **[U]**. **AVOID** as canonical.

Canonical committed formats:
1. **Surfaces**: Parquet vertex table (x,y,z float64, projected CRS + AHD) + Parquet face table (i,j,k), with per-element provenance columns; GLB derived.
2. **Solids**: same mesh tables, validated watertight with manifold3d/trimesh before commit; GLB derived.
3. **Workings**: GeoParquet `LineString Z` centrelines, one row per segment, with columns `profile_type`, `width_m`, `height_m`, `status` (DOCUMENTED/MEASURED/INFERRED), `source_doc`, `sigma_xy_m`, `sigma_z_m`. Tubes are swept at build time, never committed.

## C. Point cloud / mesh tooling

| Tool | Version (date) | Verdict |
|---|---|---|
| PDAL (python 3.5.5, 2026-07-31) | Ground filtering, COPC writing; conda-only pain in CI | **ADOPT** |
| laspy 2.7.0 (2026-01-14, BSD-2) | Light LAS/LAZ/COPC reading | **ADOPT** |
| PyVista 0.49.3 / VTK 9.7.2 | Off-screen meshing, contouring, clipping | **ADOPT** |
| trimesh 5.2.5 (2026-12-12, MIT) | glTF export, repair, checks | **ADOPT** |
| manifold3d 4.0.0 (2026-12-09) | Robust booleans; 4.0 is days old, pin the prior line | **TRIAL** |
| Open3D 0.20.0 (2026-09-16, MIT) | Heavy wheel; only if surface reconstruction is needed | **WATCH** |
| pymeshlab (GPL-3), `cgal` wheel (2024-10) | Licence / staleness | **AVOID** |
| COPC | Right format for big clouds in object storage; `copc` npm 0.0.9 (2026-08-10) | **ADOPT** |
| Potree | `potree-core` 2.0.17 (2026-10-26, MIT); main repo activity not confirmed | **WATCH** |

## D. Web viewers (static-hostable)

| Viewer | Version (date), licence | Notes | Verdict |
|---|---|---|---|
| three.js | 0.187.0 (2026-10-30), MIT | Clipping planes, `LineDashedMaterial`, GLTFLoader: exactly the subsurface needs. | **ADOPT** |
| MapLibre GL JS | 6.22.0 (2026-12-10), BSD-3 | Terrain + globe (globe needs >= v5 per third-party tutorial); official three.js custom-layer examples on terrain. Below-ground rendering is not addressed in docs; expect terrain occlusion. | **ADOPT** (2D map + low-spec fallback) |
| 3DTilesRendererJS | 0.5.4 (2026-11-03), Apache-2.0, ~2.6k stars | three.js plugins for quantized-mesh terrain, XYZ/WMTS overlays; ion only needed for ion-hosted assets. | **TRIAL** |
| Giro3D | 3.0.0 (2026-12-09), MIT | three.js-based, projected CRS; 3.0 is four days old, notes not found. | **TRIAL** |
| deck.gl / loaders.gl | 9.4.2 (2026-11-24) / 5.0.9 (2026-12-13), MIT | Good for data overlays; weak for slicing and dashed 3D lines. | **WATCH** |
| CesiumJS | 1.148.1 (2026-12-02), Apache-2.0 | ion optional (`baseLayer: false`, own terrain); forum threads show recurring trouble with underground tiles, translucency, clipping. | **WATCH** |

Recommended: a per-site **three.js scene in a local projected frame** (DEM terrain mesh, imagery textures swapped by a time slider, one GLB per layer, clipping planes, dashed/translucent materials for INFERRED). MapLibre is the national map and the low-spec fallback (2D footprints + pre-rendered section image).

## E. Digitising scanned plans and sections

- **Georeferencing**: GDAL GCPs + `gdalwarp` with GCP files committed to git: **ADOPT**. QGIS georeferencer for humans, export GCPs: **ADOPT**. [Allmaps](https://allmaps.org) (1.0.0-beta.44, MIT) stores GCPs as IIIF Web Annotations and can emit GDAL scripts, but needs a IIIF image server: **TRIAL**. MapWarper: **WATCH** [U].
- **Long sections** need a section-plane definition (two anchors + datum), not a map georeference: custom code.
- **Raster-to-vector**: potrace (GPL; npm port last released 2020), autotrace [U]: usable after thresholding on clean linework: **TRIAL**. Learned vectorisation ([Deep Vectorization of Technical Drawings, ECCV 2020](https://arxiv.org/abs/2003.05471)) is research code; no maintained model for scanned mine plans found: **WATCH**.
- **CriticalMAAS**: the [GitHub org](https://github.com/DARPA-CRITICALMAAS) has ~40 repos. [uncharted-ta1](https://github.com/DARPA-CRITICALMAAS/uncharted-ta1) (MIT, last updated 2025-05-07) does segmentation, point symbols, georeferencing and metadata for *geological maps*; weight location not stated. Several repos archived; activity largely stopped in 2025. Nothing targets mine level plans. **WATCH**.
- **VLMs**: credible for reading title blocks, level names, shaft labels, scale and datum; not for metric geometry. Specific model choice **[U]**. **TRIAL** with human sign-off.
- **Review**: QGIS project per site + GeoParquet round-trip + PR diff images: **ADOPT**.

## F. ML for inferring subsurface geometry

- **Credible (engineering)**: implicit interpolation from drillholes; regolith thickness from logged depths blended with a national prior; detecting shafts, pits and dumps from LiDAR derivatives (single studies report 85-90% on unseen tiles, transfer untested).
- **Research-only**: INR geology models; inferring *geometry* of abandoned workings from InSAR, gravity or ERT. InSAR sees active deformation only, subsidence can lag closure by decades, and reviews flag noise, poor transferability and costly false positives ([MDPI Remote Sensing 18(9):1333](https://www.mdpi.com/2072-4292/18/9/1333/htm)).
- **Verdict**: without a plan or void survey, workings are a labelled hypothesis (collars from surface evidence, depths from recorded figures, drives schematic). Publish as INFERRED with wide uncertainty. **AVOID** presenting ML-inferred voids as geometry.

## G. Where the documents live

| Source | URL | Access | Licence (as verified) | Redistribute? |
|---|---|---|---|---|
| SARIG (SA) | [catalog](https://catalog.sarig.sa.gov.au), [map](https://map.sarig.sa.gov.au), [plans search](https://sarigbasis.pir.sa.gov.au/WebtopEw/ws/plans/sarig1/plan/SearchForm) | Catalogue (CKAN-style [U]); WMS/WFS via map viewer; plans DB is a session-based UI (manual) | Records show CC BY 4.0; some older CC BY 3.0 AU; third-party material may differ | **Yes, per-record check** |
| WAMEX (WA) | [wamex](https://wamex.dmp.wa.gov.au/Wamex) | Manual search; bulk via data centre [U] | Not verified | **Hold** |
| GSQ Open Data Portal / QDEX (QLD) | geoscience.data.qld.gov.au | CKAN API advertised | data.qld.gov.au GSQ records show CC BY 4.0; report-level not verified | **Likely yes** |
| DIGS (NSW) | [search](https://search.geoscience.nsw.gov.au/) | JS app; API [U] | CC BY 4.0 per GA portal statement (secondary) | **Likely yes** |
| GeoVic (VIC), MRT (TAS) | - | Not reachable | Not verified | **Hold** |
| GEMIS (NT) | [gemis](https://geoscience.nt.gov.au/gemis/) | DSpace; OAI endpoint [U] | Only "(c) NT Government" seen | **Hold** |
| GA boreholes | `services.ga.gov.au/gis/boreholes/ows` | WFS, GeoSciML 4.1 | CC BY 4.0 on one record, "not specified" on others | **Likely yes** |
| GADDS geophysics | [portal.ga.gov.au](https://portal.ga.gov.au/) | Portal download | GA default CC BY 4.0 | **Yes** |
| SLGA depth of regolith (rel. 2, ~90 m, COG) | [data.gov.au](https://data.gov.au/data/dataset/d03cf590-07c0-45aa-8f2c-8532c48aa33b) | COG over HTTP | CC BY 4.0 on data.gov.au; another record says "All rights CSIRO 2015" | **Likely yes** |
| Historic aerials, ELVIS LiDAR | - | Not checked | - | **Hold** |

## H. Fixture site: Burra (SA)

Recommend **Burra**. Evidence in SARIG:
- [RB 61/47](https://catalog.sarig.sa.gov.au/document/rb6100047): 1961 Department of Mines investigation: surface mapping of the old open cut, two diamond drillholes, and recorded old workings beneath the cut (about 3,543 ft long; deepest level 85 fathoms, deepest shaft 100 fathoms).
- Envelopes [01311](https://catalog.sarig.sa.gov.au/document/mesac19442), 00736, 00680: drillholes BS1-BS8, DM1, PB20-PB75 around the open cut and Burra South.
- [2019d016402](https://catalog.sarig.sa.gov.au/document/2019d016402): notes the original detailed geology plan is lost; a 1961 redraft stands in.
- Two mining phases (1845-1877 underground then open cut; 1970-1981 modern open cut) give documented, measured *and* inferred elements at one site.

Caveats: CC BY 4.0 was seen on a neighbouring Burra-area record, not on these; the records returned 403, so attached plan images are unconfirmed; a level plan / long section of the 1840s-60s workings was **not** found. Runner-up: **Kapunda** ([Env 00662](https://catalog.sarig.sa.gov.au/document/mesac14397), "10 plans and cross-sections", moved to Env 980). Moonta-Wallaroo hits were exploration drilling sections; nothing surfaced for Blinman.

## I. Inference ladder

| Rung | Inputs | Tools | Nature | National v1 | Fixture v1 |
|---|---|---|---|---|---|
| L0 surface | National DEM; LiDAR where available | rasterio, PDAL, PyVista, trimesh | Engineering | Yes | Yes |
| L1 footprint + features | Imagery, LiDAR derivatives, state mine-feature points | GeoPandas, manual + simple classifiers | Engineering (auto-detection is trial) | Partial (from registers) | Yes |
| L2 regolith | SLGA depth of regolith prior; drillhole logs | LoopStructural or simple kriging | Engineering; 90 m prior is coarse, mark INFERRED | Yes, INFERRED only | Yes, MEASURED where logged |
| L3 orebody | Drillhole collars, surveys, intercepts, orientations | LoopStructural (GemPy cross-check), manifold3d | Engineering; transcribing scanned logs is the cost | No | Yes, if logs can be transcribed |
| L4 workings | Georeferenced plans and sections | GDAL/QGIS, tracing, section-plane code, VLM-assisted labels | Engineering + heavy manual; automation is research | No | Partial: schematic INFERRED from recorded extents; DOCUMENTED only where a plan is traced |

Realistic first release: **L0-L1 nationally with L2 as an explicitly inferred prior; L0-L3 plus a partial L4 for Burra.**

## What I could not verify

- **Blocked (403)**: GitHub REST API and `github.com` via curl (repo pages read via the fetch tool; commit dates mostly not shown); `catalog.sarig.sa.gov.au` record pages; `geoscience.data.qld.gov.au`; `mrt.tas.gov.au`; `earthresources.vic.gov.au` / `resources.vic.gov.au`; `geoscience.gov.au/about/copyright`. `criticalmaas.org` did not connect. Hugging Face API returned no CriticalMAAS models.
- Licences for WAMEX, GeoVic, MRT, GEMIS, and report-level licences for QDEX and DIGS.
- That the cited Burra records carry CC BY 4.0 and include downloadable plan images; existence of a level plan or long section of the early workings; LiDAR coverage at Burra.
- LoopStructural bit-level determinism; GemPy v3 drillhole import and headless behaviour (docs site is stale).
- GeoParquet 2.0.0 release date and tool support; 3D Tiles 1.1 status; OMF 2.0 timeline.
- MapLibre below-terrain rendering behaviour; Giro3D 3.0 and manifold3d 4.0 change notes; Potree repo activity and COPC support.
- Open readers for Surpac/Datamine/Leapfrog formats; MapWarper and autotrace status; any specific document VLM.
