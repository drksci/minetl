# Water forecast

> **Removed paths.** References to `src/ama` and `docs/SPEC*.md` name AMA files removed in D166; read them at tag `ama-final`.

Status: designed, not built (owner request 2026-12-13; DECISIONS D56). A daily and weekly
answer, per site of interest, to four questions a prospector asks before a trip: is the
creek running, has rain recently washed the ground, is there water to pan with, and is
access likely to be cut. Published by Goldspur as a "conditions" view and as badges on
AMA site cards. **It is not a safety forecast** and says so wherever it appears.

Weather terms were read on 2026-12-13
([research/weather-sources.md](research/weather-sources.md)).

## 1. Weather sources

| Role | Source | Why | Terms |
|---|---|---|---|
| Observed rain (yesterday back to 1889) | **SILO** gridded daily rainfall, Queensland Government, ~5 km, national | open, commercial use allowed, one file per year on public storage, also a point API | CC BY 4.0, © State of Queensland |
| Forecast rain (1 to 7 days) and ensemble spread | **Open-Meteo** forecast and ensemble APIs (ECMWF and other global models) | one request carries many coordinates; no key; answered from here | data CC BY 4.0; **the free API is for non-commercial use**: 10,000 calls a day, 5,000 an hour, 600 a minute; attribution "Weather data by Open-Meteo.com" |
| Fallback for forecast | **ECMWF open data** (0.25°) read directly | CC BY 4.0 with no non-commercial condition | heavier to decode; built only when needed |
| Checking the model against reality | Bureau of Meteorology **Water Data Online** gauges | gauged flow to calibrate and score against | CC BY; service answered from here |
| Not used | bom.gov.au web pages and FTP products | the Bureau's terms forbid scraping, and its free FTP products are not for supply to others | |

All through one weather port (`observed(cells, dates)`, `forecast(cells, days)`), called
only by the scheduled job, under the registry's rules (SPEC-RESOURCES): attribution carried into every output, caching within terms.

**A condition the owner should know.** Open-Meteo's free tier is non-commercial. It fits
today. If Goldspur sells guidebooks or subscriptions, the forecast feed must move to an
Open-Meteo paid plan (price not published on the page read), to self-hosting its
open-source server, or to ECMWF open data directly. The port makes that a configuration
change; the decision is recorded as D56's reversal condition.

Australian regional models are not relied on: Open-Meteo marks the Bureau's ACCESS models
as not updated since 2025-06-26.

## 2. Event-driven, not every site every day

Most days most of the country is dry. The run is a funnel (D53), and only the last stage
costs anything:

| Stage | Does | Cost |
|---|---|---|
| 1 Wet-area footprint | read yesterday's SILO grid (and the last 7 and 30 days from files already held) and the forecast for the **grid cells that contain sites**, not for sites; threshold each cell | one file read; forecast calls for cells only |
| 2 Threshold | a cell is "wet" if observed or forecast rain passes the depth that could start runoff for its soil and cover group (initial abstraction from the curve number, section 3; default 10 mm in 24 h or 25 mm in 7 days, versioned config) | arithmetic |
| 3 Intersect | wet cells against site catchments through a prebuilt index (catchment to cells) | a join |
| 4 Tier | tier 1 always when intersected; lower tiers when intersected and within the day's budget | a filter |
| 5 Model | run the runoff model for the surviving catchments (not per site: sites share catchments) | the only real compute |
| 6 Carry forward | every other site decays its last state by the recession rule, in bulk, with no weather call | arithmetic |

The **wet-area footprint is itself published** each day as a small raster or cell list
("where it rained", "where rain is forecast"), with the list of triggered catchments.

Expected saving, from counts not measurements: 115,906 sites sit in 5,604 quarter-degree
cells (47,574 legacy sites in 2,704). Forecast calls are per cell, so about 5,600 points
a day at most, and at 100 coordinates a request about 56 requests, against a free limit
of 10,000 a day; the naive per-site approach would be 115,906 points. Stage 2 then removes
the dry cells before any model runs; how many that is depends on the season and is the
first thing the job reports (cells, wet cells, catchments triggered, sites updated, model
runs, calls made). Whether 100 coordinates a request is accepted is untested.

## 3. Runoff model

Light, explainable and per catchment; every number has a stated source.

**Reuse, not write** (owner direction; libraries read on 2026-12-13,
[research/hydrology-libraries.md](research/hydrology-libraries.md)):

| Job | Library | Why |
|---|---|---|
| Flow direction, accumulation, basins, slope and flow length on the 30 m DEM | **pyflwdir** (Deltares, MIT, released 2026-11) | maintained, permissive, needs only numba; Geofabric polygons stay the truth and the DEM checks them |
| Scoring against gauges | **HydroErr** (MIT) | NSE, KGE and the usual metrics |
| Calibration, if a store model is adopted | **spotpy** (MIT) | standard optimisers |
| Current wetness cross-check | Bureau **AWRA-L** gridded runoff and soil moisture (5 km, daily) as a live resource | national model output; no forecast, and anonymous access is still to be confirmed |
| Store model, only if the baseline proves too crude | GR4J, through **hydrogr** if its licence checks out | four parameters need gauges, so not the starting point |

