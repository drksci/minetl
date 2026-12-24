# Design

## Context

What the code does today, read on 2026-12-24.

| | The rebuild | The frozen pipeline |
|---|---|---|
| `arcgis_image` | Units are the listing: pages of 100 catalogue items, or the service's description when it has no catalogue. Storage `reference` or `never` | also pixels, below |
| `cog_grid` | One unit, the publisher's list of files. The live entry does not name the list (`tile_list`, held to the cutover), so it waits | also pixels, below |

What the frozen pipeline fetches beside that:

| Job | Source | Requests | Kept |
|---|---|---|---|
| `capture` (`jobs/capture.py`) | `au_qld_dem_latest` | 1 export a point: 900 m of ground at 0.5 m cells, one band, F32 | the export as served, and terrain products |
| | `au_qld_dem_timeseries` | 1 query a point, then 1 export for each dated item under it, at the item's own cell | the same |
| | `au_qld_aerial_latest` | 1 query a point (2 when nothing is read), then about 25 exports of one item: 800 m at 0.1 m, over the 2,048 pixel limit | the exports as served, and one joined RGB file |
| `capture-views` (`jobs/views.py`) | `au_qld_dem_latest` | 1 export a tile of 384 pixels at 5 m. A tile serves every site in it: 14,467 for Queensland (`docs/COSTS.md`) | decimetres in a table. **Not the export as served** |
| | `xx_copernicus_dem_glo30` | ranged reads of each file's header and blocks: estimated 6,400 for 875 files, never run | the same table, after resampling by our code |

All exports are GeoTIFF, nearest-neighbour. The points are those of a study area (`capture`) or of `registry/sites`
(`capture-views`).

## Goals / Non-Goals

**Goals:** the bodies the layers above will need are fetched, stored as served and listed in a table, by the collection
path that exists. **Non-Goals:** those layers; a new mechanism for listing, resuming, storing or publishing.

## 1. Where the envelopes come from

The source layer fetches the windows it is asked for. Who asks is not its concern.

| What exists | Does it give this? | Used |
|---|---|---|
| `Collection`: units from another source's stored tables, given as `known[LISTED]`; batches, time cap, a delta snapshot, nothing held is asked again | All of it but the envelopes | yes, the base of both kinds |
| `envelopes` and the trait `reads_study_area`: a list of lon/lat boxes in the entry, or the name of a study area that `Catalogue` turns into them | The written list | yes, unchanged |
| `select: {near: <facet>}` of `CollectionOptions` | It orders and bounds files already listed, by distance from a facet's points. It cannot list windows: there are millions of possible ones | no, refused by these kinds |

So the listing says what exists, the envelopes say where, and a unit is one listed thing at one envelope.

**The seam for the layer above.** A list of 100,000 sites does not belong in YAML. When that layer is approved, it gives
the same boxes from a facet; `runner/selection.py:anchor_points` already reads a facet's positions. Only the origin of
the boxes changes, not the units, their keys or what is stored, so nothing fetched before is fetched again. That is a
change of its own and is not built here.

## 2. The two kinds

One new module, `src/minetl/connectors/rasters.py`, with a base for what the two share. They are kinds of their own, and
not a storage mode of the listing kinds, because an entry has one kind and one mode, the listing entries are frozen, and
a listing is fetched whole while a collection is worth having in part.

```python
RASTER = "raster"          # the one resource of both kinds
TIFF = "image/tiff"

class RasterOptions(CollectionOptions, EnvelopedOptions): ...    # refuses `select`, which neither kind honours

class Rasters(Collection):                                       # no kind by itself
    traits = Traits(storage=(Storage.KEEP,), reads_study_area=True)
    inputs = {DATA: ("url", "geometry_wkb")}                     # all four listings have both columns
    def boxes(self) -> tuple[Box, ...]: ...                      # the envelopes in the entry's `crs`; OptionsError if none
    def parse(self, bodies): ...                                 # section 4

@connector("cog_grid_files")
class CogGridFiles(Rasters):
    def units(self, get):                                        # a listed file that touches a box: Ask(url)
        ...

@connector("arcgis_image_windows")
class ArcgisImageWindows(Rasters):
    Options = WindowOptions                                      # cell, max_px, catalogue
    def units(self, get):
        for url, footprint in listed:
            for piece in pieces(boxes, cell, max_px):            # edges rounded to whole cells
                if footprint touches piece: yield Unit(RASTER, key, Ask(f"{service}/exportImage", params), TIFF, version)
    def fetch(self, unit, get):                                  # adds the service's pixel type and no-data value from
        ...                                                      # its description, asked once a run (`Ask.hold`)
```

