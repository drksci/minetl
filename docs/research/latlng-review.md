# latlng ("deglat") critical review

Repo `/home/user/latlng` @ `9dd62b0`, read-only. Tests were read, not run.

## 1. What it does vs the docs

Real flow (`src/latlng/pipeline/nodes.py`): bbox -> WMS/WMTS PNGs -> composite -> Terrarium DEM -> coarse hydrology, contours, lode projection -> **LLM vision call returns the prospectivity zones** -> Leaflet / deck.gl / matplotlib export.

- **Working** (network-dependent): composite, contours, A3 PDF/SVG/PNG export, deck.gl scene, Hamilton DAG + SSE, adapters.
- **Partial**: hydrology (toy, section 3).
- **Not implemented**: the 8-component alluvial model. No code reads `fixtures/prospectability-thresholds.json` or `designs/*.json`; "Strahler" appears nowhere in `src/`. `docs/implementation/prospectability-layer-builder.md` imports `d8_flow_direction`, `flow_accumulation`, `stream_order`, which do not exist.
- **Stub**: recipe `prospectivity-score` (`layers.py:166-203`) is `min(1, 0.35 + 0.12*n_source + 0.08*n_geology + 0.08*n_stream + 0.10*n_docs)` on one bbox polygon. Sibling builders hardcode values (`"aspect": "north-east"`); recipe artifacts are placeholder strings.
- **Blocked**: EGGS, magnetics, regolith as data (WMS pictures only); SRTM (403).
- Overclaims: `docs/capabilities.md` marks flow routing implemented; PRD/technical design describe Postgres/PostGIS + TypeScript, the code is Python + SQLite JSON blobs.

## 2. Alluvial-gold model (paper only; four inconsistent parameter sets)

Unit: "1km grid cell (or per Strahler-order drainage segment)" (`designs/...md:16`), undecided. Weighted linear sum of [0,1] components; x100 (design) or clamped [0,1] (fixture).

| # | Design JSON (`designs/alluvial-gold-prospectability.json`) | w | Fixture / `docs/research/...thresholds.md:525-600` | w |
|---|---|---|---|---|
| 1 Upstream source | `exp(-d_km/L)`; L = 20 quartz reef (x1.0), 10 disseminated (x0.6), 15 IOCG (x0.4); flow-path distance; 50 km; x source/catchment area | 0.25 | `exp(-0.2*d_km)`; power-law -1.2; optimum 5-25 km; max 50 km; efficiency granitic 0.75, mafic 0.55, sedimentary 0.40 | 0.15 |
| 2 Gradient / power | `0.6*exp(-(S%-2.5)^2/1.0^2) + 0.3*power + 0.1*curv`; power 25-150 W/m2; Q = 1e-5*A_m2^0.78; curvature > 0.05; 1 km window | 0.20 | <0.5% -> 0; 0.5-1.5 -> 0.6; 1.5-4.0 -> 1.0; >=4.5 -> `max(0, 1-(S-4.5)/4)`; **4.0-4.5% undefined** | 0.20 |
| 3 Terrace | height 3-10 m -> 0.4; 10-30 -> 0.7; 30-80 -> 0.6; >80 -> 0.1; slope < 2.0%, curvature < -0.02; min relief 8 m | 0.15 | 0.7 if terrace else 0.4 | 0.10 |
| 4 Regolith | `exp(-(d-100)^2/40^2)`; x0.5 if <15 or >250 m; null -> 100 m | 0.12 | <10 m -> 0.3; 10-50 -> 0.9; >=50 -> 0.4 (**contradicts design optimum 50-150 m**) | 0.12 |
| 5 Fault-stream | `0.5*exp(-d_m/500) + 0.3*angle + 0.2*displacement`; cutoff 1000 m; 70-90 deg -> 1.0, 45-70 -> 0.7, else 0.3; displacement 200-500 m -> 1.0 | 0.12 | `max(0, 1-d/5000)*(0.5+0.5*abs(cos(angle)))`; rewards **parallel** faults, comment says perpendicular | 0.12 |
| 6 Aeromagnetic | `0.4*amplitude + 0.35*Gabor(5-20 km) + 0.25*analytic signal`; +/-200 nT; 100 nT/km | 0.10 | basement <200 m -> 0.9; 200-800 -> 0.7; else 0.3 | 0.10 |
| 7 Paleodrainage | `0.5*wind_gap + 0.3*misfit + 0.2*flow_anomaly`; 500 m; 30 / 15 deg | 0.10 | `0.5 + 0.5*alignment` | 0.10 |
| 8 Stream order | `0.6*order + 0.2*confluence + 0.2*channel dist`; orders 3-5 -> 1.0, 2 or 6 -> 0.5; confluence 300 m; channel 50-200 m | 0.02 | `[0, 0.3, 0.7, 0.9, 1.0, 0.8, 0.6]`; order 1 = 100+ cells (~90 ha) | 0.11 |

