# Data model

minetl publishes two datasets. One holds what publishers serve; the other holds what minetl makes from it. A value in the second
can always be followed back to the first.

```mermaid
flowchart TB
    subgraph s ["drksci/minetl-source: as published"]
        direction LR
        snap["<b>snapshots</b><br/>the record of each fetch"] -.->|names| raw[("<b>raw</b><br/>bodies as served")]
        raw --> tab["<b>tables</b><br/>the publisher's columns"]
    end
    subgraph f ["drksci/minetl-facets: made by minetl"]
        direction LR
        st["<b>statement</b><br/>one value, from one source"] --> si["<b>site</b><br/>one mine, best values"]
        cat["<b>catalog_*</b><br/>what everything is"]
        er["<b>errata</b><br/>corrections"]
    end
    s --> f
```

## The source tables

| Path in `minetl-source` | Holds | Changes |
|---|---|---|
| `raw/<source>/` | each body as served, small ones packed together | only added to |
| `snapshots/<source>/<id>.json` | one fetch: every page or file, its hash, size and place | only added to |
| `tables/<source>/<table>/` | the decoded table, in Parquet | replaced when the source changes |

```mermaid
erDiagram
    SOURCE ||--o{ SNAPSHOT : "is fetched as"
    SNAPSHOT ||--|{ UNIT : "lists"
    UNIT }o--|| BODY : "is held in"
    SNAPSHOT ||--o{ TABLE : "is decoded into"
    SOURCE {
        string id "au_qld_minocc"
        string kind "arcgis"
        string licence "CC-BY-4.0"
    }
    SNAPSHOT {
        string snapshot_id
        string parent "the fetch before"
        timestamp fetched_at
    }
    UNIT {
        string unit_id "a page or a file"
        string sha256
        int byte_count
    }
    BODY {
        string sha256 "its name"
        bytes body "as served"
    }
    TABLE {
        string resource "data"
        rows rows "publisher's columns"
    }
```

Source data is never altered (D176): no correction, no redaction, no filtering. Reading adds a few columns of its own, such as
`geometry_wkb`, which holds the geometry in one form whatever the publisher's was.

## The shared tables

These are published as they are built today. **Their design is under review and will change**, so this section only names them.

```mermaid
erDiagram
    STATEMENT }o--|| SITE : "says something about"
    SITE ||--|{ SITE_MEMBER : "is made of"
    SITE ||--o{ SITE_ALIAS : "is also known as"
    SITE ||--o{ SITE_CONFLICT : "sources disagree on"
    SITE ||--o{ SITE_DOCUMENT : "is written about in"
    DOCUMENT ||--o{ SITE_DOCUMENT : "concerns"
    DOCUMENT ||--o{ CHUNK : "is cut into"
    DOCUMENT_EXTENT }o--|| DOCUMENT : "covers an area"
```

| Table | One row is |
|---|---|
| `statement` | one value that a source states about a site, with the record and column it came from |
| `site` | one mine, prospect or occurrence, with the best-ranked value of each attribute |
| `site_member`, `site_alias`, `site_conflict` | which records make up a site, its other ids, and where sources disagree |
| `document`, `chunk` | a report's text, and a passage of it |
| `document_extent`, `site_document` | the area a report covers, and the sites it concerns |
| `run` | one attempt on a source |
| `catalog_*` | the sources, tables, columns, mappings and connectors, described as data |

## Cards

Every source and every shared table has a card on Hugging Face, all in one layout: what it is, whose it is and its licence,
its columns with how full each is, a query to run where there is a table, and how to cite it. Numbers are measured, never
typed.

| Card | Of |
|---|---|
| `minetl-source/cards/sources/<source>.md` | a source as published: its tables and their columns |
| `minetl-facets/cards/sources/<source>.md` | what the shared tables hold of it, and its state |
| `minetl-facets/cards/facets/<table>.md` | a shared table, or one of the catalogue |

## Reading it

No account is needed.

```sql
SELECT * FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet' LIMIT 10;
```

A version is a commit. To read the data as it was, name the commit in place of `main`. Names, paths and keys are defined
in [NAMING.md](../minetl/rebuild/NAMING.md).
