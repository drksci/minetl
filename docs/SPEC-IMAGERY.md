# Imagery capture: historical and current, with provenance

Status: first slice built 2026-12-16 (owner request 2026-12-13, DECISIONS D44; slice asked for 2026-12-16): the
selection of section 3's "scale-out by interest" for one window (`catalog/imagery/selections/`, `ama.imagery.select`),
the port and the `stac_cog` adapter, and capture of the `current` and `earliest` chips (`ama.imagery.capture`,
`.github/workflows/imagery.yml`). Differences from the text below, until the Hub store is built: the provenance rows
are JSON lines in `data/imagery/<selection>/chips.jsonl` and the candidate scenes in `scenes.jsonl` (not Parquet in
`ama-rasters`); the COGs are a run artifact; previews are 256-pixel JPEGs committed beside the rows; the port's `read`
takes a centre and a size (the chip's definition) and the bounds are recorded from the result; a 2,560 m Landsat chip
is 85 pixels. Second part (same day): an AI reading of each site's two previews and record facts
(`scripts/imagery_analyse.py`, `catalog/imagery/analysis.yaml`; an inferred value kept in `analysis.jsonl`) and an
Imagery section on the site page (`ama.imagery.display`; chips served from `<assets>/imagery/`). See
`docs/handoffs/2026-12-16-imagery.md`. Third part (same day, owner: "Use opus for the imagery lidar analysis for
those"): terrain views from LiDAR-derived elevation (section 3a, `ama.imagery.terrain`, D89), sent with the chips to
Claude Opus 5.5 (D88) and shown in the Imagery section; see `docs/handoffs/2026-12-16-imagery-lidar-opus.md`. Until now the
analysis spec kept only an *index* of what imagery exists for a site. This adds the
pixels: for each site, a dated series of image chips from the earliest open satellite
record to the present, plus historical aerial photographs where they can be had, saved
to the Hugging Face datasets (SPEC-HF.md) with enough provenance to cite and re-fetch
every one. Source facts are from [research/terrain-imagery.md](research/terrain-imagery.md).

## 1. Sources

| Source | Record | Resolution | Access (tested earlier) | Licence | Use |
|---|---|---|---|---|---|
| Digital Earth Australia Landsat 5, 7, 8, 9 analysis-ready data | 1986 to now | 30 m | STAC search; COGs readable anonymously | CC BY 4.0 | the historical series |
| Digital Earth Australia Sentinel-2 analysis-ready data | 2015 to now | 10 m | STAC search; COGs readable anonymously | CC BY 4.0 | recent series and "current" |
| Geoscience Australia Historical Aerial Photography | film era, national: 1,195,013 photo centres with a scanned flag | varies by scale | feature service for the index; **download of scans not yet tested** | CC BY 4.0 on the index item; **scan licence to confirm** | pre-satellite history |
| Element84 Earth Search Sentinel-2 | 2015 to now, global | 10 m | STAC; COGs anonymous | Copernicus terms (linked, not yet read) | other countries |
| State aerial imagery (SA, VIC tiles licensed; QLD, NSW, TAS terms unread; WA, NT nothing verified) | | | | closed or unknown | **index rows only**, until a licence is read and allows it; then through the restricted route |
| Mapbox satellite | | | | storage and derivation forbidden (D39) | **never** |
| Geoscience Australia DEM of Australia derived from LiDAR, 5 m | surveys 2001 to 2015, mostly coasts, river basins and towns | 5 m | OGC WCS 1.0.0 GetCoverage (`services.ga.gov.au`); not yet tested from a runner | CC BY 4.0 | terrain views (3a) |
| Geoscience Australia DEM-H, 1 arc-second | SRTM, February 2000, national | about 30 m | one cloud-optimised GeoTIFF on `data.dea.ga.gov.au` | CC BY 4.0 | terrain fallback, landform only |
| Queensland Elevation DEM time series (LiDAR DTMs) | surveys by year, much of Queensland | 1 m and 0.5 m | ArcGIS ImageServer `exportImage` (`spatial-img.information.qld.gov.au`) | CC BY-NC 4.0 | **on** (owner, 2026-12-17, D89); attribution and non-commercial use only |

Element84's Landsat assets are not anonymously readable; Australian Landsat comes from
Digital Earth Australia.

## 2. The port

One protocol, one adapter per kind of source, registered like the fetchers of SPEC
section 4. The catalogue file `catalog/imagery.yaml` lists sources with the same licence
fields as `catalog/sources/*.yaml`, so the licence gate of SPEC-HF section 7 applies
unchanged.

```python
class Scene:            # one acquisition as the provider describes it
    source_id: str; collection: str; item_id: str; item_href: str
    acquired_at: datetime; platform: str; instrument: str; gsd_m: float
    cloud_cover: float | None; bounds: tuple[float, float, float, float]
    assets: dict[str, str]          # band name -> href
    properties_hash: str            # hash of the provider's item document

class ImagerySource(Protocol):
    id: str
    def search(self, bounds, start: date, end: date) -> Iterable[Scene]: ...
    def read(self, scene: Scene, bounds, bands: list[str]) -> bytes: ...   # a COG clipped to bounds
```

| Adapter kind | Covers | Built on |
|---|---|---|
| `stac_cog` | any STAC API whose assets are COGs: both Digital Earth Australia collections, Earth Search | `pystac-client` for search, `rasterio` windowed reads over HTTP range requests |
| `aerial_frames` | an index of photo centres plus a per-frame download | plain HTTPS; one implementation for Geoscience Australia first |
| `tile_mosaic` | a licensed XYZ or WMTS mosaic, when a licence allows capture | later; nothing qualifies today |

`pystac-client` and `rasterio` go in an optional dependency group `imagery`, used only
by this job, so the core pipeline keeps its small install. Both APIs are to be checked
against current documentation by the task that builds this, not assumed.

Searching is done **once per satellite tile or path/row and joined to sites locally**,
never once per site: the Digital Earth Australia endpoint took 8 to 42 seconds a search.

## 3. What is captured

A **chip** is a square clip centred on the site in the scene's own projection: 2,560 m
on a side (256 pixels at 10 m; 86 at 30 m), all reflectance bands the collection offers
plus its cloud mask, written as a small COG.

Selection, per site and collection, recorded in a `selection` column so it can be audited:

| Selection | Rule |
|---|---|
| `annual_best` | for each calendar year, the scene with the least cloud **over the chip** (from the mask, not the scene-wide figure), ties broken by the date nearest mid dry season |
| `current` | the most recent scene with under 10 % cloud over the chip; replaced when a newer one qualifies, the old one kept as that year's candidate |
| `earliest` | the first usable scene in the record, whatever its year |
| `pinned` | a scene a person chose (before and after an event, a rehabilitation date) through `catalog/pins/imagery.yaml` |

Every candidate scene, chosen or not, is a row in `imagery_scenes`, so the choice can be
re-run with a different rule without searching again.

**Aerial photographs** are whole frames, not chips: tens of megabytes each, not
georeferenced beyond a centre point and a scale. They are stored as files with an index
row carrying film, frame, run, date, scale and centre; georeferencing them is a later,
separate product marked `INFERRED`.

**Scale-out is by interest tier**, because the full cross-product is large. Arithmetic
from untested size assumptions (about 300 KB a Sentinel-2 chip, 60 KB a Landsat chip):
one site's full record is roughly 40 Landsat years and 10 Sentinel-2 years, about 5 MB.
All 116,000 sites would be about 600 GB; the 2,760 sites in interest tiers 1 and 2 about
15 GB. So: fixtures first, then tiers 1 and 2 in full, then `current` and `earliest` only
for every legacy site, and the full series for any site on request. The first task
measures real sizes and times and corrects these numbers.

## 3a. Terrain views

Shafts, adits, trenches, dumps and pits are often hidden under trees in a satellite image but plain in the ground
surface. So each selected site also gets **terrain views** drawn from an elevation model (`ama.imagery.terrain`,
`ama.imagery.elevation`, `catalog/imagery.yaml` `terrain`, D89):

| View | Square | Drawn as | When |
|---|---|---|---|
| `hillshade` | 2,560 m, the chip's footprint, on a north-up UTM grid at 5 m | one light from the north-west (azimuth 315, altitude 45) | every site with any elevation source |
| `hillshade_detail` | the central 640 m, at 1 m where the source has it, else cut from the 5 m window | four lights (225, 270, 315, 360) averaged, relief exaggerated twice | only from a LiDAR source |

Both are 256-pixel greyscale JPEGs, like the chips; the elevation window itself is a float32 COG in the run artifact.
Sources are tried in the catalogue's order; a source is used for a site when at least 90 % of the central 640 m has
values (a LiDAR model has gaps where no survey was flown, and GA's service answers zeros there). A site that only the
30 m model covers gets a `hillshade` marked `lidar: false, fallback: true`, and its caption and the reading both say
that shafts, adits and trenches cannot be seen at that resolution. Every source tried, and with what outcome, is kept
per site in `terrain_sites.jsonl` and `terrain_checks.jsonl`, so the LiDAR coverage of a selection can be counted.

A terrain record (`terrain.jsonl`) carries the chip provenance of section 4 where it applies (`chip_id`, `source_id`,
`item_id`, `asset_hrefs`, `crs`, `bounds`, `width`, `height`, `licence`, `attribution`, `licence_evidence`,
`properties_hash`, `sha256`, `bytes`, `analysis_id`, `inputs_id`) and in place of the scene fields: `dataset`,
`publisher`, `captured_start` and `captured_end` (the survey period; for GA's 5 m model the product's range), `lidar`,
`fallback`, `gsd_m` (the source's grid), `view_res_m`, `cover_share`, `elev_min_m`, `elev_max_m`, `relief_m` and
`render` (method, light directions, exaggeration). The reading (`scripts/imagery_analyse.py`) sends the views after the
two chips, each with a caption saying what it is, and answers `terrain` (quality `lidar`, `coarse` or `absent`, and a
summary) and the features `shafts`, `adits` and `trenches`.

## 3b. Aerial photograph view

A headframe, a winder house, a chimney, a battery or a shaft collar of a few metres cannot be seen at 10 m. So each
selected site that Queensland's own aerial program covers also gets an **aerial photograph** (`ama.imagery.aerial`,
`catalog/imagery.yaml` `aerial`, D90): one true-colour orthophoto, 400 m square, north up on the site's UTM grid,
1,024 pixels (about 0.4 m a pixel), centred on the recorded position, read from the State of Queensland's Latest State
Program image service (CC BY-NC, attribution) and locked to one catalogue item.

The item is chosen from the service's catalogue at the point: primary items only, ortho aerial photographs only
(`product_type` 3 or 16), never a satellite platform or product (the service fills gaps with Planet scenes that are all
rights reserved, so those are never read), pixels no coarser than 1 m; the finest item first, then the newest capture.
A window less than 90 % covered (black, no data) is declined. Every answer is kept in `aerial_checks.jsonl` and not
asked again while the config is unchanged. An aerial record (`aerial.jsonl`) carries the provenance of section 3a
(`chip_id`, `source_id`, `item_id`, `item_title`, `asset_hrefs`, `captured_start`, `captured_end`, `gsd_m`, the photo's
own pixel, `view_res_m`, `size_m`, `crs`, `bounds`, `cover_share`, `licence`, `attribution`, `licence_evidence`,
`properties_hash`, `sha256`, `preview_sha256`, `analysis_id`, `inputs_id`). The JPEG is the artifact: there is no COG.

The reading sends the photo after the chips with a caption giving its capture year and pixel size; it may be read even
where no clear recent chip exists. The site page shows it, with Queensland's credit line, only beside a reading that
saw it.

## 4. Tables and provenance

In `drksci/ama-rasters` (or `ama-restricted` when the gate says so):

| Config | Key | Content |
|---|---|---|
| `imagery_scenes` | `source_id, item_id` | every candidate scene per tile: the provider's fields, `properties_hash`, licence |
| `imagery_chips` | `chip_id` | one row per chip: the COG bytes, a small RGB PNG preview for the viewer, and the provenance columns below. Path `imagery_chips/collection=<c>/cell=<1-degree cell>/part-N.parquet`, 100-row row groups |
| `aerial_frames` | `artifact_id` | index of photographs, with `file_name` pointing at `aerial/<aa>/<sha256>.<ext>` |

Chips are stored **inside Parquet**, a stated exception to "binaries are files"
(D42): they are small, there would be millions of them against a limit of 100,000 files
a repository, and one chip can still be fetched by key with a range read.

Provenance on every chip and frame, none of it optional:

| Column | Meaning |
|---|---|
| `chip_id` | the artifact id of the bytes, `ama://artifact/sha256/<hex>` (SPEC-IDS) |
| `ama_id` | the site |
| `source_id`, `collection`, `item_id`, `item_href` | which provider, product and acquisition, with the link to the provider's own record |
| `asset_hrefs` | the exact files read |
| `acquired_at`, `platform`, `instrument`, `processing_level` | when and by what |
| `bands`, `gsd_m`, `crs`, `bounds`, `width`, `height` | what the pixels are |
| `cloud_cover_scene`, `cloud_cover_chip` | the provider's figure and ours over the chip |
| `selection` | why this scene (`annual_best`, `current`, `earliest`, `pinned`) |
| `licence`, `attribution`, `licence_evidence` | carried from the catalogue; shown wherever the chip is shown |
| `properties_hash` | hash of the provider's item document at capture, to detect reprocessing |
| `sha256`, `bytes` | of the stored COG |
| `analysis_id`, `inputs_id` | the capture code, config and selection rule version (D37) |

Capture time is **not** in the rows (it would make every rebuild differ); it is in the
run record with the request count and bytes read. If a provider reprocesses a scene,
`properties_hash` changes, the chip is captured again under a new `chip_id`, and the old
row stays in earlier editions.

## 5. Rules

1. Only sources whose licence is recorded; only confirmed and redistributable ones in a
   public repository. Attribution travels with every chip.
2. No Mapbox imagery, ever. No screenshots of any viewer.
3. Polite reading: range requests against public buckets, a concurrency cap, backoff,
   never a bypass of bot protection.
4. Imagery shows a site at a date; it does not say what the site is. Anything read off
   it (a footprint, a disturbance date) is a separate, `INFERRED` product.
5. Sensitive-site rules of the registry apply to imagery too: a site withheld from
   public listings has no public chips.

## 6. Acceptance tests

| Test | Proves |
|---|---|
| For the fixture site, a Landsat chip from before 1995 and a Sentinel-2 chip from the last 12 months exist, each opens as a valid COG with the stated CRS and bounds containing the site | old and new are both captured |
| Every chip row has every provenance column non-null, and `item_href` resolves to an item whose id matches | provenance is complete and checkable |
| Re-running capture with unchanged provider records produces byte-identical chips and no new commit | determinism |
| `cloud_cover_chip` of each `annual_best` chip is the minimum among that year's candidates in `imagery_scenes` | the selection rule is applied |
| A source marked not redistributable cannot be written to a public repository | the gate |
| A fake adapter passes the same contract tests as the real ones | the port is real |
