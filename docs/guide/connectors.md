# Connectors

A connector reads one protocol: every ArcGIS service, for example, or every WFS. It is written once. A source is then an
entry in the catalogue that names a connector and sets its options, with no code of its own.

```mermaid
flowchart LR
    subgraph publishers ["Publishers"]
        p1["Queensland"]
        p2["Ontario"]
        p3["Sweden"]
    end
    subgraph config ["Catalogue: settings only"]
        e1["au_qld_minocc<br/>kind: arcgis"]
        e2["ca_on_…<br/>kind: arcgis"]
        e3["se_sgu_…<br/>kind: ogc_api"]
    end
    subgraph code ["Code: by protocol"]
        arcgis["<b>arcgis</b>"]
        ogc["<b>ogc_api</b>"]
    end
    shared["<b>Shared by all</b><br/>retries, pauses, resuming,<br/>checks, storing, publishing"]
    p1 --- e1 --> arcgis --> shared
    p2 --- e2 --> arcgis
    p3 --- e3 --> ogc --> shared
```

## Framework

A connector answers three questions, and can answer a fourth. Everything else is shared.

```mermaid
flowchart TB
    kind["<b>Kind</b><br/>its settings, checked on load<br/>what is there, fetch one, read it, has it changed?"]
    kind --> paged["<b>Paged</b><br/>which page is next, and a<br/>smaller one after a failure"]
    kind --> one["<b>One document</b><br/>nothing to add"]
    kind --> collection["<b>Collection</b><br/>the source that lists the files,<br/>and which come first"]
    paged --> pages["arcgis, arcgis_image,<br/>wfs, ogc_api, ckan"]
    one --> documents["file, stac, wms, wmts,<br/>cog_grid, kml_links"]
    collection --> files["ckan_files, kml_link_files,<br/>cog_grid_files,<br/>arcgis_image_windows"]
```

Five rules hold for every connector, and [a test](../../tests/minetl/rebuild/test_connector_contract.py) checks each:

1. Listing, fetching one and parsing are all it has to give.
2. What it lists is plain data with a stable key and a version.
3. It has no loop: `fetch` returns the body and names what comes next.
4. It keeps nothing between calls.
5. It knows nothing of CocoIndex, the store or what is kept.

[Writing a connector](plugins.md) has every part of the base class, and a whole connector of each shape to copy.

## Routing

```mermaid
flowchart TB
    subgraph known ["A source in the catalogue"]
        direction LR
        kind["<b>kind: wfs</b>"] --> registry["<b>Registry</b><br/>one class for each name"] --> connector["The connector,<br/>given its options"]
    end
    subgraph unknown ["A new address"]
        direction LR
        url["An address"] --> pattern["<b>1. Its form</b><br/>…/MapServer/12"] --> answer["<b>2. One answer</b><br/>if the form says nothing"]
    end
    answer -->|names the kind| kind
```

- **A source finds its code by the name in `kind`**, and by nothing else. A connector registers itself under that name, and the rest of
  the program never names one.
- **A new address finds its `kind`** when it is added: a connector that `add` can recognise states the form of its addresses, or how to know
  its own answer. For the others, a person writes the entry.