- **Design JSON weights sum to 1.06.** Design MD has C7 = 0.04 (1.00); fixture 1.00.
- Fixture bands: 0.8 high, 0.6 medium-high, 0.4 medium; fieldwork >= 0.6.
- Fourth set (`research/...synthesis.md`): n = 2.0, lambda = 0.015 /km, limit 10-15 km.
- **Unvalidated: everything.** Design MD tags every parameter "awaiting ... validation". The synthesis lists components 2, 3, 4, 6, 7 as "Awaiting agent completion", yet the fixture rates them MEDIUM. Fixture `next_steps` still says "Validate against known Au deposit locations (n=50+)". Citations are agent-generated and look unreliable (e.g. "Geoscience Australia (2015) GSWA Placer Deposit Synthesis"). Double counting: gradient in C2 + C8, faults C5 + C6, terraces C3 + C7.

## 3. Hydrology (`src/latlng/analysis/hydrology.py`, pure-Python lists)

- **DEM**: AWS Terrarium, nominal z=14 ("~8.5 m/px"). `tiles.py:259-265` drops one zoom when >8 tiles wide; `:283-289` LANCZOS-resizes to <=2048 px. By my arithmetic Palmer gets z13 then a resize. **Lanczos on RGB-packed elevation corrupts heights.** Then block-averaged to `target_grid=64` (`:140-168`): ~1 km cells.
- **Georeferencing bug**: the stitched canvas covers whole tiles, is never cropped to the bbox, but `_cell_center` (`:253-257`) maps it linearly onto the bbox; Mercator rows treated as linear latitude.
- **Routing**: D8 steepest descent (`:171-203`). No pit fill/breach, no flat handling, no nodata mask (failed tile = -32768 m). Accumulation by elevation sort (`:206-223`) is correct.
- **Streams**: `min_accumulation=14.0` cells; "segments" are downstream traces from the top-10 accumulation cells (`:281-337`), overlapping trunk tails, not a network.
- **Strahler**: not found. **Outlets** (`:340-368`): any pit with accumulation >= 14; no catchment polygons.
- "Alluvial corridors" (`:428-479`): bounding boxes of the first six traces padded 2%, labelled `paleo_reconstructed`.

## 4. Lode geometry (`src/latlng/analysis/lode_geometry.py`)

`updip = depth/tan(dip)`; up-dip azimuth = strike - 90 (assumes right-hand rule; comment at `:68` contradicts; source convention unchecked). Strike trace fixed +/-2000 m. **Flat earth**: `elevation_m` unused, no DEM intersection. Paleo outcrop = a further `regolith_depth/tan(dip)` up-dip with constant 30 m (`:120`), conflating regolith thickness with eroded thickness. `transport_start` equals the paleo outcrop; no transport routing exists. `if not (strike and dip)` (`:138`) drops strike = 0.

## 5. Provenance, evidence, recipes

- **Edge** (`provenance.py:61-73`): `id, from_type, from_id, to_type, to_id, relationship, timestamp, llm_reasoning, confidence, metadata`. Types: source, source_version, source_asset, document, document_chunk, evidence_item, evidence_geometry, recipe_run, layer_run, artifact. Relationships: extracted_from, produced_by, used_by, anchors, resolves, merges, generated_from, normalized_by.
- **Evidence** (`models.py`): `EvidenceItem{id, kind, label, source_id, overall_confidence, metadata}`; separate `EvidenceGeometry{evidence_item_id, geometry, confidence}` + `position_method`.
- **Recipe**: `{slug, version, required_sources, required_kinds, layer_steps[{builder, params}], artifact_outputs}` -> RecipeRun -> LayerRun; builders return `{geojson, llm_readable, confidence, provenance_edges}`.
- **Good**: source -> version -> asset chain; item/geometry split; position-method and decomposed-confidence vocabularies (PRD 695-758); versioned recipes with per-step runs.
- **Weak**: `uuid4` ids and wall-clock stamps; code emits relationships the validator rejects; three edge schemas; magic confidences; no input hashes.

