# Data

minetl is used for public records of mine sites. Two datasets hold the result, as Parquet files on Hugging Face. They can be read without an
account, and without installing minetl.

> Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions, and a
> record says nothing about whether a site may be entered.

<!-- figure: datasets -->

**Coverage:** the source tables hold what each publisher in the catalogue has given so far, in many countries. The joined tables cover Australia only; other
countries follow as their columns are mapped. The counts of today are on the cards: [`minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) and
[`minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets). The [atlas](https://drksci.com/dossier/minetl) still shows an earlier edition, so its counts are lower.

## Queries

[DuckDB](https://duckdb.org) reads the files over the web:

```sql
SELECT name, status, lon, lat
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE name IS NOT NULL
LIMIT 10;
```

**Which sites are near a place?** Here, a box around Bendigo in Australia:

```sql "BETWEEN 144.2 AND 144.4" "BETWEEN -36.9 AND -36.7"
SELECT name, status, sources, lon, lat
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE lon BETWEEN 144.2 AND 144.4 AND lat BETWEEN -36.9 AND -36.7;
```

**Where do sources disagree?** For each attribute, the number of sites on which two sources say different things:

```sql "cross_source"
SELECT attribute, count(*) AS sites
FROM 'hf://datasets/drksci/minetl-facets/facets/site_conflict/**/*.parquet'
WHERE cross_source
GROUP BY attribute ORDER BY sites DESC;
```

The same works from Python with `duckdb.sql(…).df()`. A source's own table is at
`hf://datasets/drksci/minetl-source/tables/<source>/data/part-*.parquet`.

## Source

`minetl-source` has three folders for each source. Source data is never altered: no correction, no redaction, no filtering.

| Path in `minetl-source` | Holds | Changes |
|---|---|---|
| `raw/<source>/` | each response body as served, small ones packed together | only added to |
| `snapshots/<source>/<id>.json` | one fetch: every page or file, its hash, size and place | only added to |
| `tables/<source>/<table>/` | the decoded table, in Parquet | replaced when the source changes |

<!-- figure: stored -->

## Unify

`minetl-facets` holds the unified tables. What is published is a first version, and the [design that replaces it](unify.md) is being built.

| Table | One row is |
|---|---|
| `statement` | one value that a source states about a site, with the record and column it came from |
| `site` | one mine, prospect or mineral occurrence, with the best-ranked value of each attribute |
| `site_member`, `site_alias`, `site_conflict` | which records make up a site, its other ids, and where sources disagree |
| `document`, `chunk` | a report's text, and a passage of it |
| `blob` | one stored file that was found through a publisher's list, known by its SHA-256 |
| `blob_origin` | one address at which such a list offers a file, with its SHA-256 once fetched |
| `run` | one attempt on a source |
| `catalog_*` | the sources, tables, columns, mappings and connectors, described as data |

The same file at two addresses is one `blob` and two rows of `blob_origin`. An address that has not been fetched has no SHA-256, and a file's other addresses are not fetched. A single file that a source downloads by its own address, and the assets of a STAC item, have no rows in these two tables.

## Lineage

Each attribute of `site` has companion columns that say where its value came from, so any value can be traced back to the bytes a publisher served.
Take one called `depth_m`:

| Column | Type | Says |
|---|---|---|
| `depth_m` | double | the value |
| `depth_m__source_id` | string | the source that gave it |
| `depth_m__origin` | string | `source`, `curated`, `derived` or `inferred`: [what they mean](polyfill.md#provenance) |
| `depth_m__confidence` | double | how sure that is, from 0 to 1 |
| `depth_m__n_values` | integer | how many statements gave a value |
| `depth_m__statement_id` | string | the row of `statement` it was read from |

<!-- figure: trace -->

## Metadata

A source table has the publisher's columns, and a little that minetl adds so that the file explains itself. A table published before this was added
gains it when its source is next decoded.

| Name | Where | Says |
|---|---|---|
| `geometry_wkb` | a column | the geometry as WKB (well-known binary), whatever form the publisher used |
| `minetl_row_hash` | last column | a hash of the row's filled cells, the same for as long as the row says the same |
| `minetl.crs` | file metadata | the coordinate reference system of the geometry, as an EPSG code |
| `geo` | file metadata | the same in the [GeoParquet](https://geoparquet.org) standard, which DuckDB, GDAL and GeoPandas read |
| `minetl.key_column` | file metadata | the column that tells one row from another |
| `minetl.key_from` | file metadata | `stated` by the publisher, `found` by minetl, or `none` |
| `minetl.added` | metadata of a column | minetl added this column; every other is the publisher's |
| `alias`, `description`, `codes` | metadata of a column | the publisher's own words for it, where its service or its file gives them |

## Versions

The datasets change in place: a version is a commit. For work that has to be repeatable, name a commit from the dataset's history, as in
`hf://datasets/drksci/minetl-source@<commit>/…`.

## Cards

Every source and every unified table has a dataset card: what it is, whose it is and its licence, its columns with how full each is, a query to
run, and how to cite it. Cards are written from the files, so a number on a card is measured, never typed.

## Licences

Each source keeps its publisher's licence, named on its card and in the columns `licence` and `attribution`. Credit the publisher first, then minetl
([CITATION.cff](../../CITATION.cff)). Where no licence is stated, minetl says so and does not guess.

## Questions

**May I use it commercially?** That is for each publisher to say. Many allow it with credit, some forbid it, and for some no licence is stated.
Look at the card of each source you use.

**How accurate is it?** As accurate as the publishers' records, and the joins between them: [how they are made](match.md#today). Where a publisher says how far a position may be out, that is kept in
`coord_accuracy_m`. Plain slips are kept too, so look at the extremes of a column before you use it.

**Did an AI write any of this?** Not in the published table of sites. Every value was stated by a publisher, or read from the publisher's words by a
rule. A model's answer would say `inferred`.

**A record is wrong.** [Tell us](https://github.com/drksci/minetl/issues/new?template=record.yml), and tell the publisher, whose record it is.

**This is my agency's data.** [Say what should change](https://github.com/drksci/minetl/issues/new?template=publisher.yml). A source is taken
down when its publisher objects.
