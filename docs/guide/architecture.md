# Architecture

minetl is one Python program and two public datasets. The program reads publishers, keeps what they serve, works out tables
from it and sends both to the **lake**: open files that anyone can read. Hugging Face is one
place for a lake, and the one that the live minetl uses. A folder and S3 storage are [being added](roadmap.md). No server has to stay up, and no database holds the truth: the published files do.

## Context

```mermaid
flowchart TB
    publishers["<b>Publishers</b><br/>geological surveys, mining<br/>agencies, data portals"]
    maintainer(["<b>Maintainer</b><br/>catalogue, corrections"])
    minetl["<b>minetl</b><br/>fetches, keeps, decodes,<br/>links and publishes"]
    lake[("<b>Lake</b><br/>source tables,<br/>unified tables")]
    readers(["<b>Readers</b><br/>apps, SQL, notebooks"])
    maintainer -->|"entries, by pull request"| minetl
    publishers -->|"what they serve"| minetl
    minetl -->|"files, in commits"| lake
    maintainer -->|"corrections, as a list"| lake
    lake -->|"read, without an account"| readers
```

How a request finds its data, and what fills a gap, is in [loading](loading.md). Applications are not part of minetl. They read the datasets like anyone else, and live in repositories of their own.

## Layers

```mermaid
flowchart TB
    subgraph l1 ["1. Source layer: built"]
        direction LR
        fetch["Fetch"] --> keep["Keep as served"] --> decode["Decode into the<br/>publisher's columns"]
    end
    subgraph l2 ["2. Unify layer: being redesigned"]
        direction LR
        map["Express in<br/>one vocabulary"] --> match["Match records<br/>of one site"] --> best["Pick a value,<br/>keep the others"]
    end
    subgraph l3 ["3. Above it: a first version, on hold"]
        direction LR
        docs["Text of reports"] --> links["Links from reports<br/>to sites"] --> app["Tables made<br/>for the atlas"]
    end
    l1 --> l2 --> l3
```

Parts of layers 2 and 3 were built early and are on hold. From here on, each layer is finished before the next one starts.

A layer is made from the one below it, and can be made again. (Sites also read their own previous rows, so that their ids stay
the same.) Only the bodies a publisher served cannot be made again, so those are never rewritten, nor deleted from the dataset.

| Layer | Its rule | Read on |
|---|---|---|
| Source | changes nothing the publisher said | [Pipeline](pipeline.md) |
| Unify | every value says which source it came from | [Schema](schema.md#unify) |
| Above | made for a use; can be thrown away and made again | [Roadmap](roadmap.md) |

## Sequence

```mermaid
sequenceDiagram
    autonumber
    participant R as runner
    participant L as landing
    participant E as engine (CocoIndex)
    participant K as connector
    participant P as Publisher
    participant S as store
    participant H as lake
    R->>R: which sources are due?
    R->>L: land this source
    L->>K: has it changed?
    K->>P: a small request
    Note over L: Reliably the same? Stop here.
    L->>E: go through its units
    loop each page or file not yet finished
        E->>K: fetch it
        K->>P: polite requests
        P-->>K: the body
        E->>L: hold it, under its SHA-256
    end
    L->>L: did all of it arrive?
    L->>S: the bodies, then the snapshot
    R->>E: decode the stored bodies
    E->>S: tables
    R->>H: raw, then tables, then snapshots
```

Every request goes through landing's one client, which holds the pauses and limits. The order is what makes it safe to kill at any moment. A snapshot is written only after every body it names, and published
only after them too, so nobody can read a record of something that is not there.

## Deployment

```mermaid
flowchart TB
    subgraph gh ["GitHub"]
        direction LR
        code["Code, catalogue,<br/>requirements, docs"]
        site["This documentation"]
        code -->|"built when they change"| site
    end
    subgraph mac ["One Mac"]
        direction LR
        state[("CocoIndex state:<br/>a cache, can be deleted")] <--> run["The runner"]
        run <--> disk[("Its store:<br/>bodies, snapshots, tables")]
    end
    subgraph lake ["Lake: Hugging Face, for the live minetl"]
        direction LR
        source[("minetl-source")]
        facets[("minetl-facets")]
    end
    gh --> mac --> lake
```

The Mac's store is a working copy. When it passes 50 GB, raw files that are already published are deleted from it, and read back
from the lake when they are needed. What a publisher's terms keep from being published exists only on the Mac. The design
allows other machines, but one is all it runs on today.

## Stack

| Part | Uses | Because |
|---|---|---|
| Incremental fetching | [CocoIndex](https://cocoindex.io) | it remembers what was done, so a killed run goes on ([ADR 0009](../minetl/rebuild/adr/0009-fetching-inside-cocoindex.md)) |
| Tables | Parquet, DuckDB | open, and readable over the web without a server |
| The lake, and its versions | Hugging Face datasets | free to read, and a commit is a version ([ADR 0004](../minetl/rebuild/adr/0004-publish-check-and-versions.md)) |
| Settings and checks on them | YAML, Pydantic | a misspelt option fails before a request is made |
| Requirements | [OpenSpec](https://openspec.dev) | each change states what it promises before it is built |

## Tradeoffs

| Choice | Gives | Costs |
|---|---|---|
| Keep what was served, byte for byte | anything can be made again, and checked against the original | storage |
| The published files are the only memory | no separate database to keep, back up or migrate | what may not be published exists only on the Mac |
| A source is settings, not code | a new source needs no release of new code paths | a connector has to foresee a protocol's variations |
| A program that exits, not a service | nothing to keep alive, patch or guard | data is as fresh as the last run |
| Rebuild and replace, never migrate | no old formats to support | readers who need a fixed version name its commit |

The reasons are written out in the [decision records](../minetl/rebuild/adr), and the whole design is in
[PLAN.md](../minetl/rebuild/PLAN.md).

## Quality

```mermaid
flowchart LR
    spec["<b>Requirement</b><br/>openspec/specs"] --> test["<b>Test</b><br/>on a publisher's<br/>recorded answers"]
    test --> gate["<b>Gate</b><br/>the fast tests, types, lint,<br/>on the exact merge"]
    gate --> check["<b>Live check</b><br/>one small request"]
    check --> verify["<b>Verify</b><br/>published bytes<br/>against ours"]
```

Tests run the production path on answers recorded from real publishers, with the network off. The full gate runs on the
maintainer's Mac before each merge. GitHub runs the checks of this documentation.
