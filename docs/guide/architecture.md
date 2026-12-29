# Architecture

minetl is one Python program and two public datasets. The program reads publishers, keeps what they serve, makes tables from it and
publishes both to the **lake**: open files that anyone can read. No server has to stay up, and no database holds the truth. The
published files do.

## Context

Four parties, and one direction of flow. Applications are not part of minetl: they read the lake like anyone else. A small service
in front of the lake, for applications, is [designed and not built](serve.md).

<!-- figure: context -->

The lake is on Hugging Face today, as two datasets. A folder or an S3 bucket in its place is [designed](publishing.md#lake).

## Layers

Each layer is made only from the one below it, so each can be thrown away and made again. Only the bytes a publisher served cannot
be made again. Those are never rewritten, and leave
the dataset only when a source is withdrawn.

<!-- figure: layers -->

| Layer | Its rule | State | Read on |
|---|---|---|---|
| Source | nothing the publisher said is changed | built | [Pipeline](#pipeline), below |
| Unify | every value says which source it came from | a first version is published; the design is being built | [Unify](unify.md) |
| Serve | an answer adds nothing and starts nothing | designed, not built | [Serve](serve.md) |

## Pipeline

This is the source layer, followed for one source. It changes nothing, corrects nothing and joins nothing.

<!-- figure: pipeline -->

Three properties come from the order of these steps:

- **Incremental.** Where a publisher states an edit date or a content hash, an unchanged source costs one small request. A marker
  that could miss a change, such as a row count, is never enough to skip a fetch ([how it is decided](fetching.md#changes)).
- **Content-addressed.** Every response body is stored under its SHA-256, a fingerprint of its bytes. The same bytes are stored
  once, and a damaged file is found by its name.
- **Safe to stop.** A snapshot is written only after every body it names, and published only after them too. A run can be killed at
  any moment, and nobody can read a record of something that is not there.

## Sequence

The same steps, as calls between the parts of the program. Every request goes through one HTTP client, which holds the pauses and
limits for each host.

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

## Packages

The code is in `src/minetl`, in six packages with one job each. A package uses only those below it in this table.

| Package | Does | Knows about |
|---|---|---|
| `runner` | the commands, the order of work, publishing | everything below |
| `engine` | runs each step, and skips what has not changed | [CocoIndex](https://cocoindex.io): the only package that does |
| `landing` | fetches, stores as served, checks | connectors and the store |
| `connectors` | one class for each protocol | the protocol, and nothing else |
| `store` | files here and in the lake | the file system and Hugging Face |
| `contracts` | names, paths, keys and states | nothing: every package uses it |

CocoIndex runs the fetch. Each page or file is one of its components, remembered by what was asked and by the publisher's change
marker, which is what lets a killed fetch go on from where it stopped. CocoIndex never decides what is kept: `landing` alone writes to
the store.

## Resilience

Failure is the normal case with hundreds of servers that are not ours. Each kind has one stated outcome, and none of them loses
published data.

| If | Then |
|---|---|
| a run is killed | the next one goes on, and asks only for what had not arrived |
| a publisher sends part of a table | the fetch is refused, and the last good copy stays |
| one page or file cannot be read | it is [quarantined](checks.md#quarantine), and the last readable one stays current |
| a column that the unified tables read disappears (schema drift) | the source is [held](checks.md#holds) until a person accepts it |
| a stored file is damaged | the run that reads it fails by name, and the next fetch puts it back |
| the disk is nearly full | a run does not start; each fetch has a limit on what may wait on disk |
| one source fails | only that source fails |

## Deployment

There is little to deploy: a program that runs and exits, on one machine, started by hand today.

| Where | Holds | If it is lost |
|---|---|---|
| GitHub | the code, the catalogue of sources, and this documentation, which is built from the repository | it is cloned again |
| The machine that runs it | a working store of bodies, snapshots and tables, and CocoIndex's state | the state is a cache; the store is read back from the lake |
| The lake | both datasets, with their history | this is the copy that matters |

The working store is trimmed when it passes its [limit](settings.md#resources): raw files that are already public are deleted from
it, and read back from the lake when they are needed. One thing exists only on the machine: what a publisher's terms keep from being
published.

## Stack

| Part | Uses | Because |
|---|---|---|
| Incremental processing | [CocoIndex](https://cocoindex.io) | it remembers what was done, so only what changed is redone, and a killed run goes on |
| Tables | Parquet, GeoParquet, DuckDB | open, and readable over the web without a server |
| The lake, and its versions | Hugging Face datasets | free to read, and a commit is a version |
| Settings, and checks on them | YAML, Pydantic | a misspelt option fails before a request is made |
| Requirements | [OpenSpec](https://openspec.dev) | each change states what it promises, as scenarios, before it is built |

## Tradeoffs

Each choice was made for what it gives, and each has a cost that is accepted.

| Choice | Gives | Costs |
|---|---|---|
| Keep what was served, byte for byte | anything can be made again, and checked against the original | storage |
| The published files are the only memory | no separate database to keep, back up or migrate | what may not be published exists on one machine only |
| A source is settings, not code | a new source needs no new code path | a connector has to foresee a protocol's variations |
| A program that exits, not a service | nothing to keep alive, patch or guard | data is as fresh as the last run; an application that needs one small answer waits for the [serve layer](serve.md), which is designed to hold no data of its own |
| Rebuild and replace, never migrate | no old formats to support | a reader who needs a fixed version names its commit |

## Quality

A promise is written down before it is built, and proven at each of five levels.

<!-- figure: quality -->

Tests run the production path on answers recorded from real publishers, with the network off. So a change that would read a
publisher differently fails before it is merged, not on a live server.
