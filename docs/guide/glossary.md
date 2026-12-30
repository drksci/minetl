# Glossary

The words this guide uses. Each means one thing, but Read and Write: every layer reads something and writes something.

```mermaid
flowchart TB
    entry["<b>Entry</b><br/>in the catalogue"] -->|describes| source["<b>Source</b>"]
    entry -->|names| connector["<b>Connector</b>"]
    connector -->|lists| unit["<b>Units</b><br/>pages or files"]
    unit -->|arrive as| body["<b>Bodies</b><br/>known by SHA-256"]
    snapshot["<b>Snapshot</b><br/>one fetch"] -->|names| body
    body -->|decode into| table["<b>Source tables</b>"]
    table -->|say things as| statement["<b>Statements</b>"]
    statement -->|are about| site["<b>Site</b>"]
```

## Layers

| Word | Means | For example |
|---|---|---|
| **Source layer** | what each publisher served, unchanged, and tables of it in their own columns | the dataset `minetl-source` |
| **Unify layer** | the same facts in one vocabulary, one record a site | the dataset `minetl-facets` |
| **Policy** | what decides which data is loaded, when and in what order | `cadence: weekly` |
| **Rule** | which gaps get a [polyfill](polyfill.md#rules), when, and within which budget (draft) | the letters about 25 houses |
| **Public store** | where both layers are published, as open files | two datasets on Hugging Face |
| **Mapping** | what a publisher's column means in the shared vocabulary | `HT_FT` is `height_m`, in feet |

## Fetching

| Word | Means | For example |
|---|---|---|
| **Catalogue** | the list of every source, as files of settings | [`catalog/sources`](../../catalog/sources) |
| **Source** | one thing a publisher serves | the Town Hall's list, `town_hall` |
| **Connector** | the code that reads one protocol, for every source that uses it | [`arcgis`](connectors.md#arcgis) |
| **Unit** | the smallest piece that is fetched by itself | one page of a table, one PDF |
| **Change marker** | what a small request says about change | an edit date, an ETag, a row count |
| **Run** | one start of the program: it fetches what is due, decodes, builds, publishes and exits | `python -m minetl.runner run` |
| **Hold** | a change set aside until a person accepts it; the last good data stays | a table that lost half its rows |
| **Pin** | recorded answers of a real publisher, so that a test runs with no network | one page of an ArcGIS layer |
| **Due** | worth asking again, by how often the source changes | a weekly source, eight days on |

## Storing

| Word | Means | For example |
|---|---|---|
| **Body** | the bytes of one answer, exactly as served | the JSON of page 3 |
| **Blob** | one file's content, whatever address it came from | a report's PDF, in `blob` |
| **File origin** | one address at which a publisher's list offers a file | a row of `blob_origin` |
| **SHA-256** | a fingerprint of those bytes, and the name they are kept under | the same file twice in one source is kept once |
| **Snapshot** | the record of one fetch: every unit, its fingerprint and size | what a source held on one day |
| **Partition** | the part of a table that is written by itself: one source, or all of it; by map area is designed | `facets/statement/town_hall` |
| **Source table** | the bodies decoded, in the publisher's own columns | `tables/town_hall/data` |
| **Key** | the column that tells the rows of a source table apart: `stated` by the service, `found` by minetl, or `none` | `HOUSE_NO` |
| **Row hash** | a fingerprint of what one row says | `minetl_row_hash` |

## Joining

| Word | Means | For example |
|---|---|---|
| **Facet** | a table that minetl makes, on the model all sources share | `site` |
| **Producer** | a function, with a name and a version, that makes the rows of a facet | |
| **Edition** | what one commit of the unified dataset holds; the commit is its version | |
| **Key space** | one publisher's numbering of its records, with one source that is its own | a line of `catalog/key_spaces.yaml` |
| **Statement** | one value that one source gives for one thing | "this list calls it RAVEN HALL" |
| **Site** | one mine, prospect or occurrence, whoever recorded it | the records of two agencies, as one |
| **Origin** | how a value came to be | `source`, `curated`, `derived` or `inferred`: [the four](polyfill.md#provenance) |
| **Conflict** | sources that disagree, kept and not hidden | 3 ghosts, or 13 |
| **Erratum** | our note that a publisher's record is wrong, with evidence | 1,300 ghosts in a cottage |

## Terms

Where a field has its own word for something this guide describes, this is it.

| Here | Elsewhere called | Note |
|---|---|---|
| kept under its SHA-256 | content addressing | the name of a file is the hash of its bytes |
| only what changed | incremental processing | minetl polls and compares; it is not change data capture, which reads a database's own log of changes |
| safe to repeat | idempotent | doing it again changes nothing more |
| held, because a column changed | schema drift | |
| the shape an entry states | data contract | |
| mapping | schema mapping | found by schema matching |
| terms | controlled vocabulary | the allowed values of a property, such as the kinds of status, in the [model](model.md#kinds) |
| matching records into a site | entity resolution, record linkage | for map features: conflation |
| choosing the value shown | data fusion | the rule is a survivorship rule |
| polyfill | data enrichment | giving a gap its value from other evidence |
| following a value back | data lineage, provenance | |
| reading a value out of a report | structured extraction | after OCR (optical character recognition), where the report is a scan |
| mappings a proposer was not shown | held-out evaluation set | |

## Mining

| Word | Means |
|---|---|
| **Mineral occurrence** | a place where a mineral of interest is known, whether or not it was ever mined |
| **Prospect** | an occurrence that has been explored and not mined |
| **Working** | one physical feature made by mining: a shaft, an adit, a pit, a dump |
| **Shaft**, **adit** | a vertical or steep opening from the surface; a level tunnel into a hillside |
| **Tenure** | a legal title to explore or mine, such as a mining lease; called a tenement in Australia |
| **Commodity** | what was mined or looked for: gold, tin, coal |

## Geospatial

| Word | Means |
|---|---|
| **CRS** | coordinate reference system: what a pair of coordinates is measured against, named by an EPSG code such as `EPSG:4283` |
| **Feature**, **layer** | one mapped thing with its geometry and attributes; a set of features that a service offers together |
| **WKB** | well-known binary, the OGC's standard encoding of a geometry |
| **GeoParquet** | Parquet with a standard way to say which columns are geometry, and in which CRS |
| **WFS**, **WMS**, **WMTS**, **OGC API Features**, **STAC** | open protocols for serving features, map images, map tiles, features over a modern web API, and catalogues of imagery |

## Code

The code uses two older names. A connector is an *adapter* there, and a change marker a *watermark*.