- `EnvelopedOptions` is the `envelopes` field moved from `ArcgisOptions` to a group in `ports.py`, by the rule there that an
  option of more than one kind is declared once. The name, type and default do not change.
- **An answer that is no TIFF** is read as the ArcGIS error it is: a busy server or a refusal counts as today, and any
  other error is an `UpstreamError`, which `land_collection` takes as that window's own failure and goes on.
- The export's parameters come from one function in `arcgis_image.py`, taken out of `export_box`, which then calls it.
- **`crs`** of the entry is the system the windows are cut in, and must be that of the listing's footprints: EPSG:3857 for
  the image services, EPSG:4326 for the grid. No new option for it.

| Option of `arcgis_image_windows` | Why the sources need it |
|---|---|
| `cell` | Projected units a pixel, required. The same service is read at 5 (scenes) and 0.5 (terrain) |
| `max_px`, default 2048 | Pixels a side of one export. An aerial window at 0.1 is about 10,000 pixels a side, over the service's limit, and is cut into pieces that share edges |
| `catalogue`, the existing enum, default `items` | `none` for a service with no items, whose mosaic is exported |

**Keys.** A window: `<item id, or "service">:<west>,<south>,<east>,<north>@<cell>`, with the edges in `crs`. A file: its
path under the entry's address, percent-encoded, since a key holds no `/`. Order in the listing or in the envelopes is
no part of a key, and neither is the number of envelopes, so a longer list fetches the difference only.

**Edges are rounded to whole cells.** All windows of an entry then lie on one lattice. It also makes the frozen requests
reproducible: 20,000 random tiles of the 5 m, 384 pixel grid over Queensland, written as lon/lat to six decimals and read
back this way, all gave the frozen box exactly (run on the iMac, 2026-12-24, no network). A native window can differ from
the frozen one by up to half a cell at its edges.

**The version** is the hash of the item's footprint. A service states nothing cheap that says a window's pixels changed,
so a window held is not asked for again. `capture-views` has the same rule.

**CocoIndex** needs nothing new. A window is a file of a collection: keyed, versioned, independent, mounted with
`mount_each` by `cocoindex-sources` 3.4. These units carry no `Unit.at`, so there is no type to register.

## 3. Only what is listed: the satellite fill

The aerial service's own mosaic is filled with Planet Labs scenes, all rights reserved, which are never read (D90). Its
listing has only aerial orthophotos, by the `where` of the frozen entry, and every export is locked to one listed item.

There is one way round that. When an image service lists no item, `arcgis_image` gives one row, the service itself. An
export for that row would be the mosaic, satellite fill included. So with `catalogue: items` a row that is the service
is a `changed_shape` and nothing is asked. Only `au_qld_dem_latest_*` say `catalogue: none`.

## 4. Storage, licence and size

**Mode: `keep`, the only one.** `reference` is what the listing entries are. Under `never` nothing above could read a
pixel without asking the publisher.

| Entry | From | Licence, as its listing entry records it | For the 15 exemplar points, 900 m each |
|---|---|---|---|
| `au_qld_dem_latest_scene` | `au_qld_dem_latest` | CC BY-NC 4.0 | cell 5: 15 exports, 0.6 million pixels |
| `au_qld_dem_latest_windows` | the same | CC BY-NC 4.0 | cell 0.5: 15 exports, 55 million pixels, up to 222 MB |
| `au_qld_dem_timeseries_windows` | `au_qld_dem_timeseries` | CC BY-NC 4.0 | cell 0.5: the same for **each** dated item |
| `au_qld_aerial_latest_windows` | `au_qld_aerial_latest` | CC BY-NC 4.0 | cell 0.1: 375 exports, 1,384 million pixels, up to 4.2 GB, for **each** item |
| `xx_copernicus_dem_glo30_files` | `xx_copernicus_dem_glo30` | Copernicus WorldDEM-30, with its notice | 10 files |

