# Worked example: one record and one report, from source to published facet

This follows one Queensland mineral occurrence and one exploration report through the rebuild, using
every name as it will be written. Values are illustrative; the shapes are the contract. If a name reads
badly here, the name is wrong and NAMING.md changes.

## 1. Add the two sources

```console
$ minetl add https://spatial-gis.information.qld.gov.au/…/MiningResources/MapServer/12 --licence CC-BY-4.0
probed   arcgis  1 resource  key OBJECTID  watermark max_edit_date  page size 2000
drafted  catalog/sources/au.yaml#au_qld_minocc   catalog/mappings/au_qld_minocc.yaml
pinned   tests/pins/au_qld_minocc  (8 units)
next     review the mapping, then: minetl run
```

```yaml
# catalog/sources/au.yaml
au_qld_minocc:
  url: https://spatial-gis.information.qld.gov.au/…/MiningResources/MapServer/12
  licence: CC-BY-4.0
  title: Queensland mineral occurrences
  summary: Mines, prospects and mineral occurrences recorded by the Geological Survey of Queensland.
  adapter: arcgis
  resources:
    occurrence: {kind: table, media_type: application/json}
  unit: {by: oid, size: 2000}
  watermark: max_edit_date
  rate: {per_second: 2, concurrent: 2}

au_qld_gsq_reports:
  url: https://geoscience.data.qld.gov.au/api/…
  licence: CC-BY-4.0
  title: Queensland exploration reports
  summary: Company and survey reports lodged with the Geological Survey of Queensland.
  adapter: ckan
  resources:
    report: {kind: table, media_type: application/json}
    file:   {kind: files, media_type: application/pdf}
  unit: {by: package}
  watermark: metadata_modified
  completion: all
  params:
    bbox: {type: bbox, sql: "SELECT ST_Extent_Agg(geom) FROM facets.site WHERE source = 'au_qld_minocc'"}
```

The mapping is the one part a person writes: publisher's **column** to **property**.

```yaml
# catalog/mappings/au_qld_minocc.yaml
resource: occurrence
facet: site
properties:
  name:   {column: SITE_NAME}
  status: {column: STATUS, values: {Abandoned: abandoned, Operating: operating}}
  geom:   {columns: [LONGITUDE, LATITUDE], crs: EPSG:4283}
```

## 2. Run

```console
$ minetl run
plan     2 sources due; 9 units to fetch; 3 documents to parse; cost 0.00 usd
fetch    au_qld_minocc 8 units   au_qld_gsq_reports 1 unit, 3 files
produce  site 14,203 rows   document 3   page 212   chunk 640   mention_coordinate 57   site_document 9
publish  minetl-source 2026-12-23.1   minetl-facets 2026-12-23.1
```

A second `minetl run` prints `plan  nothing to do`.

## 3. Where it went

```
drksci/minetl-source
  raw/au_qld_minocc/k3v9q2…-00000.parquet               the unit bodies as served, packed
  raw/au_qld_gsq_reports/p7d4m1…-00000.parquet
  blobs/8c/8c21…5e.pdf                                  the report itself
  tables/au_qld_minocc/occurrence/v1/part-00000.parquet the publisher's own columns
  snapshots/au_qld_minocc/k3v9q2….json                  what was fetched, from what parameters
  blob/v1/au_qld_gsq_reports/part-00000.parquet         one row per blob: what it is, where from
  editions/2026-12-23.1.json   current.json   README.md

drksci/minetl-facets
  facets/site/v1/au_qld_minocc/part-00000.parquet
  facets/document/v1/au_qld_gsq_reports/part-00000.parquet
  facets/page/v1/au_qld_gsq_reports/part-00000.parquet
  facets/chunk/v1/au_qld_gsq_reports/part-00000.parquet
  facets/mention_coordinate/v1/au_qld_gsq_reports/part-00000.parquet
  facets/site_document/v1/au_qld_gsq_reports/part-00000.parquet     a link facet
  cards/sources/au_qld_minocc.md   cards/facets/site.md
  editions/2026-12-23.1.json   current.json   README.md
```

The unit is `au_qld_minocc/occurrence/oid:0-1999`. The site row:

| id | name | status | source | licence | origin | producer | producer_version | unit_id | row_hash | row_status |
|---|---|---|---|---|---|---|---|---|---|---|
| `urn:minetl:site:AMA-WK4JR4EB2O` | Example Mine | abandoned | au_qld_minocc | CC-BY-4.0 | derived | site | 1 | …/oid:0-1999 | 9b1e… | current |

The link that ties the report to the site, read from page 14:

| site_id | document_id | confidence | origin | evidence |
|---|---|---|---|---|
| `urn:minetl:site:AMA-WK4JR4EB2O` | `urn:minetl:document:au/qld/gsq-reports/cr004121` | 0.94 | derived | `{page: 14, element: "b7", bbox: […], span: [112, 131]}` |

## 4. Query it

```sql
-- DuckDB, anywhere; no server
SELECT s.name, d.title, l.confidence
FROM 'hf://datasets/drksci/minetl-facets/facets/site/v1/*/*.parquet' s
JOIN 'hf://datasets/drksci/minetl-facets/facets/site_document/v1/*/part-*.parquet' l ON l.site_id = s.id
JOIN 'hf://datasets/drksci/minetl-facets/facets/document/v1/*/part-*.parquet' d ON d.id = l.document_id
WHERE s.status = 'abandoned' AND l.confidence > 0.9;
```

```python
from datasets import load_dataset
site = load_dataset("drksci/minetl-facets", "site")
```

## 5. The three cards

**Source card** (`cards/sources/au_qld_minocc.md`)

> **Queensland mineral occurrences** · `au_qld_minocc` · CC-BY-4.0 · Geological Survey of Queensland
> Mines, prospects and mineral occurrences recorded by the Geological Survey of Queensland.
>
> | Resource | Kind | Media type | Rows | Last fetched |
> |---|---|---|---|---|
> | occurrence | table | application/json | 14,203 | 2026-12-23 |
>
> | Column | → Property | Expression |
> |---|---|---|
> | SITE_NAME | site.name | as written |
> | STATUS | site.status | value map |

**Facet card** (`cards/facets/site.md`)

> **site** · v1 · 14,203 rows · one row is one mine, prospect or occurrence
> Key `id` · producer `map_site` v1 · fed by `au_qld_minocc`
>
> | Property | Type | Unit | Required | Filled | Meaning |
> |---|---|---|---|---|---|
> | <a id="name"></a>name | string | | yes | 100% | The name the publisher uses. |
> | <a id="status"></a>status | enum | | no | 87% | Operating state. Values: operating, abandoned, … |
> | <a id="geom"></a>geom | geometry | EPSG:4326 | yes | 100% | Location as published, reprojected. |
>
> `SELECT * FROM 'hf://datasets/drksci/minetl-facets/facets/site/v1/*/part-*.parquet' LIMIT 10;`

**Property card.** A property is a row of the table above with an anchor
(`cards/facets/site.md#status`). A property shared across facets by the ontology, such as `licence`, has
its own page.

## 6. When something goes wrong

```console
$ minetl status
live     minetl-facets 2026-12-23.1 (6 facets, 15,124 rows)   minetl-source 2026-12-23.1
held     au_qld_minocc        fetch under half the bytes of the last one; the last snapshot stays
         next: review, then `python -m minetl.runner fill --accept-drop au_qld_minocc`
```
