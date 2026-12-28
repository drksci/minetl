# Schema

minetl publishes a dataset for each layer: `minetl-source` holds what publishers serve, and `minetl-facets` the unified tables made from it. A value in the second can always be followed back to the first.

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

## Source

| Path in `minetl-source` | Holds | Changes |
|---|---|---|
| `raw/<source>/` | each body as served, small ones packed together | only added to |
| `snapshots/<source>/<id>.json` | one fetch: every page or file, its hash, size and place | only added to |
| `tables/<source>/<table>/` | the decoded table, in Parquet | replaced when the source changes |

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

Source data is never altered (D176): no correction, no redaction, no filtering. Reading adds a few columns of its own, such as
`geometry_wkb`, which holds the geometry in one form whatever the publisher's was.

## Unify

These are published as they are built today. **Their design is under review and will change**, so this section only names them.

```mermaid
flowchart LR
    statement["statement"] -->|says something about| site["site"]
    site -->|is made of| member["site_member"]
    site -->|is also known as| alias["site_alias"]
    site -->|sources disagree on| conflict["site_conflict"]
    site -->|is written about in| link["site_document"]
    document["document"] -->|concerns| link
    document -->|is cut into| chunk["chunk"]
    document -->|covers| extent["document_extent"]
```

| Table | One row is |
|---|---|
| `statement` | one value that a source states about a site, with the record and column it came from |
| `site` | one mine, prospect or occurrence, with the best-ranked value of each attribute |
| `site_member`, `site_alias`, `site_conflict` | which records make up a site, its other ids, and where sources disagree |
| `document`, `chunk` | a report's text, and a passage of it |
| `document_extent`, `site_document` | the area a report covers, and the sites it concerns |
| `run` | one attempt on a source |
| `blob`, `blob_origin` | a file's content, by its SHA-256, and an address at which a publisher offers a file |
| `catalog_*` | the sources, tables, columns, mappings and connectors, described as data |

## Cards

Every source and every shared table is getting a card on Hugging Face, all in one layout: what it is, whose it is and its licence,
its columns with how full each is, a query to run where there is a table, and how to cite it. Numbers are measured, never
typed.

| Card | Of |
|---|---|
| `minetl-source/cards/sources/<source>.md` | a source as published: its tables and their columns |
| `minetl-facets/cards/sources/<source>.md` | what the shared tables hold of it, and its state |
| `minetl-facets/cards/facets/<table>.md` | a shared table, or one of the catalogue |

## Reading

No account is needed.

```sql
SELECT * FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet' LIMIT 10;
```

A version is a commit. To read the data as it was, name the commit in place of `main`. Names, paths and keys are defined
in [NAMING.md](../minetl/rebuild/NAMING.md).
