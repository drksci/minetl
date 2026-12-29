# Data

What is published, and how to read it. Every table is Parquet on Hugging Face, readable without an account and without installing
minetl.

> Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions, and a
> record says nothing about whether a site may be entered.

## Datasets

There is one dataset for each layer. Choose by the question: what one publisher says, or what all of them say about one site.

<!-- figure: datasets -->

The source tables change when their publisher does, or when minetl reads them better. The unified tables in `minetl-facets` are a
first version: the [design that replaces them](ontology.md) is being built, and their columns will change with it.

## Queries

[DuckDB](https://duckdb.org) reads the files over the web. Find a source:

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

Find the sites nearest to a place. No index or spatial extension is needed: the box cuts the rows, and the distance sorts them.

```sql
SELECT name, status,
       round(111.2 * sqrt((lat + 20.7454)^2 + ((lon - 140.0118) * cos(radians(20.7454)))^2), 1) AS km
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE lon BETWEEN 139.76 AND 140.26 AND lat BETWEEN -20.98 AND -20.51
ORDER BY km
LIMIT 5;
```

Files divided by map area, so that such a
question reads only its own region, are [designed](write.md#partitions), as is a box query in the [API](api/read.md#faces). There is no SPARQL
endpoint: relations are plain tables, joined in SQL.

In Python, DuckDB takes the same paths and gives a data frame. pandas reads `hf://` too, once `huggingface_hub` is installed, but one named
file at a time and not a pattern:

```python
import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
sites = duckdb.sql(f"SELECT id, name, lon, lat, coord_accuracy_m FROM '{SITES}' WHERE name IS NOT NULL").df()
```

## Source

`minetl-source` has three folders for each source. Source data is never altered: no correction, no redaction, no filtering.

| Path in `minetl-source` | Holds | Changes |
|---|---|---|
| `raw/<source>/` | each response body as served, small ones packed together | only added to |
| `snapshots/<source>/<id>.json` | one fetch: every page or file, its hash, size and place | only added to |
| `tables/<source>/<table>/` | the decoded table, in Parquet | replaced when the source changes |

A snapshot lists units (pages or files), each unit names a body by its SHA-256, and the tables are decoded from those bodies:

```mermaid
erDiagram
    SOURCE ||--o{ SNAPSHOT : "is fetched as"
    SNAPSHOT ||--|{ UNIT : "lists"
    BODY ||--o{ UNIT : "holds"
    SNAPSHOT ||--o{ TABLE : "is decoded into"
    SOURCE {
        string id
        string kind
        string licence
    }
    SNAPSHOT {
        string snapshot_id
        string parent
        timestamp fetched_at
    }
    UNIT {
        string unit_id
        string sha256
        int byte_count
    }
    BODY {
        string sha256
        bytes body
    }
    TABLE {
        string resource
        rows rows
    }
```

## Metadata

A source table has the publisher's columns, and a little that minetl adds so that the file explains itself.

`geometry_wkb` is in the published tables. The rest is written by the code since 29 December 2026, and a published table gains it when its
source is next decoded.

| Name | Where | Says |
|---|---|---|
| `geometry_wkb` | a column | the geometry as WKB (well-known binary), whatever form the publisher used |
| `minetl.crs` | file metadata | the coordinate reference system of the geometry, as an EPSG code such as `EPSG:4283`. Absent when it is not known, or when each row states its own |
| `geo` | file metadata | the same in the [GeoParquet](https://geoparquet.org) standard, which DuckDB, GDAL and GeoPandas read by themselves |
| `minetl.key_column` | file metadata | the column that tells one row from another |
| `minetl.key_from` | file metadata | `stated` by the publisher's service, `found` by minetl to be filled and distinct on every row, or `none` |
| `minetl_row_hash` | last column | a hash of the row's filled cells, the same for as long as the row says the same. Two equal rows have one hash |
| `minetl.added` | metadata of a column | minetl added this column; every other is the publisher's |
| `alias`, `description`, `codes` | metadata of a column | the publisher's own words for it, where its service gives them |

The geometry is in the reference system that the entry names. Where a service offers several, that one is asked for; a file that states
another is refused. Only points built from a file's coordinate columns may be reprojected to it, and those columns stay as served. A `found` key is what the
rows show today: the publisher has promised nothing, and a later fetch can break it.

```sql
SELECT decode(key) AS name, decode(value) AS says
FROM parquet_kv_metadata('hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-00000.parquet')
WHERE decode(key) LIKE 'minetl.%';
```

DuckDB gives `geometry_wkb` as bytes; `ST_GeomFromWKB(geometry_wkb)`, of its spatial extension, makes it a geometry.
The rows are in the order the publisher served, or by the id of its service; `file_row_number` numbers them. DuckDB does not show
the metadata of a column: read it with `pyarrow.parquet.read_schema`.

## Unify

The tables of `minetl-facets`, as published today. This is the first version, so this section only names them. The design that
replaces them is on the [Unify](ontology.md) page.

| Table | One row is |
|---|---|
| `statement` | one value that a source states about a site, with the record and column it came from |
| `site` | one mine, prospect or mineral occurrence, with the best-ranked value of each attribute |
| `site_member`, `site_alias`, `site_conflict` | which records make up a site, its other ids, and where sources disagree |
| `document`, `chunk` | a report's text, and a passage of it |
| `document_extent`, `site_document` | the area a report covers, and the sites it concerns |
| `run` | one attempt on a source |
| `catalog_*` | the sources, tables, columns, mappings and connectors, described as data |

## Lineage

In `site`, each attribute has companion columns that say where its value came from. Together they are the value's lineage.

| Column | Says |
|---|---|
| `depth_m` | the value |
| `depth_m__source_id` | the source that gave it |
| `depth_m__origin` | whether the source said it, or minetl derived or inferred it |
| `depth_m__n_values` | how many statements gave a value |
| `depth_m__statement_id` | the row of `statement` with the record and column it was read from |

<!-- figure: trace -->

## Cards

Every source and every unified table has a dataset card on Hugging Face, all in one layout: what it is, whose it is
and its licence, its columns with how full each is, a query to run, and how to cite it. Cards are written from the catalogue and the
files themselves, so a number on a card is measured, never typed.

| Card | Of |
|---|---|
| `minetl-source/cards/sources/<source>.md` | a source as published: its tables and their columns |
| `minetl-facets/cards/sources/<source>.md` | what the unified tables hold of it, and its state |
| `minetl-facets/cards/facets/<table>.md` | a unified table, or one of the catalogue |

## Versions

The datasets change in place, and there are no version numbers: a version is a commit. For work that has to be repeatable, name a
commit from the dataset's history in place of the moving `main`:

```sql
SELECT count(*)
FROM 'hf://datasets/drksci/minetl-source@<commit>/tables/au_act_minocc/data/part-*.parquet';
```

## Licences

Each source keeps its publisher's licence, named in `licence` and `attribution`. Credit the publisher first, then minetl
([CITATION.cff](../../CITATION.cff)). Where no licence is stated, minetl says so and does not guess: ask the publisher before
relying on it. Publishers who want something changed or taken down can
[open an issue](https://github.com/drksci/minetl/issues/new/choose).
