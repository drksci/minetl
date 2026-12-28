# Concepts

Governments publish a great deal about mines, each agency in its own way. minetl brings it together without changing what any of them said.

```mermaid
flowchart LR
    publishers["<b>Publishers</b>"] --> minetl["<b>minetl</b>"] --> data[("<b>Open data</b>")]
```

Four ideas explain the rest.

## Collect

Each thing a publisher offers is a **source**. A **connector** knows how to read one kind of server, so many sources share one.

```mermaid
flowchart LR
    a["Queensland"] --> arcgis["<b>One connector</b>"]
    b["Ontario"] --> arcgis
    c["Ireland"] --> arcgis
    arcgis --> tables[("Tables")]
```

## Keep

What arrives is stored exactly as it was served. Tables are made from that copy, so they can always be made again.

```mermaid
flowchart LR
    served["As served"] -->|kept for good| copy[("<b>Our copy</b>")] -->|made again<br/>at any time| table["Table"]
```

## Join

Several agencies often record the same mine. Their records become one **site**, and where they disagree, each answer is kept.

```mermaid
flowchart LR
    one["Agency A:<br/>42 m deep"] --> site["<b>One site</b>"]
    two["Agency B:<br/>45 m deep"] --> site
    site --> both["Best value,<br/>and both answers"]
```

This step has a first version and is [being redesigned](roadmap.md).

## Trace

Any value can be followed back to the publisher that said it, and to the very bytes they sent.

```mermaid
flowchart LR
    value["<b>A value</b>"] --> record["The record"] --> bytes["The bytes<br/>served"] --> who["The publisher"]
```

Next: [use the data](data.md), see the [architecture](architecture.md), or look a word up in the [glossary](glossary.md).
