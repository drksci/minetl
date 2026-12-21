# North star: a 3D model per site

**Status:** design only. Nothing here is built. The research behind it, with versions,
licences and what could not be verified, is [research/3d-modelling.md](research/3d-modelling.md).

The end state is a per-site 3D wireframe model of four things: the surface, the
regolith, the orebody, and the underground and open-cut workings. It is derived from
original documents where they exist and inferred where they do not, and it never lets
an inferred element pass as a documented one. The golden-record sites and the terrain
and imagery products (SPEC-ANALYSIS.md) are the steps towards it.

## 1. Provenance comes first

Every 3D element carries:

| Column | Values |
|---|---|
| `derivation` | `DOCUMENTED` (digitised from a source document), `MEASURED` (LiDAR, survey, drillhole), `INFERRED` (modelled or estimated) |
| `inputs` | source ids and document references the element was made from |
| `method`, `method_version` | what produced it |
| `uncertainty_m` | positional uncertainty, or null with `uncertainty_note` |
| `author` | a person, or the model and version |
| `review_status` | `UNREVIEWED`, `REVIEWED`, `REJECTED` |
| `source_id`, `licence` | as on every row in this dataset |

The viewer draws documented and measured geometry solid and inferred geometry dashed,
with opacity following confidence, and a legend that is always visible.

Inferred workings near abandoned sites are a safety matter. The site view carries this
notice whenever any inferred element is shown: "Dashed geometry is an estimate, not a
survey. Old workings can be anywhere near a mine, including where nothing is drawn.
Never use this model to decide where it is safe to walk, dig, drill or build."

## 2. The inference ladder

