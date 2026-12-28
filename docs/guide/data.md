# Data

Every table is Parquet on Hugging Face. It can be read without an account and without installing minetl.

> Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions,
> and a record says nothing about whether a site may be entered.

## Datasets

```mermaid
flowchart TB
    want{"What do you need?"}
    want -->|"what one publisher says,<br/>in its own words"| source[("<b>minetl-source</b>")]
    want -->|"one record a mine,<br/>across publishers"| facets[("<b>minetl-facets</b>")]
    source --> tables["<b>tables/</b><br/>rows, ready to query"]
    source --> raw["<b>raw/</b><br/>the very bytes served"]
    facets --> site["<b>facets/site</b><br/>best value of each attribute"]
    facets --> statement["<b>facets/statement</b><br/>what every source says"]
```

The shared tables in `minetl-facets` are a first version. **Their design is under review and will change.** The source tables change
when their publisher does, or when minetl changes how it reads them.

The pipeline that feeds the live site publishes these, until the [cutover](roadmap.md):

| Dataset | Holds |
|---|---|
| [`drksci/minetl`](https://huggingface.co/datasets/drksci/minetl) | the registry: one record a site, its other names, and where sources disagree |
| [`drksci/minetl-sources`](https://huggingface.co/datasets/drksci/minetl-sources) | the current pipeline's copy of the sources, and the same values in minetl's schema |
| [`drksci/minetl-derived`](https://huggingface.co/datasets/drksci/minetl-derived) | tables worked out from the sources and the registry, one folder a facet |
| [`drksci/minetl-osm`](https://huggingface.co/datasets/drksci/minetl-osm) | places from OpenStreetMap and what rests on them, under the ODbL |

## DuckDB

Find a source:

```sql
SELECT id, title, publisher, licence
FROM 'hf://datasets/drksci/minetl-facets/facets/catalog_source/all/*.parquet'
WHERE country = 'Australia' AND title ILIKE '%mine%';
```

Read one publisher's table, in its own columns:

```sql
SELECT "OCCURRENCE_NAME", "COMMODITY_NAMES", "ACCURACY_M"
FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet'
LIMIT 10;
```

See how many sources record each site, and where they disagree:

```sql
SELECT name, len(sources) AS n_sources, conflict_attributes
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE n_conflicts > 0
ORDER BY n_sources DESC
LIMIT 10;
```

`site` and `statement` are large: a query over the web can take a minute. Download the files to ask many questions.

## Metadata

Each file of `minetl-source` carries, beside the publisher's columns:

| Name | Where | Says |
|---|---|---|
| `minetl.crs` | file metadata | the coordinate system of the geometry, as `EPSG:4283`. Absent when it is not known, or when each row states its own |
| `geo` | file metadata | the same in the GeoParquet standard, which DuckDB, GDAL and GeoPandas read by themselves |
| `minetl.key_column` | file metadata | the column that tells one row from another |
| `minetl.key_from` | file metadata | `stated` by the publisher's service, `found` by minetl to be filled and distinct on every row, or `none` |
| `minetl_row_hash` | last column | a hash of the row's filled cells, the same for as long as the row says the same. Two equal rows have one hash |
| `minetl.added` | metadata of a column | minetl added this column; every other is the publisher's |
| `alias`, `description`, `codes` | metadata of a column | the publisher's own words for it, where its service or its file gives them |

A `found` key is what the rows show today. The publisher has promised nothing, and a later fetch can break it.

```sql
SELECT decode(key) AS name, decode(value) AS says
FROM parquet_kv_metadata('hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-00000.parquet')
WHERE decode(key) LIKE 'minetl.%';
```

DuckDB gives `geometry_wkb` as a `GEOMETRY` with its coordinate system. For the bytes, write `ST_AsWKB(geometry_wkb)`.
The rows are in the order the publisher served, or by the id of its service; `file_row_number` numbers them. DuckDB does not
show the metadata of a column: read it with `pyarrow.parquet.read_schema`. The card of each source shows all of this.

The tables get these one by one, as each source is next decoded.

## Files

Two tables of `minetl-facets` say which files the publishers offer and which of them minetl holds. `blob` has one row for
each file content, by its SHA-256: media type, size and what is kept of it. `blob_origin` has one row for each address at
which a publisher offers a file, with the SHA-256 once it has been fetched and nothing where it has not. The same file at
two addresses is one `blob` and two origins.

```sql
SELECT source, count(*) AS offered, count(sha256) AS fetched
FROM 'hf://datasets/drksci/minetl-facets/facets/blob_origin/*/*.parquet' GROUP BY source;
```

## Python

```python
import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
sites = duckdb.sql(f"SELECT id, name, lon, lat, coord_accuracy_m FROM '{SITES}' WHERE name IS NOT NULL").df()
```

pandas and Polars read the same `hf://` paths once `huggingface_hub` is installed.

## Lineage

In `site`, each attribute has companions that say where its value came from:

| Column | Says |
|---|---|
| `depth_m` | the value |
| `depth_m__source_id` | the source that gave it |
| `depth_m__origin` | whether the source said it, or minetl derived or inferred it |
| `depth_m__n_values` | how many statements gave a value |
| `depth_m__statement_id` | the row of `statement` with the record and column it was read from |

```mermaid
flowchart LR
    site["<b>site</b><br/>depth_m"] -->|statement_id| statement["<b>statement</b><br/>value, record, column"]
    statement -->|record| table["<b>source table</b><br/>the publisher's row"]
    table -->|snapshot| raw["<b>raw</b><br/>the bytes served"]
```

## Versions

The datasets change in place. For work that has to be repeatable, name a commit from the dataset's history in place of the
moving `main`:

```sql
SELECT count(*)
FROM 'hf://datasets/drksci/minetl-source@<commit>/tables/au_act_minocc/data/part-*.parquet';
```

## Licences

Each source keeps its publisher's licence, named in `licence` and `attribution`. Credit the publisher first, then minetl
([CITATION.cff](../../CITATION.cff)). Where no licence is stated, minetl says so and does not guess: ask the publisher before
relying on it. Publishers who want something changed or taken down can
[open an issue](https://github.com/drksci/minetl/issues/new/choose).
