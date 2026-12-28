# Using the data

Every table is Parquet on Hugging Face. It can be read without an account and without installing minetl.

> Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions,
> and a record says nothing about whether a site may be entered.

## Which dataset

```mermaid
flowchart TB
    want{"What do you need?"}
    want -->|"what one publisher says,<br/>in its own words"| source[("<b>minetl-source</b>")]
    want -->|"one record a mine,<br/>across publishers"| facets[("<b>minetl-facets</b>")]
    source --> tables["<code>tables/</code><br/>rows, ready to query"]
    source --> raw["<code>raw/</code><br/>the very bytes served"]
    facets --> site["<code>facets/site</code><br/>best value of each attribute"]
    facets --> statement["<code>facets/statement</code><br/>what every source says"]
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

## With DuckDB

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

## With Python

```python
import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
sites = duckdb.sql(f"SELECT id, name, lon, lat, coord_accuracy_m FROM '{SITES}' WHERE name IS NOT NULL").df()
```

pandas and Polars read the same `hf://` paths once `huggingface_hub` is installed.

## Following a value back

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

## A fixed version

The datasets change in place. For work that has to be repeatable, name a commit from the dataset's history in place of the
moving `main`:

```sql
SELECT count(*)
FROM 'hf://datasets/drksci/minetl-source@<commit>/tables/au_act_minocc/data/part-*.parquet';
```

## Credit and licences

Each source keeps its publisher's licence, named in `licence` and `attribution`. Credit the publisher first, then minetl
([CITATION.cff](../../CITATION.cff)). Where no licence is stated, minetl says so and does not guess: ask the publisher before
relying on it. Publishers who want something changed or taken down can
[open an issue](https://github.com/drksci/minetl/issues/new/choose).