## 6. LLM use

- `analysis/interpret.py`: vision prompt, default `claude-opus-4-8`, `gpt-4o` fallback. **Returns the zone polygons and 0-1 scores** shown on map, PDF, 3D and GeoJSON. No bbox check; cache key ignores model and prompt.
- `schema/analysis.py`, `ontology.py`, `mapping.py`: profile sources, build an ontology, **generate Python `transform()`** run via `exec` (`schema/executor.py:32`); output becomes evidence items, including strike/dip.
- So LLM output determines both scores and geometry; deterministic hydrology only feeds the prompt.

## 7. Data sources (`fixtures/sources.json`, 22)

- GA EarthResource WFS `services.ga.gov.au/gis/earthresource/wfs` (4 type names): CC-BY-4.0.
- GA WCS SRTM 1-second, "regolith depth" (URL is `Weathering_Intensity`), ASTER: **no licence recorded**.
- WA Minedex, VIC shafts/minsite, TAS ArcGIS, NT GEMIS zip, QDEX CKAN x3: CC-BY-4.0.
- Disabled: GA hydrolines WFS (404), GA faults WFS (400), SA tenements (TLS), QLD minocc CKAN (403), WA tenements (404), NSW minocc (DNS), Trove (key).
- WMS/WMTS in `tiles.py:23-137` (GA geology, hydro, magnetics, EGGS, DEA, ESRI, OpenTopoMap, Terrarium): **no licence recorded**.
- Gaps: no working vector faults, hydrolines or QLD occurrences; no Geofabric.

## 8. Verdict

| Component | Verdict | Reason |
|---|---|---|
| 8-component framing | KEEP idea | Sound checklist; make it per-reach |
| Thresholds, weights, citations | DROP | Conflicting, unvalidated |
| `prospectivity-score`, layer stubs | DROP | Evidence counting |
| `hydrology.py` | REWRITE | Real DEM, pit filling, Strahler, catchments |
| `lode_geometry.py` | REWRITE | Keep trig; add DEM intersection, uncertainty |
| Paleo corridor, `field_travel.py` | DROP | Toys |
| Provenance / evidence / recipe model | KEEP idea | Port with content-hash ids |
| Confidence + position-method vocabularies | KEEP | Reusable |
| Source registry (`fetch_disabled_reason`) | KEEP idea | Add licence, checksum |
| Adapters | REWRITE | Keep endpoint knowledge; fix TLS |
| LLM zones; LLM mapping + `exec` | DROP | LLM in scoring; unsafe |
| Pipeline driver (Hamilton) | DROP | CocoIndex replaces it |
| PDF map renderer (`analysis/export.py`) | KEEP idea | Decent A3 layout; needs vector inputs |
| 3D scene, web frontend (React/deck.gl) | DROP | Coupled to FastAPI facets |

## 9. Code quality

- **Tests**: 206 functions, 25 files; render 32, server 29, provenance 22; science thin (hydrology 2, field travel 1). No CI test job (deploy only).
- **Deps**: fastapi, `httpx2`, uvicorn, anthropic, openai, pillow, playwright, matplotlib, sf-hamilton, pytest (runtime). Extra `geo`: geopandas, shapely, rasterio, xarray, rioxarray, pyogrio.
- **Unsafe**: TLS verification silently disabled on failure (`tiles.py:641-650`, `wfs.py:186-190`, `arcgis.py:125-128`, `ckan.py:297-300`); `exec` of LLM code; 7-day URL cache makes runs time-dependent.

## 10. Palmer River fixture

`fixtures/palmer-river/` holds **one file**, `aoi.json` (108 bytes), bbox `[143.7,-16.6,144.4,-15.9]`. No data bundled. Three Palmer bboxes coexist: that one (also `models.py:165`), `[143.75,-16.55,144.35,-16.0]` (`recipes.py:245`), `[144.0,-16.4,144.6,-15.8]` (`pipeline/nodes.py:29`, snapshot manifest). Only other data: `tests/fixtures/map_snapshots/palmer-river-goldfield/` (2.8 MB, two PNGs). No ground truth.
