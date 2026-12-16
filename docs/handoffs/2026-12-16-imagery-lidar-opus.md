# Handoff 2026-12-16: LiDAR terrain views and Claude Opus 5.5 for the imagery reading

Owner's ask (2026-12-16, relayed by the lead): "Use opus for the imagery lidar analysis for those" (the 100 selected
sites of `qld-tsv-cooktown`). Branch `imagery-lidar-opus`. Decisions D88 (Opus for this batch) and D89 (terrain
sources). Nothing was run against a real upstream: every elevation host is blocked from the build container, so the
adapters are built against fake servers in tests and the real run is `imagery.yml` on the owner's runner.

## What was built

**Terrain views** (`src/ama/imagery/elevation.py`, `src/ama/imagery/terrain.py`, `catalog/imagery.yaml` `terrain`,
SPEC-IMAGERY section 3a). Per site, on a north-up UTM grid centred on the recorded position:

- `hillshade`: 2,560 m (the chip's footprint) at 5 m, one light from the north-west.
- `hillshade_detail`: the central 640 m, four lights averaged, relief exaggerated twice; only from a LiDAR source.
  From GA's 5 m model it is cut from the same window (no second request); from a 1 m source it is a second read of
  the same provider item.

Both are 256 px greyscale JPEGs beside the chips; the elevation window is a float32 COG in the run artifact.

Sources, tried in order, the first that covers 90 % of the central 640 m wins:

| id | What | Adapter | State |
|---|---|---|---|
| `qld_dem_lidar` | Queensland Elevation DEM time series, 1 m and 0.5 m LiDAR DTMs | `arcgis_image` (`query` for the newest finest LiDAR item at the point, `exportImage` locked to that item) | built, **off**: CC BY-NC 4.0, D85 |
| `ga_lidar_5m` | GA DEM of Australia derived from LiDAR, 5 m (2001 to 2015 surveys) | `ogc_wcs` (WCS 1.0.0 GetCapabilities once, GetCoverage per site, zeros read as no data) | on |
| `ga_dem_h` | GA DEM-H 1 arc-second (SRTM, 2000) | `cog` (rasterio WarpedVRT over range requests) | on, as a fallback marked `lidar: false` and "landform only" |

Records: `data/imagery/<selection>/terrain.jsonl` (provenance as for chips plus dataset, survey period, lidar,
fallback, grid, relief statistics, render settings), `terrain_sites.jsonl` (per site: LiDAR or not, which source,
every source tried and its outcome), `terrain_checks.jsonl` (so a source that had no coverage is not asked again while
the config is unchanged), `terrain_run.json` (counts and requests per source).

**Opus 5.5** (`catalog/imagery/analysis.yaml`, `src/ama/imagery/analysis.py`, `scripts/imagery_analyse.py`). Model
`claude-opus-5-5`, effort `medium` set explicitly, no `thinking` parameter (Opus 5.5 rejects disabling it), structured
output by JSON schema, system prompt with `cache_control`, server-side fallbacks on (`betas:
["server-side-fallback-2026-07-01"]`, `fallbacks: "default"`, through `client.beta.messages.create`; an answer from a
fallback model is recorded with that model and costed per attempt from `usage.iterations`). Prompt
`imagery-terrain-2`: the four images and how shafts, adits, trenches, pits, dumps and tailings show in a hillshade, the
hollow and mound illusion, and that at 30 m shafts, adits and trenches are `not_resolvable`. New answer fields:
`terrain {quality: lidar|coarse|absent, summary}`, features `shafts`, `adits`, `trenches`, `image_quality.terrain`.
Prices and image-token rule from the claude-api skill ($4 / $20 per MTok, cache reads $0.20; ceil(w/28) x ceil(h/28)).
The cap admits a call only if its worst case plus one fallback's worst case at the dearest listed rates fits.

**Workflow** (`imagery.yml`): new input `max_usd` (default `1.00`, checked to be 0.01 to 25), passed as
`AMA_LLM_MAX_USD` and `--max-usd`; a "Capture the terrain views" step after the chips; `dry_run` still defaults true.

**Site page**: the Imagery section shows the terrain view and its detail after the two chips (four across on a wide
screen; `.chips-row` is now a grid), with captions saying which model and whether it is LiDAR; the AI reading gains a
"Ground surface" line and the three new features. `display.load` now requires the reading to match the terrain
previews too, so a redrawn view hides an old reading until it is read again.

## Dry-run estimate (100 sites, synthetic previews, no call)

$4.09 expected, $9.20 at most, plus $0.12 kept back for a fallback. At the default cap of $1.00: 9 sites. A run of all
100: dispatch `imagery.yml` with `analyse` ticked, `dry_run` unticked and `max_usd` 10.

## For the owner

1. **The Queensland 1 m LiDAR service is CC BY-NC 4.0.** It would give far better detail (1 m shafts and adit benches)
   and probably far better coverage of the inland goldfields than GA's 5 m model, which earlier research found absent
   at the SA fixture. D85 keeps non-commercial inputs out unless you decide otherwise; to use it, set `analysis: true`
   and `redistribute: true` on `qld_dem_lidar` in `catalog/imagery.yaml` (the previews would then be published).
2. Run order: dispatch with `analyse` and `dry_run` ticked first; `terrain_run.json` and the summary say how many
   sites got LiDAR. If few did, decide on point 1 before paying for the Opus run.

## Not verified

- No upstream was reached: GA's WCS coverage name (read from GetCapabilities), the GeoTIFF it returns, the ArcGIS
  item fields (`res_value`, `category`, `capturestart`, `captureend`) are from the services' published descriptions and
  the earlier research, tested only against fakes.
- Opus 5.5 structured output, the fallbacks beta and `usage.iterations` are written from the skill's documentation;
  no call was made.
- `tests/test_completeness.py::test_committed_file_is_current` fails on `main` before this change too
  (`docs/SOURCE-COMPLETENESS.md` stale); not touched here.
- The site-synthetic payload fixture on `main` predated #90 (its test failed); regenerating it for the terrain views
  also brought in #90's changes.
