# Prospecting module

**Status:** design only. Product direction is [prospecting/VISION.md](prospecting/VISION.md);
mockups are in [prospecting/mockups/](prospecting/mockups/index.html). This module
replaces the earlier `drksci/latlng` project, whose critical review is
[research/latlng-review.md](research/latlng-review.md).

## 1. What was learned from latlng

The review found that latlng's alluvial-gold model was never implemented: the scores
and zones on its maps came from a vision-model call, its hydrology was a coarse
64-by-64 grid with two georeferencing errors, its four parameter sets disagree with
each other, and none of its thresholds was validated.

| From latlng | Here |
|---|---|
| The eight-factor checklist for alluvial gold | Kept as the list of candidate components; only those with real data are scored |
| Provenance chain (source, version, asset), evidence item and geometry kept apart, position-method and confidence vocabularies | Kept as ideas; ids become content hashes, no wall-clock stamps |
| Source registry with a recorded reason when a source is disabled | Already in AMA's catalogue; add `disabled_reason` |
| A3 map layout | Kept as the starting point for the field sheet |
| Thresholds, weights and citations | Dropped. Every parameter starts as a hypothesis with no citation until one is read |
| Scores and zones from a language model; generated mapping code run with `exec` | Dropped. No model output reaches a score or a geometry |
| Hydrology and lode-geometry code | Rewritten (sections 3 and 7) |
| Pipeline driver, web frontend, 3D scene | Dropped; CocoIndex, the `/dossier-ama` app and SPEC-3D replace them |

No code is copied. latlng stays as a read-only reference (DECISIONS D17).

## 2. Principles

1. **Deterministic geoscience scores; nothing else does.** Language models may extract
   text from documents and write narrative, always labelled, never scored.
2. **Every score opens into its parts**: per-component contribution, inputs with source
   and licence, parameters with their status.
3. **Parameters are hypotheses until tested.** Each has a `status` of `hypothesis`,
   `cited` or `validated`. The interface says which.
4. **Known finds are evidence, not inputs.** Alluvial workings and occurrences are
   never used to compute the score, so they can test it.
5. **Confidence and access are separate from the score** and shown beside it.
6. Same ports as the rest of AMA: sources through the catalogue, bytes through the
   storage port, work as CocoIndex components memoised on input versions.

## 3. Hydrology engine

The unit of analysis is the **reach**: a stretch of stream between confluences, split
so that no reach is longer than `max_reach_m`. Reaches, not grid cells, because gold
moves along channels and a 1 km cell mixes ridge and valley.

For an area of interest plus the catchments that drain into it:

1. Read the elevation window (SPEC-ANALYSIS section 1; hydrologically enforced where
   the country has it).
2. Fill or breach pits, resolve flats, compute flow direction and accumulation.
3. Extract channels above an accumulation threshold; build the network; assign
   Strahler order; cut into reaches.
4. For each reach: length, gradient, upstream area, order, the reach it flows into,
   and its catchment polygon.
5. Height above nearest drainage for valley cells, giving valley-bottom width and
   terrace candidates.

The library is chosen in task P1 by reading current documentation and testing on
synthetic surfaces; no library is assumed here. Acceptance tests use surfaces with
known answers: a tilted plane (one flow direction, no channels converge), a V-shaped
valley (one trunk), two valleys joining (order 1 + 1 gives 2), a closed pit (filled,
flow continues), a flat (resolved without loops). A 30 m model cannot resolve small
terraces or narrow gullies; every product records the model and resolution it used.

Outputs, as GeoParquet through the storage port:
`reaches` (`reach_id, geometry LineString, length_m, gradient, upstream_area_m2,
strahler, to_reach_id, dem, dem_version`) and `catchments` (`reach_id, geometry`).
`reach_id` is a hash of the model version and the reach's outlet cell.

## 4. Scoring model: alluvial gold v0

Parameters live in `catalog/models/alluvial_gold_v0.yaml`. Each entry has `value`,
`unit`, `low`, `high`, `status` and `citation` (empty until a source has actually been
read). The values below name the parameters; they are not given numbers in this spec
because none has been justified yet. Choosing starting values, with reasons, is part of
task P2.

**Gate.** A reach with no known lode gold source in its upstream catchment scores 0 and
is labelled "no known source upstream".

**Scored components**, each a function into 0 to 1:

| Component | Meaning | Inputs (all already planned in AMA) | Parameters |
|---|---|---|---|
| `supply` | Gold delivered from upstream lode sources | AMA gold sites with gold as a commodity and a lode-type working, inside the reach's upstream catchment; distance along the channel | decay length; saturation constant |
| `trap` | The channel slows here | reach gradient; change in gradient from the reach above; valley-bottom width from height above drainage | gradient band; slope-break ratio; widening ratio |
| `terrace` | Older, higher gravels are preserved beside the channel | share of valley cells in a height band above the channel with low slope | height band; slope limit |

Score = `w_supply·supply + w_trap·trap + w_terrace·terrace`, weights summing to 1,
subject to the gate. The contribution of a component is its weighted value, so the
parts add up to the score exactly and the explanation panel is honest by construction.

**Candidate components, weight 0 until their data is verified and wired:** cover and
regolith thickness; structural focusing near mapped faults; basement magnetics; old
drainage lines. Each needs a source with a confirmed licence and a machine-readable
form first. Double counting found in latlng (gradient twice, faults twice, terraces
twice) is avoided by giving each physical effect one component.