Pixel counts are computed from the envelopes; bytes are pixels times the sample size, uncompressed, and nobody has
measured what the servers send. The number of items at a point is not known: neither catalogue is in the real store.

All four entries say `redistribute: true` with the evidence. Non-commercial items are published and labelled (D107), and
native windows are to be stored (D124). The one restriction found on storing is the satellite fill, section 3. The rule
that no pixel is stored concerns Mapbox (D170), which is not one of these sources.

**A grid file is taken whole.** The file is what the publisher serves; a set of byte ranges is not a document anyone can
check, and the frozen "window" is resampled by our own code. It costs more bytes than the blocks a window touches:
11 GB were estimated for the blocks of all 875 files, and the whole files would be more. It costs fewer requests, 875
for 6,400. A file is under the 256 MB cap of a collection's file if the estimate of 2 MB a block holds.

**Decoded** means one table, `raster`, a row for each body, read from the GeoTIFF header with `rasterio`:

| Column | |
|---|---|
| `key`, `item_url` | the unit, and the `url` of the listing's row, which has the dates and the resolution |
| `crs`, `geometry_wkb` | the envelope the file itself states |
| `width`, `height`, `band_count`, `pixel_type`, `nodata` | as the header states them |
| `byte_count`, `sha256` | the body, by which the store finds it |

A body whose header cannot be read has its row with those header columns null, and stays stored as served. No column is
worked out from pixels: a no-data share or a relief is our own finding, and belongs above.

## 5. What this replaces at the cutover

The row "Delete the capture code" of `OPERATING.md` stays as it is, and this change makes it possible:

| Held | After this change |
|---|---|
| `arcgis_image.py`: `items_at`, `select`, `export`, `export_box`, `window_bbox`, `Window`, `ImageItem`, `Export`, and the options `study_area`, `window_m`, `derive`, `item_max_res_m`, `item_pick`, `lidar_max_res_m`, `views` | replaced for fetching by `arcgis_image_windows`; deleted at the cutover. The function for the export's parameters stays |
| `cog_grid.py`: all that reads a cell | replaced by `cog_grid_files`; deleted at the cutover. Its resampling is for the layer above to do with `rasterio` on a stored file |
| `ports.py`: `ViewOptions`, `ViewedOptions` | deleted at the cutover |
| `tile_list` on `xx_copernicus_dem_glo30` | still held. `xx_copernicus_dem_glo30_files` says `waits_for` its listing until then |

Until then all of it stays frozen. The new entries have new kinds, so `test_live_entries.py` neither lists nor needs them.

**What the layer above can and cannot reproduce.** Scene tiles: the same requests, so the same elevations as far as the
service answers alike. `site_terrain`: a native window is shifted by up to half a cell, and a 1 m item is drawn at 0.5 m,
so its measures may differ slightly from the frozen ones. `s9-app-tables` 2.4 asks for equality and should say so.

## Alternatives considered

- **Nothing is missing; it is all above.** Not true while only landing may ask a publisher.
- **The listing entries in mode `keep`.** Changes four frozen entries, and mixes a whole listing with a partial load.
- **A `capture` command in the runner, like the old one.** A second fetching path beside landing.
- **Land the frozen tables as a source** (`s9-app-tables` 2.3 raises it). They are our derivatives, with no original for
  the 5 m tiles, and they would never be refreshed.
- **A fixed grid of tiles that the envelopes select.** Neighbouring windows would share tiles, but a 900 m window at 0.5 m
  would need four exports for one. Whoever writes the envelopes can put them on a grid, and the keys then coincide.
- **`item_pick` and `item_max_res_m` carried over.** They choose among items by one publisher's column names. The listing
  already has the columns, so the choice can be made by whoever asks.
- **Byte ranges of the grid's files as units.** Above, section 4.

## Risks

- **Many items at one place** multiply the exports, for the aerial photographs most of all. The number is known from the
  stored listing before a pixel is asked for (task 3.1 writes it down).
- **An updated mosaic is not noticed** (section 2, the version). The listing entry's own marker would show a changed
  description, and nothing acts on it.
- **A longer list of envelopes changes the entry's hash,** so the headers of all held bodies are read again, from the
  store and with no request.
- **Unconfirmed:** that the two services with a catalogue draw a locked item when `size` is not square. The frozen code
  only ever asked for squares. Task 3.1 settles it.
