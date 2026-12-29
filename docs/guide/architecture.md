# Architecture

minetl is one Python program and two public datasets. The program reads publishers, keeps what they serve, makes tables from it and
publishes both to the **repository**: open files that anyone can read. No server has to stay up, and no database holds the truth. The
published files do.

## Context

Four parties, and one direction of flow. Applications are not part of minetl: they read the repository like anyone else.

<!-- figure: context -->

The repository is on Hugging Face today, as two datasets. A folder or an S3 bucket in its place is [designed](write.md#repository).

## Layers

Each layer is made only from the one below it, so each can be thrown away and made again. Only the bytes a publisher served cannot
be made again. Those are never rewritten, and leave
the dataset only when a source is withdrawn.

<!-- figure: layers -->

| Layer | Its rule | State | Read on |
|---|---|---|---|
| Source | nothing the publisher said is changed | built | [Pipeline](#pipeline), below |
| Unify | every value says which source it came from | a first version is published; the design is being built | [Unify](ontology.md) |

## Pipeline

This is the source layer, followed for one source. It changes nothing, corrects nothing and joins nothing.

<!-- figure: pipeline -->

Three properties come from the order of these steps:

- **Incremental.** Where a publisher states an edit date or a content hash, an unchanged source costs a small request or two for each table, and nothing is downloaded. A marker
  that could miss a change, such as a row count, is never enough to skip a fetch ([how it is decided](read.md#changes)).
- **Content-addressed.** Every response body is stored under its SHA-256, a fingerprint of its bytes. The same bytes are stored
  once, and a damaged file is found by hashing it again.
- **Safe to stop.** A snapshot is written only after every body it names, and published only after them too. A run can be killed at
  any moment, and no record points to a file that is still to come. For a source whose terms keep its files from being passed on, the record is
  public and says so.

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
    participant H as repository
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

## Deployment

What happens when something fails is in [runs](runs.md#failures). There is little to deploy: a program that runs and exits, on one machine, started by hand today.

| Where | Holds | If it is lost |
|---|---|---|
| GitHub | the code, the catalogue of sources, and this documentation, which is built from it | it is cloned again |
| The machine that runs it | a working store of bodies, snapshots and tables, and CocoIndex's state | the state is a cache. Raw files are read back from the repository; tables are made again. The full run history is lost, and with it when a source may be tried again |
| The repository | both datasets, with their history | this is the copy that matters |

The working store is trimmed when it passes its [limit](settings.md#resources): raw files that are already public are deleted from
it, and read back from the repository when they are needed. Two things exist only on the machine: what a publisher's terms keep from being
published, and the full run history, of which the table `run` is a part.

## Packages

The code of this pipeline is in these packages of `src/minetl`, with one job each. The others there belong to the pipeline it replaces.

| Package | Does | Knows about |
|---|---|---|
| `runner` | the commands, the order of work, publishing | everything below |
| `engine` | runs each step, and skips what has not changed | [CocoIndex](https://cocoindex.io) |
| `landing` | fetches, stores as served, checks | connectors and the store |
| `connectors` | one class for each protocol | the protocol, and nothing else |
| `producers` | turns stored bytes into tables | the shapes of the data |
| `store` | files here and in the repository | the file system and Hugging Face |
| `contracts` | names, paths, keys and states | nothing: every package uses it |

CocoIndex runs the fetch. Each page or file is one of its components, remembered by what was asked and by the publisher's change
marker, which is what lets a killed fetch go on from where it stopped. CocoIndex never decides what is kept: `landing` alone writes raw
files and snapshots.

## Stack

| Part | Uses | Because |
|---|---|---|
| Incremental processing | [CocoIndex](https://cocoindex.io) | it remembers what was done, so only what changed is redone, and a killed run goes on |
| Tables | Parquet, DuckDB | open, and readable over the web without a server |
| The repository, and its versions | Hugging Face datasets | free to read, and a commit is a version |
| Settings, and checks on them | YAML, Pydantic | a misspelt option fails before a request is made |
| AI | Claude, behind one small interface | the model is a setting, and every answer is stored, so none is paid for twice *(being built)* |
| Requirements | [OpenSpec](https://openspec.dev) | each change states what it promises, as scenarios, before it is built |

## Quality

A promise is written down before it is built, and proven at each of five levels.

<!-- figure: quality -->

Tests run the production path on answers recorded from real publishers, with the network off. So a change that would read a
publisher differently fails before it is merged, not on a live server.

## Tradeoffs

Each choice was made for what it gives, and each has a cost that is accepted.

| Choice | Gives | Costs |
|---|---|---|
| Keep what was served, byte for byte | anything can be made again, and checked against the original | storage |
| Files, and no database | nothing to keep running, back up or migrate | what is not published exists on one machine only |
| A source is settings, not code | a new source needs no new code path | a connector has to foresee a protocol's variations |
| A program that exits, not a service | nothing to keep alive, patch or guard | data is as fresh as the last run |
| Rebuild and replace, never migrate | no old formats to support | a reader who needs a fixed version names its commit |