> **Proposed addition (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 11.16 places
> this model in the pipeline as a modelling product downstream of the enrichment streams (D137): what each
> rung consumes, which rungs are deterministic geometry from published values, storage in
> `drksci/minetl-derived`, and the Irvinebank set as the acceptance of the procedural rungs beside Burra. It
> adds one product to the ladder, a **paleo-surface and eroded extent** (D138), always inferred and
> published with its uncertainty. Nothing below is changed by it.


Cheapest first; a site climbs only as far as its inputs allow.

| Rung | Adds | Inputs | Tools | Nature | First release |
|---|---|---|---|---|---|
| L0 | surface | national DEM; LiDAR where it exists | rasterio, PDAL, PyVista, trimesh | engineering | all sites |
| L1 | disturbance footprint and visible features (shafts, adits, pits, dumps) | feature registers (SPEC section 9), imagery, LiDAR derivatives | GeoPandas, simple classifiers | engineering; automatic detection is a trial | from registers where they exist |
| L2 | regolith base and thickness | national depth-of-regolith grid as a prior; drillhole logs | LoopStructural or kriging | engineering; the national grid is coarse, so `INFERRED` | prior only, flagged inferred |
| L3 | orebody surfaces | drillhole collars, surveys, intercepts, orientations | LoopStructural; GemPy as a cross-check | engineering; transcribing scanned logs is the cost | fixture site only |
| L4 | workings | georeferenced plans and sections; recorded depths and extents | GDAL ground control points, manual tracing, section-plane code | heavy manual work; automation is research | fixture site, partial |

What is research, not engineering: detecting workings automatically from imagery;
inferring voids from InSAR, gravity or resistivity; vectorising scanned plans without a
person. Vision-language models are suitable for reading labels on plans, not for
geometry. Anything from these is published only as an `INFERRED` hypothesis.

**Feature detection from imagery (L1).** The `geoai` package (MIT, a wrapper over
PyTorch, torchgeo and transformers; reviewed in [research/geoai-l7.md](research/geoai-l7.md))
is adopted for one optional, isolated job only: proposing disturbance footprints from
imagery. It has no pretrained model for mine features; its one mining example is a
zero-shot text-prompted segmentation of "open pit mine" with no accuracy figures, and
shafts, adits or hillshade features would need labelled training data that does not
exist yet. So: it never becomes a core dependency (PyTorch alone is over 500 MB); it
runs as its own job, small models on a CPU runner, anything larger on a GPU job
elsewhere; only permissively licensed weights are used (the gated, custom-licensed
families are excluded); and every output is `INFERRED`, with the model hash, prompt and
threshold recorded, and is checked against the feature registers before it is shown.
For change through time on Sentinel-2 or Landsat, plain index differencing comes first.
It is not a tool for digitising scanned plans.

Tool choices, from the memo: LoopStructural (MIT) for implicit modelling; GemPy v3 as a
cross-check only (EUPL copyleft); PDAL, laspy, PyVista and trimesh for point clouds and
meshes; three.js for the per-site scene, with MapLibre as the national map and the
low-specification fallback.

## 3. Data model and storage

Per site, a small set of versioned assets, addressed through the storage port:

| Asset | Format | Where |
|---|---|---|
| `model/<ama_id>/manifest.json` | levels reached, input versions, asset list with sha256 | git |
| `elements.parquet` | one row per element with the provenance columns above; workings as GeoParquet `LineString Z` centrelines plus a cross-section profile | git |
| `surfaces.parquet`, `solids.parquet` | mesh tables (vertices, faces) for regolith base and orebody | git while small |
| `*.glb` | delivery meshes generated from the tables | object storage or release assets |
| terrain tiles, point clouds | COG, COPC | never in git; read from the publisher or a bucket |

Parquet tables are the committed truth and GLB is derived, because Parquet diffs,
dedups and carries provenance and GLB does not. Builds are reproducible: a CocoIndex
component per site, memoised on the site id and the versions of its inputs.

**Coordinates.** Models are stored in a local metric frame per site: the UTM zone of
the site (EPSG recorded in the manifest), heights in the national vertical datum
(AHD in Australia), with the origin recorded so the viewer can place it on the map.
Local mine grids are the classic failure: a plan's grid is tied to the national grid
only through ground control points, which are committed as data
(`model/<ama_id>/gcps/<document>.csv`: pixel x, pixel y, easting, northing, source of
the control point, residual) and reviewed by a person. A plan with fewer than four
control points, or a residual above its stated tolerance, cannot produce `DOCUMENTED`
geometry.

## 4. Documents

Documents live with their publishers and are linked, or held in object storage where
the licence allows; none are committed to git. The extraction pipeline is: locate the
document; record its licence; georeference with control points; trace the geometry by
hand (assisted, never unattended); convert to elements; review. Every step leaves a
file a reviewer can open. A review queue is a table of elements with
`review_status = UNREVIEWED`.

Only documents under an open licence are digitised. SARIG (South Australia) records
indicate CC BY 4.0, to be confirmed per record. The licences of WAMEX, QDEX, DIGS,
GeoVic, MRT and GEMIS report collections were not verified; until they are, their
documents are cited and linked, not copied or redistributed.

## 5. Fixture site

**Burra, South Australia.** Two mining phases (underground then open cut in 1845 to
1877, a modern open cut in 1970 to 1981) give documented, measured and inferred
elements at one site. SARIG holds a 1961 investigation recording the extent and depth
of the old workings, and drillhole envelopes around the open cut. Caveats, all from the
research memo: the record pages could not be opened from this environment, so attached
plan images and their licence are unconfirmed, and no level plan of the early workings
was found. Runner-up: Kapunda, which lists ten plans and cross-sections.

Target for the first release: L0 and L1 for every site that has the inputs; L2 as an
inferred prior; L0 to L3 and a partial, clearly experimental L4 for Burra.

## 6. Viewer

A 3D site view, static-hostable: terrain with the imagery time slider; layers for
regolith, orebody and workings that can be switched; section and slice planes; solid
versus dashed styling by derivation; download of GLB and DXF where the licences of the
inputs allow. Low-specification fallback: the 2D map with footprints and a static
section image.

## 7. Open points

- Whether the Burra documents carry an open licence and usable plan images.
- Budget for transcription and tracing, which is person time, not compute.
- Legal review of the safety notice wording before any inferred working is published.
