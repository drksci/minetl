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
`docs/handoffs/2026-12-16-imagery.md`. Until now the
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
