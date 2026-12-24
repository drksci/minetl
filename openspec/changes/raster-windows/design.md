# Design

## Context

What the code does today, read on 2026-12-24.

| | The rebuild | The frozen pipeline |
|---|---|---|
| `arcgis_image` | Units are the listing: pages of 100 catalogue items, or the service's description when it has no catalogue. Storage `reference` or `never` | also pixels, below |
| `cog_grid` | One unit, the publisher's list of files. The live entry does not name the list (`tile_list`, held to the cutover), so it waits | also pixels, below |

**What the frozen pipeline asks for, exactly.** Every export is square, GeoTIFF, nearest-neighbour, in EPSG:3857. Ground
in metres is widened by 1/cos(latitude) to projected units (`window_bbox`).

| Product | Which items | Cell, in projected units | Window | Exports |
|---|---|---|---|---|
| `capture`, `au_qld_dem_latest` | none: the service has no catalogue, so its mosaic | the service's `pixelSizeX`, 0.5 | 900 m of ground, 1,871 to 2,032 pixels a side | 1 a point |
| `capture`, `au_qld_dem_timeseries` | every item under the point | the item's own resolution | 900 m; 936 to 1,016 pixels at 1 m, twice that at 0.5 m | 1 an item |
| `capture`, `au_qld_aerial_latest` | of the items its `where` allows, at 1 m or finer, the one finest, then newest, then lowest id | the item's own resolution | 800 m; 8,317 to 9,032 pixels at 0.1 m | a square grid of equal exports when over 2,048 pixels: 25 at 0.1 m, 9 at 0.2 m, 1 at 1 m |
| `capture-views`, `au_qld_dem_latest` | the mosaic | 5 | a tile of 384 pixels on a fixed grid, shared by the sites in it | 1 a tile: 27 for the exemplars, 14,467 for Queensland |
| `capture-views`, `xx_copernicus_dem_glo30` | the files under a tile | 30, resampled by our own code | a tile of 128 pixels, only for sites Queensland's 5 m tiles do not cover | ranged reads; estimated 6,400 of 875 files, never run |

Pixel counts are over the 15 exemplar points, worked out with the frozen functions and no request. `capture` keeps its
exports as served. `capture-views` keeps decimetres in a table and not the export.

## Goals / Non-Goals

**Goals:** the source layer fetches the windows and items it is asked for, as the publisher serves them for that request:
what the frozen pipeline fetches, and no more. **Non-Goals:** the layers above; a new mechanism for listing, resuming,
storing or publishing.

## 1. Where the envelopes come from

The source layer fetches the windows it is asked for. Who asks is not its concern.

| What exists | Does it give this? | Used |
|---|---|---|
| `Collection`: units from another source's stored tables, given as `known[LISTED]`; batches, time cap, a delta snapshot, nothing held is asked again | All of it but the envelopes | yes, the base of both kinds |
| `envelopes` and the trait `reads_study_area`: a list of lon/lat boxes in the entry, or the name of a study area that `Catalogue` turns into them | The written list | yes, unchanged |
| `select: {near: <facet>}` of `CollectionOptions` | It orders and bounds files already listed, by distance from a facet's points. It neither lists windows nor chooses among the items at one | no, refused by these kinds |

So the listing says what exists, the envelopes say where, and a unit is one listed thing at one envelope.

**The seam for the layer above.** A list of 100,000 sites does not belong in YAML. When that layer is approved, it gives
the same boxes from a facet; `runner/selection.py:anchor_points` already reads a facet's positions. Only the origin of
the boxes changes, not the units or their keys. That is a change of its own and is not built here.

**The boxes are written to nine decimals of a degree.** With those, all 30 native windows of the exemplars come back
within 0.0001 units of the frozen box, with the same pixel count. With the six decimals that a study area's points and
buffer give, an edge moves by up to 0.06 units and 21 of the 30 change their pixel count. So the areas for these entries
list `envelopes`, which are not rounded, and a test makes the same boxes with the frozen functions and compares.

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
    def boxes(self) -> tuple[Box, ...]: ...                      # the envelopes in the entry's `crs`; OptionsError: none
    def parse(self, bodies): ...                                 # section 4