**Not scored, shown as evidence:** recorded alluvial workings and occurrences on or
near the reach; documents that mention the creek.

**Confidence**, a grade from rules, not a number from a model: elevation model
resolution relative to channel size; number of sources upstream and their stated
positional accuracy; whether the catchment is cut by the edge of the data; whether
candidate components are missing. The grade and its reasons are stored with the reach.

**Uncertainty.** Re-score with every `hypothesis` parameter drawn between its `low` and
`high` (fixed seed, fixed draw count) and store the 10th, 50th and 90th percentile of
each reach's rank. A reach whose rank swings widely is shown as uncertain.

## 5. Validation

Scores are not called predictive until this passes.

- **Held out:** recorded alluvial gold workings and occurrences. They are never inputs.
- **Hindcast metric:** rank reaches by score; plot the share of held-out sites that lie
  within a stated distance of the top k% of reach length, for k from 1 to 100. Report
  the share at 10% and 20%.
- **Baselines:** random (k%), and "distance to the nearest lode source" alone. The
  model has to beat both to be called validated.
- **No tuning on the test:** when weights or parameters are tuned, catchments are split
  into blocks; tune on some, report on the others.
- **Report:** `docs/prospecting/validation-<model>.md` with the curve, the counts and
  the limits, regenerated by a command.

Known limit at the fixture: AMA currently holds 536 sites inside the Palmer River area,
474 of them with gold, but only 15 are recorded as alluvial workings. Fifteen points
cannot support a strong claim; the report must say so, and validation should be run
over several goldfields before any wording changes from "hypothesis".

## 6. Access and hazards

**Access verdict** per reach and per target, from polygons, never scored:

| Verdict | When |
|---|---|
| `ALLOWED_WITH_LICENCE` | inside a designated fossicking area or general permission area, and not excluded below |
| `PERMISSION_NEEDED` | inside current tenure or on land where the register says the holder's consent is required |
| `NOT_ALLOWED` | national park or reserve where prospecting is prohibited; recorded heritage place |
| `UNKNOWN` | anything the data cannot decide. This is the default |

Each verdict stores the polygons and sources that produced it. The sources (state
fossicking areas, tenure, parks, heritage registers) are not yet verified; finding
them, with licences, for Queensland is the first step of task P4. Rules differ by
state and change; the interface always says to check with the authority.

**Hazards** come from the features layer (SPEC section 9): recorded shafts and
workings with a keep-clear distance (`hazard_standoff_m`, a stated assumption, not a
safety standard), drawn on the map and written into every export.

## 7. Lode geometry and the tie to 3D

Where a source records strike and dip, the lode plane is projected and intersected
with the terrain surface (not a flat plane) to give an outcrop trace with an
uncertainty band from the stated accuracy of the inputs. The strike convention of each
source is recorded in its mapping, never assumed. These traces are `MEASURED` or
`INFERRED` elements in the SPEC-3D model and feed its L2 and L3 rungs; terraces and
dispersion paths are overlays on the 2D and 3D site views.

## 8. Outputs

Through the storage port, under `ama://prospect/<model>/<area>/`:

| File | Content |
|---|---|
| `reaches.parquet` | geometry, score, rank, rank percentiles, confidence grade, access verdict, gate label |
| `components.parquet` | long form: `reach_id, component, value, weight, contribution, inputs` where `inputs` lists source ids, licences and parameter names |
| `targets.parquet` | the top reaches grouped into named targets with a generated one-line reason built from the component table (a template, not a language model) |
| `overlay.tif` | COG of the score painted on valley-bottom cells, for display and export |
| `manifest.json` | model and parameter file hash, input versions, validation status |
| `sheet.pdf`, `report.pdf` | field map and evidence report for the area (SPEC-EXPORT) |

Every row carries `source_id`s and licences, as everywhere in AMA.

## 9. Interface

A prospectivity layer in the `/dossier-ama` app: the target list and cards, the
"why here" panel, component switches and re-weighting (re-scoring is a weighted sum,
done in the browser from `components.parquet`), the confidence layer, the access and
hazard layers, the upstream trace (click a reach, highlight its catchment and sources),
and "Send to..." (SPEC-EXPORT). "Plain" and "Detailed" modes share the data. The
notice of VISION.md is on every screen, sheet and file.

## 10. Other deposit models and user layers

A model is a YAML file naming registered component functions, their parameters and
weights. Lode gold and other commodities are new files plus any new component
functions; alluvial gold ships first.

**Extension point for field observations.** A later `entity: observation` layer can
hold user-supplied, time-stamped point or hex-cell surveys: `obs_uid, layer_id, t,
geometry, values (JSON), provenance, privacy (private | shared)`. Private layers are
never committed or published; they resolve through the storage port to a location the
user controls. Nothing in the core schema changes to add this. No such integration is
planned or built now.

## 11. Fixture

Palmer River, Queensland: bounding box 143.7, -16.6, 144.4, -15.9, plus whatever
upstream area drains into it. No documented historic mine with public plans was
verified near it, so the 3D fixture stays at Burra (SPEC-3D) and the two fixtures are
separate.

## 12. Tasks

In DELEGATION.md as P1 to P7: hydrology engine (Opus); scoring model and parameters
(lead or Opus); validation harness and report (Opus, reviewed by the lead); access and
hazard layers (Sonnet); interface (Sonnet); field sheet and report (Sonnet); exports
(Sonnet).