No maintained package exists for the curve-number step; it is a few lines and stays our
own. Rejected on licence for an MIT project: pysheds, richdem, hydroeval (GPL); the
Bureau's AWRA modelling code (custom licence). Not useful at this scale: global river
forecasts (GloFAS, also behind Open-Meteo's flood API), which returned zero flow for a
Palmer River creek and do not resolve catchments of tens of square kilometres.

- **Catchment**: the Geofabric catchment containing the site, its upstream area, the
  stream segment nearest the site and its perennial or non-perennial attribute (BoM
  Geofabric; the Digital Atlas mirror answers from here). Slope from the 30 m DEM already
  in SPEC-ANALYSIS.
- **Losses**: SCS curve number from land cover (DEA Land Cover) and a soil group; where no
  soil data is wired in, a default by cover class, flagged as low confidence.
- **Antecedent wetness**: an antecedent precipitation index from the last 30 days of
  observed rain, which shifts the curve number between dry, average and wet conditions.
- **Runoff depth** per day from rain and curve number; **flow likelihood** from runoff
  depth, upstream area and stream permanence.
- **Permanence prior**: how often water has been seen there historically, from DEA Water
  Observations frequency near the stream, and the Geofabric attribute.
- **Recession**: on dry days flow likelihood decays at a rate set by permanence class
  (ephemeral streams drop in days, perennial ones hold).
- **Calibration**: where a gauged catchment exists nearby, the thresholds are checked
  against gauged flow; elsewhere the model runs uncalibrated and says so. No machine
  learning; a language model, if used at all, only words the reasons for tier-1 sites.

## 4. Outputs

Table `site_water_daily` in `drksci/ama-derived`, one row per site per day **only when
something changed** (a triggered run or a state change by decay), plus `site_water_state`
with the current row for every site:

| Column | Meaning |
|---|---|
| `ama_id`, `date`, `catchment_id` | |
| `rain_24h_mm`, `rain_7d_mm`, `rain_30d_mm` | observed |
| `forecast_rain_mm` (list, days 1 to 7), `forecast_spread` | forecast and ensemble spread |
| `runoff_mm`, `flow_likelihood` | modelled |
| `water_present_likelihood` | for panning and sluicing: flow now, or standing water by permanence |
| `wash_index` | recent runoff on erodible ground: fresh exposure for detecting |
| `access_risk` | low, raised, high: forecast rain and runoff upstream of the approach |
| `confidence` | lowered by missing soil data, no gauge, large ensemble spread, coarse grid |
| `reasons` | plain words: "42 mm in the last 3 days on already wet ground; creek is non-perennial; flow likely for 2 to 4 days" |
| `trigger` | `rain_observed`, `rain_forecast`, `decay` |
| `weather_run`, `analysis_id`, `inputs_id` | which weather run and model version (D37) |

Also: `water_weekly` (a weekly summary per site and per district), `wet_footprint_daily`
(the cells), and **every forecast is kept**, so past forecasts can be scored against what
was later observed and gauged. Scores are published with the method.

## 5. Product

- **Goldspur "conditions"**: a map and a list. Where creeks are likely running, where
  ground washed in the last week, where rain is coming; filter by district and commodity;
  each site links to its card.
- **AMA site card**: small badges (running likely, recently washed, dry, access risk)
  with the date and the reasons one tap away.
- **Exports**: an optional layer in the Gaia and Garmin packs (SPEC-EXPORT), stamped with
  the forecast date and a short validity.
- **Caveats, always shown**: creeks rise fast and without local rain; old workings flood
  and collapse; a "low" here is not permission or safety; check land access and
  conditions yourself. Modelled, not measured.

## 6. Schedule and cost

Daily Action after the SILO file updates; weekly summary on Mondays. Tier 1 always when
triggered, lower tiers within a per-run budget. There are no on-demand runs: the site has no public endpoint (D61). Everything
is CPU on the runner; no GPU and no paid inference. The funnel and its counts are in each
run record.

## 7. Acceptance tests

| Test | Proves |
|---|---|
| With a synthetic rain grid wet in one region only, only catchments intersecting it get model runs; all other sites change only by decay | event-driven |
| The same inputs produce the same rows | determinism |
| A dry spell lowers flow likelihood faster on a non-perennial stream than a perennial one | recession rule |
| Every row has reasons, confidence, `weather_run` and `analysis_id`; attribution for both weather sources is present in the outputs' metadata | provenance |
| Forecast requests per run stay under a set fraction of the free daily limit, and the run stops rather than exceed it | limits respected |
| On gauged test catchments, flow-likelihood ranks wet days above dry days better than chance, with the score reported | it has some skill, measured |