- **What a connector can do is stated by it**: which [storage modes](loading.md#storage) it supports, how its server lists layers,
  and whether an unchanged file can be skipped. Its options are checked before anything is asked.

How a source is then loaded is in [fetching](fetching.md).

## Shapes

### Pages

A server that answers a query a page at a time. A page that fails can be asked for again at a smaller size.

```mermaid
sequenceDiagram
    participant R as Run
    participant C as Connector
    participant P as Publisher
    R->>C: What is there?
    C-->>R: the first page of each table
    loop until there is no next page
        R->>P: this page
        P-->>R: rows, as served
        R->>C: What follows this page?
        C-->>R: the next page, or none
    end
    R->>P: How many records in all?
    P-->>R: a count, where it gives one
    Note over R: Fewer than the count? The fetch is refused.
```

### Document

One file, or a short listing such as a service's capabilities. It is fetched whole, and is known to have changed by its
validators or its content.

```mermaid
flowchart LR
    ask["Ask, saying which<br/>version we hold"] --> same{"Changed?"}
    same -->|no| stop(["Keep what we have"])
    same -->|yes| body["The document,<br/>as served"] --> tables["One table, or one for<br/>each layer or sheet in it"]
```

### Files

Too many files to take in one go: scanned reports, elevation tiles. Another source lists them, and that list is already in the
store, so listing costs no request.

```mermaid
flowchart TB
    listing["<b>Listing source</b>, such as ckan"] --> tables[("Its stored tables")]
    tables --> order["Choose and order: as listed, or<br/>those nearest a site first"]
    order --> batch["Fetch a batch, and record it"]
    batch -->|time left| batch
    batch -->|time is up| later(["Goes on in the next slice"])
```

A file that fails is recorded and asked for last. The others go on.

## Reference

`Sources` counts the catalogue entries that the connector reads. Open one for its options; under them is a real entry that uses it.

<!-- generated by minetl.runner.guide: connectors -->

| Connector | Reads | Shape | Kept | Sources |
|---|---|---|---|---|
| [`arcgis`](#arcgis) | One or more layers of an ArcGIS service, live or staged. | [pages](#pages) | `keep` or `never` | 266 |
| [`arcgis_image`](#arcgis_image) | An image service, listed by its catalogue of items or else its description; its pixels are not fetched. | [pages](#pages) | `reference` or `never` | 3 |
| [`arcgis_image_windows`](#arcgis_image_windows) | The images an ArcGIS image service draws of the envelopes, one for each item that `arcgis_image` lists there. | [many files](#files) | `keep` | 4 |
| [`ckan`](#ckan) | One query of one portal, paged by the id of the last package read. | [pages](#pages) | `keep` or `never` | 5 |
| [`ckan_files`](#ckan_files) | A collection: the files a `ckan` source lists. | [many files](#files) | `keep` | 1 |
| [`cog_grid`](#cog_grid) | A grid of Cloud-Optimised GeoTIFFs, listed by the publisher's list of files; its pixels are not fetched. | [one document](#document) | `reference` or `never` | 1 |
| [`cog_grid_files`](#cog_grid_files) | Whole files of a grid that `cog_grid` lists: those whose footprint touches an envelope. | [many files](#files) | `keep` | 1 |
| [`file`](#file) | One document, read by the decoder its options name. | [one document](#document) | `keep` or `reference` or `never` | 40 |
| [`kml_link_files`](#kml_link_files) | The files that `kml_links` lists, KMZ or KML, and the placemarks of all of them. | [many files](#files) | `keep` | 1 |
| [`kml_links`](#kml_links) | The files a KML document links to, through the documents it links to. | [one document](#document) | `reference` or `never` | 1 |
| [`ogc_api`](#ogc_api) | The collections of one OGC API, each followed by the `next` link its pages serve. | [pages](#pages) | `keep` or `never` | 4 |
| [`stac`](#stac) | The items of a static STAC catalogue, each with the addresses of its assets. | [one document](#document) | `reference` or `never` | 1 |
| [`wfs`](#wfs) | One feature type, paged by `startIndex`. | [pages](#pages) | `keep` or `never` | 44 |
| [`wms`](#wms) | The layers of a Web Map Service, from its capabilities. | [one document](#document) | `reference` or `never` | 0 |
| [`wmts`](#wmts) | The layers and tile matrix sets of a Web Map Tile Service, from its capabilities. | [one document](#document) | `reference` or `never` | 3 |

### `arcgis`

One or more layers of an ArcGIS service, live or staged.

Code: [`src/minetl/connectors/arcgis.py`](../../src/minetl/connectors/arcgis.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `envelopes` | list of list of any | - | Lon/lat boxes: only what touches one is read. |
| `layers` | list of string | - | The layers the entry reads, by the service's names, a row or a table each; each kind says what none means. |
| `order_by` | string | - | The field the service sorts by. |
| `where` | string | - | The service's own filter. |
| `page_size` | integer | `2000` | Rows a page (`resultRecordCount`); a page that keeps failing is retried at half the size. |
| `min_page_size` | integer | `100` | A failing page is halved down to this. |
| `gappy` | boolean | `-` | The server cannot give geometry for some rows: attributes are read first, then geometry over windows. |
| `geometry_window` | integer | `2000` | Object ids a geometry window of a gappy layer spans. |
| `staged` | StagedOptions | - | The layers are read from pinned copies in the staging store, not the server. |
| `max_allowable_offset` | number | - | `maxAllowableOffset` (output units), which generalises geometry on the server. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_qld_mineopenings:
  title: 'Queensland Abandoned Mines, mine openings'
  country: AU
  url: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/45
  kind: arcgis
  options: {gappy: true, geometry_window: 2000, page_size: 1000}
  native_id: objectid
  crs: 'EPSG:4283'
  cadence: weekly
  licence: CC-BY-4.0
```

### `arcgis_image`

An image service, listed by its catalogue of items or else its description; its pixels are not fetched.

Code: [`src/minetl/connectors/arcgis_image.py`](../../src/minetl/connectors/arcgis_image.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `catalogue` | CatalogueUse | `items` | `none`: the service answers no catalogue query, so coverage is decided by an export. |
| `item_max_res_m` | number | - | Items coarser than this (or of unknown cell) are not read. |
| `item_pick` | ItemPick | `all` | `all`: every item under the point; `finest`: the one finest, then newest, then lowest id. |
| `views` | ViewOptions | - | Set when the service also serves the per-site elevation views. |
| `where` | string | - | The service's own filter. |
| `study_area` | string | - | The named places (`catalog/minetl/study_areas.yaml`) windows are captured around. |
| `window_m` | number | `900.0` | Ground a side of a window; 900 m keeps 0.5 m cells under a service's 2,048-pixel height limit. |
| `derive` | `terrain` or `none` | `terrain` | `terrain`: a one-band elevation window with hillshade, slope and relief; `none`: RGB kept as it is. |
| `lidar_max_res_m` | number | `2.0` | A catalogue item at this cell or finer is LiDAR; coarser is a marked fallback. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_qld_aerial_latest:
  title: Queensland Latest State Program imagery (aerial orthophotos only, 1 m or finer, one item a window; image
    service)
  country: AU
  url: 'https://spatial-img.information.qld.gov.au/arcgis/rest/services/Basemaps/LatestStateProgram_AllUsers/ImageServer'
  kind: arcgis_image
  options:
    study_area: qld-exemplars
    window_m: 800
    derive: none
    where: category = 1 AND product_type IN (3, 16) AND (acq_platform IS NULL OR acq_platform <> 2)
    item_max_res_m: 1.0
    item_pick: finest
  crs: 'EPSG:3857'
  cadence: monthly
  licence: CC-BY-NC-4.0
```

### `arcgis_image_windows`

The images an ArcGIS image service draws of the envelopes, one for each item that `arcgis_image` lists there.

Code: [`src/minetl/connectors/rasters.py`](../../src/minetl/connectors/rasters.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `catalogue` | CatalogueUse | `items` | `none`: the service answers no catalogue query, so coverage is decided by an export. |
| `item_max_res_m` | number | - | Items coarser than this (or of unknown cell) are not read. |
| `item_pick` | ItemPick | `all` | `all`: every item under the point; `finest`: the one finest, then newest, then lowest id. |
| `envelopes` | list of list of any | - | Lon/lat boxes: only what touches one is read. |
| `from` | string | - | The source whose stored tables list the files. |
| `max_bytes` | integer | `268435456` | A larger file is recorded as failed, not truncated. |
| `select` | null | - | Not honoured: the envelopes choose. |
| `cell` | number | - | Units of `crs` a pixel; absent: the item's own resolution, or the service's cell when it has no items. |
| `satellite_items` | boolean | `-` | Items the service marks as satellite are drawn too; else they are passed over, whatever the listing let in. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_qld_aerial_latest_windows:
  title: Queensland Latest State Program imagery, a window of 800 m of the finest aerial orthophoto at the exemplar
    sites
  country: AU
  url: 'https://spatial-img.information.qld.gov.au/arcgis/rest/services/Basemaps/LatestStateProgram_AllUsers/ImageServer'
  kind: arcgis_image_windows
  options: {from: au_qld_aerial_latest, item_max_res_m: 1.0, item_pick: finest, study_area: qld-exemplars-aerial}
  crs: 'EPSG:3857'
  cadence: monthly
  licence: CC-BY-NC-4.0
```

### `ckan`

One query of one portal, paged by the id of the last package read.

Code: [`src/minetl/connectors/ckan.py`](../../src/minetl/connectors/ckan.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `where` | string | - | The service's own filter. |
| `page_size` | integer | `100` | Packages a page (`rows`); `where` is sent as `fq`. |
| `q` | string | `*:*` | The search query (`q`). |
| `extra` | object | - | Parameters of a portal's own extension, such as ext_bbox. |
| `fields` | Fields | - | Which CKAN keys feed which column. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_qld_gsq_maps:
  title: 'GSQ map collections (mine maps, geological and soil maps)'
  country: AU
  url: 'https://geoscience.data.qld.gov.au'
  kind: ckan
  options:
    q: '*:*'
    where: type:map-collection
    fields:
      record:
        native_id:
        - name
        title:
        - title
        notes:
        - notes
        record_type:
        - type
        publisher_type:
        - georesource_report_type
        owner:
        - owner
        - author
        - maintainer
        permits:
          key: resource_authority_permit
          split: ','
        commodities:
          key: commodity
          split_list: tail
        start_date:
        - dataset_start_date
        end_date:
        - dataset_completion_date
        open_file_date:
        - open_file_date
        modified_at:
        - metadata_modified
        licence:
        - license_title
        - license_id
        licence_url:
        - license_url
        is_open:
        - isopen
        footprint:
        - GeoJSONextent
        - spatial
        was_generated_by:
        - was_generated_by
        map_series:
        - map_series
        landing: '{base}/data/dataset/{id}'
      file:
        file_id:
        - id
        name:
        - name
        - resource:description
        format:
        - format
        - resource:format
        size:
        - size
        - resource:size
        modified_at:
        - last_modified
        - created
        urls:
        - download_url
        - url
  native_id: name
  cadence: weekly
  licence: CC-BY
```

### `ckan_files`

A collection: the files a `ckan` source lists.

Code: [`src/minetl/runner/report_files.py`](../../src/minetl/runner/report_files.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `from` | string | - | The source whose stored tables list the files. |
| `max_bytes` | integer | `268435456` | A larger file is recorded as failed, not truncated. |
| `select` | Select | - | Which files come first; absent: every file, in id order. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_qld_gsq_report_files:
  title: GSQ Open Data Portal report files (OCR Word files and Report_Main JSON)
  country: AU
  url: 'https://geoscience.data.qld.gov.au'
  kind: ckan_files
  options: {from: au_qld_gsq_reports, select: {has: depth_m, near: site, within_km: 5}}
  cadence: weekly
  licence: CC-BY
```

### `cog_grid`

A grid of Cloud-Optimised GeoTIFFs, listed by the publisher's list of files; its pixels are not fetched.

Code: [`src/minetl/connectors/cog_grid.py`](../../src/minetl/connectors/cog_grid.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `views` | ViewOptions | - | Set when the service also serves the per-site elevation views. |
| `tile` | string | - | The file of a cell under `url`: {ns} {lat} {ew} {lon} name its south-west corner. |
| `cell_deg` | integer | `1` | Degrees a side of a cell. |
| `grid_wkid` | integer | `3857` | The projected grid views are cut on. |
| `tile_list` | string | - | The file under `url` that names the grid's cells, one a line, by which the source is listed. |

</details>

An entry that uses it, from [`catalog/sources/xx.yaml`](../../catalog/sources/xx.yaml):

```yaml
xx_copernicus_dem_glo30:
  title: 'Copernicus DEM GLO-30 (30 m digital surface model, Cloud-Optimised GeoTIFF tiles on AWS Open Data)'
  country: XX
  url: 'https://copernicus-dem-30m.s3.amazonaws.com'
  kind: cog_grid
  options:
    tile: Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM/Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM.tif
    views:
      cell: 30.0
      tile_px: 128
      window_px: 24
      native_m: 30.0
      beyond: au_qld_dem_latest
  crs: 'EPSG:4326'
  cadence: monthly
  licence: Copernicus-DEM-GLO-30
```

### `cog_grid_files`

Whole files of a grid that `cog_grid` lists: those whose footprint touches an envelope.

Code: [`src/minetl/connectors/rasters.py`](../../src/minetl/connectors/rasters.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `envelopes` | list of list of any | - | Lon/lat boxes: only what touches one is read. |
| `from` | string | - | The source whose stored tables list the files. |
| `max_bytes` | integer | `268435456` | A larger file is recorded as failed, not truncated. |
| `select` | null | - | Not honoured: the envelopes choose. |

</details>

An entry that uses it, from [`catalog/sources/xx.yaml`](../../catalog/sources/xx.yaml):

```yaml
xx_copernicus_dem_glo30_files:
  title: 'Copernicus DEM GLO-30, whole files of the grid (30 m digital surface model)'
  country: XX
  url: 'https://copernicus-dem-30m.s3.amazonaws.com'
  kind: cog_grid_files
  options: {envelopes: [[133.4, -23.6, 133.6, -23.4]], from: xx_copernicus_dem_glo30}
  crs: 'EPSG:4326'
  cadence: monthly
  licence: Copernicus-DEM-GLO-30
```

### `file`

One document, read by the decoder its options name.

Code: [`src/minetl/connectors/file.py`](../../src/minetl/connectors/file.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `format` | Format | - | The decoder that reads the file: this kind's own fixed list, and it must be given. |
| `encoding` | string | `utf-8-sig` | The text encoding of a csv. |
| `delimiter` | string | `,` | The field delimiter of a csv. |
| `columns` | list of string | - | The column names of a csv that has no header row. |
| `quoting` | boolean | `True` | Off: a quote in a csv is an ordinary character, and no field is quoted. |
| `record_tag` | string | - | The element of an xml that is one record. |
| `attributes` | boolean | `-` | An xml's attributes are columns too: `@name` for the record's own, `path@name` below it. |
| `query_params` | object | - | Sent with the request (a SPARQL query, an export format). |
| `archive` | string | - | The document is a zip holding `member`, which is read as `format`. |
| `member` | string or list of string | - | The file of the zip; mdb (its first database), shapefile and gdb (all) need none, and the last two take many. |
| `pin` | Pin | - | Read a pinned copy, obtained by hand, from the staging store instead of asking the publisher. |
| `position` | Position | - | Where the point of a csv row is, for `geometry_wkb`. |
| `tables` | object | - | The tables read from an osm_pbf extract. |
| `refresh` | Refresh | `probe` | `cadence`: not probed, fetched once in each cadence period (a large document rebuilt more often than wanted). |

</details>

An entry that uses it, from [`catalog/sources/xx.yaml`](../../catalog/sources/xx.yaml):

```yaml
xx_geonames_gazetteer:
  title: 'GeoNames gazetteer dump (mine and quarry feature codes MN, MNQR, MNA)'
  country: XX
  url: 'https://download.geonames.org/export/dump/allCountries.zip'
  kind: file
  options:
    format: csv
    archive: zip
    member: allCountries.txt
    delimiter: "\t"
    quoting: false
    columns:
    - geonameid
    - name
    - asciiname
    - alternatenames
    - latitude
    - longitude
    - feature class
    - feature code
    - country code
    - cc2
    - admin1 code
    - admin2 code
    - admin3 code
    - admin4 code
    - population
    - elevation
    - dem
    - timezone
    - modification date
  native_id: geonameid
  cadence: monthly
  licence: CC-BY-4.0
```

### `kml_link_files`

The files that `kml_links` lists, KMZ or KML, and the placemarks of all of them.

Code: [`src/minetl/connectors/kml_links.py`](../../src/minetl/connectors/kml_links.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `from` | string | - | The source whose stored tables list the files. |
| `max_bytes` | integer | `268435456` | A larger file is recorded as failed, not truncated. |
| `select` | Select | - | Which files come first; absent: every file, in id order. |

</details>

An entry that uses it, from [`catalog/sources/ca.yaml`](../../catalog/sources/ca.yaml):

```yaml
ca_on_mineral_inventory:
  title: Ontario Mineral Inventory
  country: CA
  url: 'https://www.geologyontario.mndm.gov.on.ca/mines/data/google/MDI/files/MDI.kml'
  kind: kml_link_files
  options: {from: ca_on_mineral_inventory_links}
  crs: 'EPSG:4326'
  cadence: semi-annual
  licence: King's Printer for Ontario copyright
```

### `kml_links`

The files a KML document links to, through the documents it links to.

Code: [`src/minetl/connectors/kml_links.py`](../../src/minetl/connectors/kml_links.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `levels` | integer | `1` | The levels of KML documents that are followed, the entry's own the first; a link to a deeper one is refused. |
| `max_links` | integer | `2000` | The most links the documents may hold together: more is refused. |

</details>

An entry that uses it, from [`catalog/sources/ca.yaml`](../../catalog/sources/ca.yaml):

```yaml
ca_on_mineral_inventory_links:
  title: 'Ontario Mineral Inventory, the list of its files'
  country: CA
  url: 'https://www.geologyontario.mndm.gov.on.ca/mines/data/google/MDI/files/MDI.kml'
  kind: kml_links
  options: {levels: 2}
  cadence: semi-annual
  licence: King's Printer for Ontario copyright
```

### `ogc_api`

The collections of one OGC API, each followed by the `next` link its pages serve.

Code: [`src/minetl/connectors/ogc_api.py`](../../src/minetl/connectors/ogc_api.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `format` | string | `json` | The `f` query parameter of the first request; null sends none. |
| `page_size` | integer | `1000` | Features a page (`limit`). |
| `collections` | list of string | - | The collections of one API that make up the source; none: the entry's address is one collection. |

</details>

An entry that uses it, from [`catalog/sources/no.yaml`](../../catalog/sources/no.yaml):

```yaml
no_ngu_mineral_resources:
  title: 'NGU Mineral resources 3.0 (industrial minerals, natural stone, ores)'
  country: 'NO'
  url: 'https://geo.ngu.no/api/features/mineralressurser_3_0'
  kind: ogc_api
  options:
    collections:
    - industrimineralforekomst
    - industrimineralforekomstflate
    - industrimineralprospekt
    - industrimineralprospektflate
    - industrimineralprovins
    - industrimineralregistrering
    - industrimineralregistreringflate
    - malmforekomst
    - malmforekomstflate
    - malmprospekt
    - malmprospektflate
    - malmprovins
    - malmregistrering
    - malmregistreringflate
    - natursteinforekomst
    - natursteinforekomstflate
    - natursteinprospekt
    - natursteinprospektflate
    - natursteinprovins
    - natursteinregistrering
    - natursteinregistreringflate
  native_id: identifikasjon.lokalId
  cadence: monthly
  licence: NLOD-2.0
```

### `stac`

The items of a static STAC catalogue, each with the addresses of its assets.

Code: [`src/minetl/connectors/stac.py`](../../src/minetl/connectors/stac.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `children` | list of string | - | The children followed from `url` to the items, a level each: a title or folder name, or `latest`. |

</details>

An entry that uses it, from [`catalog/sources/xx.yaml`](../../catalog/sources/xx.yaml):

```yaml
xx_overture_places:
  title: Overture Maps (places and land-use themes)
  country: XX
  url: 'https://stac.overturemaps.org/catalog.json'
  kind: stac
  options: {children: [latest, places, place]}
  cadence: monthly
  licence: CDLA-Permissive-2.0 / ODbL by theme (see docs)
```

### `wfs`

One feature type, paged by `startIndex`.

Code: [`src/minetl/connectors/wfs.py`](../../src/minetl/connectors/wfs.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `page_size` | integer | `2000` | Features a page (`count`); a page that keeps failing is retried at half the size. |
| `min_page_size` | integer | `100` | A failing page is halved down to this. |
| `type_name` | string | - | The feature type (`prefix:name`). |
| `sort_by` | string | - | A property that orders pages (`sortBy`); unset: the service's own feature id order. |
| `cql_filter` | string | - | A CQL filter, for a layer that mixes jurisdictions or kinds of feature. |
| `output_format` | string | - | The service's own name for GeoJSON or GML; unset: the JSON name its capabilities list. |
| `is_paged` | boolean | `True` | False: the service ignores `startIndex` and gives every feature in one answer, so it is asked once. |

</details>

An entry that uses it, from [`catalog/sources/au.yaml`](../../catalog/sources/au.yaml):

```yaml
au_act_minocc:
  title: 'ACT Mineral Occurrences (Geoscience Australia national compilation, STATE = ACT)'
  country: AU
  url: 'https://services.ga.gov.au/gis/earthresource/ows'
  kind: wfs
  options: {cql_filter: STATE='ACT', page_size: 2000, sort_by: ENO, type_name: 'ama:MineralOccurrences'}
  native_id: ENO
  crs: 'EPSG:4283'
  cadence: weekly
  licence: CC-BY-4.0
```

### `wms`

The layers of a Web Map Service, from its capabilities.

Code: [`src/minetl/connectors/wms.py`](../../src/minetl/connectors/wms.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `layers` | list of string | - | The layers the entry reads, by the service's names, a row or a table each; each kind says what none means. |

</details>

An entry that uses it, which is not read today, from [`catalog/sources/no.yaml`](../../catalog/sources/no.yaml):

```yaml
no_ngu_mining_sites:
  title: Former mining activity sites (Geonorge record)
  country: 'NO'
  url: 'https://kart.dirmin.no/dirmin/services/GruvesikringsregisterBeta/MapServer/WmsServer'
  kind: wms
  cadence: irregular
  licence: NLOD-2.0
```

### `wmts`

The layers and tile matrix sets of a Web Map Tile Service, from its capabilities.

Code: [`src/minetl/connectors/wmts.py`](../../src/minetl/connectors/wmts.py)

<details><summary>Options</summary>

| Option | Type | Default | Meaning |
|---|---|---|---|
| `layers` | list of string | - | The layers the entry reads, by the service's names, a row or a table each; each kind says what none means. |

</details>

An entry that uses it, from [`catalog/sources/gb.yaml`](../../catalog/sources/gb.yaml):

```yaml
gb_mra_coal_mine_entry:
  title: Coal mine entries (entrance points)
  country: GB
  url: https://tiles-eu1.arcgis.com/Qn4lKcPDVHNivEyr/arcgis/rest/services/Mine_Entries_2026/MapServer/WMTS/1.0.0/WMTSCapabilities.xml
  kind: wmts
  cadence: irregular
  licence: OGL-UK-3.0
```

<!-- /generated: connectors -->

## Tests

Each connector runs through one contract suite with no network, on answers recorded from a real publisher where they are
small enough to keep. [`test_adapter_kinds.py`](../../tests/minetl/rebuild/test_adapter_kinds.py) fails when a connector is
neither run nor listed with a reason, and when this table differs from what was run.

<!-- kinds: from test_adapter_kinds.py -->
| Kind | Run by the adapter contract suite |
|---|---|
| `arcgis` | yes, on a pin of `au_qld_gauges_closed` |
| `arcgis_image` | yes, on a pin of `au_qld_dem_latest` |
| `arcgis_image_windows` | yes, on a GeoTIFF drawn by the test for an item of a stored listing it writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `ckan` | yes, on a pin of `au_qld_data_portal_mines` |
| `ckan_files` | yes, on a Word file named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `cog_grid` | yes, on a list of cells written by the test; no pin: the list of the one grid catalogued makes a pin over 1 MB, and its entry waits for `tile_list` |
| `cog_grid_files` | yes, on a GeoTIFF named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `file` | yes, on a pin of `ca_qc_orphaned_mines` |
| `kml_link_files` | yes, on a KMZ named by a stored listing the test writes; no pin: its listing is another source's stored tables, which a pin does not hold |
| `kml_links` | yes, on a document written by the test; no pin: the documents of the one source of this kind make a pin of about 1 MB |
| `ogc_api` | yes, on a pin of `se_sgu_oppnadata` |
| `stac` | yes, on a pin of `xx_overture_places` |
| `wfs` | yes, on a pin of `lv_lvgmc_website` |
| `wms` | yes, on a pin of `ca_bc_mineral_tenures_wms` |
| `wmts` | yes, on a pin of `gb_mra_coal_mine_entry` |
<!-- /kinds -->