@connector("cog_grid_files")
class CogGridFiles(Rasters):
    def units(self, get): ...                                    # a listed file that touches a box: Ask(url)

@connector("arcgis_image_windows")
class ArcgisImageWindows(Rasters):
    Options = WindowOptions                                      # cell, max_px, catalogue, item_max_res_m, item_pick
    def units(self, get):
        for box in self.boxes():
            for item in picked(items whose footprint covers the centre of box):   # or the service, with no catalogue
                cell = options.cell or item.res_m or service.cell_size
                for piece in pieces(box, cell, max_px):
                    yield Unit(RASTER, key, Ask(f"{service}/exportImage", params), TIFF, version=marker(item))
    def fetch(self, unit, get): ...                              # adds pixel type and no-data value from the service's
                                                                 # description, asked once a run (`Ask.hold`)
```

- **`pieces`** is the frozen rule: a window over `max_px` is a square grid of equal exports from its north-west corner.
- **An item** is read from the listing's row by the function that reads one now (`_item` in `arcgis_image.py`), so its
  resolution and dates mean what they did. The columns the kind reads depend on `catalogue`: a listing of a service has
  `cell_size`, one of items has the resolution and the capture date.
- **An item that states no resolution** is a `changed_shape` that names it. The frozen code used the service's cell, which
  a listing of items does not hold. Task 1.1 counts them; if there is one, it comes back to the architect.
- `EnvelopedOptions` is the `envelopes` field moved from `ArcgisOptions` to a group in `ports.py`, by the rule there that
  an option of more than one kind is declared once. The same is done with `catalogue`, `item_max_res_m` and `item_pick`
  in `arcgis_image.py`. Names, types and defaults do not change.
- The export's parameters come from one function in `arcgis_image.py`, taken out of `export_box`, which then calls it.
- **An answer that is no TIFF** is read as the ArcGIS error it is: a busy server or a refusal counts as today, and any
  other error is an `UpstreamError`, which `land_collection` takes as that window's own failure and goes on.
- **`crs`** of the entry is the system the windows are cut in, and must be that of the listing's footprints: EPSG:3857
  for the image services, EPSG:4326 for the grid. No new option for it.

| Option of `arcgis_image_windows` | Default | Set by |
|---|---|---|
| `cell` | the item's own resolution, or the service's cell when it has no items: what `capture` asks | the scene entry: 5, what `capture-views` asks |
| `max_px` | 2048, the services' limit | none |
| `catalogue` (exists) | `items` | the two entries of `au_qld_dem_latest`: `none` |
| `item_max_res_m` (exists) | no bound | the aerial entry: 1.0 |
| `item_pick` (exists) | `all` | the aerial entry: `finest` |

The time series sets no item option, because the frozen rule for it is every item under the point.

**Keys.** A window: `<item id, or "service">:<west>,<south>,<east>,<north>@<cell>`, with the edges in `crs` to two
decimals. A file: its path under the entry's address, percent-encoded, since a key holds no `/`. Neither the order nor
the number of envelopes is part of a key, so a longer list fetches the difference only.

**Versions.** A unit's version is the publisher's marker for the item, where the listing gives one. Where it gives none
the marker is weak, and the unit is asked for again when it is older than the entry's cadence.

| Entry | Marker |
|---|---|
| `au_qld_dem_timeseries_windows`, `au_qld_aerial_latest_windows` | the item's capture date, beside its id in the key: asked again when it changes. That both listings have the date is confirmed by task 1.1 |
| `au_qld_dem_latest_scene`, `au_qld_dem_latest_windows` | none: the mosaic states nothing. Asked again each month |
| `xx_copernicus_dem_glo30_files` | none: the list has names only. Asked again each month |

Two things in the shared collection path are needed for that, for every collection and not for rasters:

1. `land_collection` compares markers alone, so a unit with none would be held for ever. It asks again for a unit with no
   marker whose last fetch is older than the cadence. `ckan_files` always has a marker and is not affected.
2. Each delta is decoded to its own part of the table, so a unit fetched twice has two rows. A part then holds only the
   units that no later delta has: the rule `Snapshot` states already, "the later unit winning".

**CocoIndex** needs nothing new. A window is a file of a collection: keyed, versioned, independent, mounted with
`mount_each` by `cocoindex-sources` 3.4. In its memo key, a unit with no marker has the time of its last fetch, as a table
with a weak marker does there. These units carry no `Unit.at`, so there is no type to register.

## 3. Only what is listed: the satellite fill

The aerial service's own mosaic is filled with Planet Labs scenes, all rights reserved, which are never read (D90). Its
listing has only aerial orthophotos, by the `where` of the frozen entry, and every export is locked to one listed item.

There is one way round that. When an image service lists no item, `arcgis_image` gives one row, the service itself. An
export for that row would be the mosaic, satellite fill included. So with `catalogue: items` a row that is the service
is a `changed_shape` and nothing is asked. Only `au_qld_dem_latest_*` say `catalogue: none`.

## 4. Storage, licence, size and cost

**Mode: `keep`, the only one.** `reference` is what the listing entries are. Under `never` nothing above could read a
pixel without asking the publisher.

A first load of each entry as it is written here, for the 15 exemplar points. The image host's pause is 1 second.

| Entry | Licence, as its listing entry records it | Requests | Pauses | Bytes, uncompressed |
|---|---|---|---|---|
| `au_qld_dem_latest_scene` | CC BY-NC 4.0 | 27 tiles, 1 description | 28 s | 16 MB |
| `au_qld_dem_latest_windows` | CC BY-NC 4.0 | 15 exports, 1 description | 16 s | 222 MB |
| `au_qld_dem_timeseries_windows` | CC BY-NC 4.0 | 1 for each item under each point, 1 description | 1 s each | 14.8 MB an item at 0.5 m on average, 3.7 MB at 1 m |
| `au_qld_aerial_latest_windows` | CC BY-NC 4.0 | at most 375 exports, if every item is 0.1 m, 1 description | 6.3 min | at most 3.3 GB, three bands |
| `xx_copernicus_dem_glo30_files` | Copernicus WorldDEM-30, with its notice | 1 file | 0.05 s | about 33 MB, estimated |

What the servers really send is not measured. The number of items is not known either, because no listing of the four is
in the real store. So **the size is counted from the stored listings before anything is loaded** (tasks 1.1 and 3.1).

At the size the frozen pipeline works at, when a layer above gives the envelopes: the scene is 14,467 requests, 4 hours
of pauses, about 8 hours at the 2 seconds each that `docs/COSTS.md` measured. Copernicus is 875 files, under a minute of
pauses, and about 29 GB, or 9 hours at the 0.9 MB/s measured there. The file size is worked out from 2 MB a block.

All four listing entries say `redistribute: true` with the evidence. Non-commercial items are published and labelled
(D107), and native windows are to be stored (D124). The one restriction found on storing is the satellite fill, section 3.
The rule that no pixel is stored concerns Mapbox (D170), which is not one of these sources.

**A grid file is taken whole, as served.** A set of byte ranges is not a document anyone can check, and the frozen
"window" is resampled by our own code.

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

The row "Delete the capture code" of `OPERATING.md` stays, and this change makes it possible:

| Held | After this change |
|---|---|
| `arcgis_image.py`: `items_at`, `export`, `export_box`, `window_bbox`, `Window`, `Export`, and the options `study_area`, `window_m`, `derive`, `lidar_max_res_m`, `views` | replaced for fetching; deleted at the cutover |
| `arcgis_image.py`: `select`, `ImageItem`, `_item`, the options `item_max_res_m` and `item_pick`, the export's parameters | the new kind uses them, so they stay; `arcgis_image` itself loses the two options |
| `cog_grid.py`: all that reads a cell | replaced by `cog_grid_files`; deleted at the cutover. Resampling is for the layer above, on a stored file |
| `ports.py`: `ViewOptions`, `ViewedOptions` | deleted at the cutover |
| `tile_list` on `xx_copernicus_dem_glo30` | still held. `xx_copernicus_dem_glo30_files` says `waits_for` its listing until then |

Until then all of it stays frozen. The new entries have new kinds, so `test_live_entries.py` neither lists nor needs them.

**The windows match the frozen ones.** Same items, same cell, same grid of exports, and the box within 0.0001 units, so
`site_terrain` and the scene start from the same pixels. A fixture test compares the requests of the two codes, and the
live check compares the pixels of one window. The Copernicus file is the exception by ruling 6: it is the file itself, and
the frozen tile can be worked out from it.

## 6. The architect's rulings, 2026-12-24

The principle: parity with what the current pipeline fetches, not more.

| | Ruling | Here |
|---|---|---|
| 1 | Two kinds on `Collection`, with the existing envelopes and study areas; built after `cocoindex-sources` 3.4 | sections 1 and 2 |
| 2 | Aerial is not fetched at native 0.1 m, but at the cell size the frozen capture asks | **The two halves do not agree; see below** |
| 3 | The frozen rule for items is an option of the entry | `item_max_res_m`, `item_pick`; section 2 |
| 4 | The cell reproduces the frozen request; no more pixels than today | `cell`, by default the item's own; section 2 |
| 5 | The publisher's marker, else a weak one and the cadence; no special case | "Versions", section 2 |
| 6 | Grid files whole, as served | section 4 |
| 7 | `s9-app-tables` is not touched; one window is compared with the frozen one | section 5, tasks 1.4 and 3.3 |

**Ruling 2, to confirm.** `capture.py` asks for an aerial window at the item's own resolution
(`cell = native or info.native_cell`), and the comment in the live entry gives 0.1 m. `views.py` never reads this source.
No coarser size is in either file. The nearest thing is D90, about the pipeline before this one: 400 m at 1,024 pixels,
about 0.4 m. This design follows the frozen code, which rulings 3, 4 and 7 also ask for, so an item of 0.1 m is drawn at
0.1 m. A coarser size is one line of the entry (`cell: 0.4`), at the price of parity. The aerial entry is not loaded until
this is confirmed (task 3.1).

## Alternatives considered

- **Nothing is missing; it is all above.** Not true while only landing may ask a publisher.
- **The listing entries in mode `keep`.** Changes four frozen entries, and mixes a whole listing with a partial load.
- **A `capture` command in the runner, like the old one.** A second fetching path beside landing.
- **Land the frozen tables as a source** (`s9-app-tables` 2.3 raises it). They are our derivatives, with no original for
  the 5 m tiles, and they would never be refreshed.
- **A fixed grid of tiles that the envelopes select.** A 900 m window at 0.5 m would need four exports for one. Whoever
  writes the envelopes can put them on a grid, as the scene entry does, and the keys then coincide.
- **Every item that touches a window, all at 0.5 m.** The first draft. More pixels than today.
- **Byte ranges of the grid's files as units.** Section 4.

## Risks

- **Copernicus is asked again each month** once it holds many files: about 29 GB for all 875, of files that hardly ever
  change. `monthly` is the longest cadence the code knows. To settle before a layer above gives it a national list.
- **A footprint in the listing and the server's own test of a point may disagree** at the edge of an item. The frozen code
  asks the server; this reads the stored footprint.
- **A longer list of envelopes changes the entry's hash,** so the headers of all held bodies are read again, from the
  store and with no request.
- **Other study areas.** `capture` was also run by hand for the `dossier-*` areas. They are more envelopes, not more code.
