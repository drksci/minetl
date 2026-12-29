# Concepts

Governments publish a great deal about mines, each agency in its own way. minetl brings it together in two layers.

```mermaid
flowchart LR
    publishers["Publishers"] --> source["<b>Source</b><br/>what each one said"] --> unify["<b>Unify</b><br/>one vocabulary,<br/>one record a site"]
```

| | Source | Unify |
|---|---|---|
| Holds | what each publisher served, and it as tables | the same facts on one model |
| Words and units | the publisher's own | shared by all |
| One mine in three registers | three rows, in three tables | one site, with what each said |
| Changes a value | never | converts it, in a table of its own, and names the source |
| Dataset | [`minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | [`minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) |
| State | built | a first version, [being redesigned](roadmap.md) |

Use the source layer for one publisher's data as it is, and the unify layer to ask one question of them all.

## Source

Each thing a publisher offers is a **source**. A **connector** knows how to read one kind of server, so many sources share one.

```mermaid
flowchart LR
    a["Queensland"] --> arcgis["<b>One connector</b>"]
    b["Ontario"] --> arcgis
    c["Ireland"] --> arcgis
    arcgis --> tables[("A table for each")]
```

What arrives is stored exactly as it was served. Tables are made from that copy, so they can always be made again.

```mermaid
flowchart LR
    served["As served"] -->|kept for good| copy[("<b>Our copy</b>")] -->|made again<br/>at any time| table["Table"]
```

## Unify

A **mapping** says what each publisher's column means in the shared vocabulary: `DEPTH_FT` is a depth, in feet.

<!-- figure: mapping -->

Then records of the same mine become one **site**. Where sources disagree, each answer is kept.

<!-- figure: unify -->

## Trace

Any unified value can be followed back to the publisher that said it, and to the very bytes they sent.

<!-- figure: trace -->

Next: [the problems](cases.md) this answers, how to [use the data](data.md), see the [architecture](architecture.md) and how data is [loaded](loading.md), or look a word up in the [glossary](glossary.md).
