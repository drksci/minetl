# Source layer

The source layer takes what a publisher serves, keeps it exactly as served, and decodes it into tables in the publisher's
own columns. It changes nothing, corrects nothing and joins nothing.

## One source, end to end

```mermaid
flowchart TB
    entry["<b>Catalogue entry</b><br/>address, connector, options, licence"] --> ask{"Changed since<br/>last time?"}
    ask -->|no| done(["Nothing to do"])
    ask -->|yes, or cannot tell| get["<b>Fetch</b> each page or file"]
    get --> check{"All of it<br/>arrived?"}
    check -->|no| keep(["Last good copy stays;<br/>tried again later"])
    subgraph store ["Our store"]
        direction LR
        raw[("<b>Raw</b><br/>as served")] --> snapshot["<b>Snapshot</b><br/>record of this fetch"] --> tables["<b>Tables</b><br/>publisher's columns"]
    end
    check -->|yes| raw
    tables --> hub[("Hugging Face<br/>minetl-source")]
```

1. **The catalogue says what to read.** Each source is one entry in [`catalog/sources`](../../catalog/sources): its address, its
   [connector](connectors.md), that connector's options, how often it changes, and its licence.
2. **Ask whether it changed.** Where a publisher states an edit date or a content hash, an unchanged source costs one small
   request. A marker that could miss a change, such as a row count, is never enough to skip a fetch
   ([how it is decided](fetching.md#whether-it-changed)).
3. **Fetch it.** Pages or files, through one shared client.
4. **Check that it is whole.** Where the publisher gives a count, a fetch that comes up short is refused. So is one far smaller
   than the last. The last good copy stays.
5. **Store it as served.** Every body is kept under its SHA-256. Bodies are only added, never rewritten.
6. **Record the fetch.** A snapshot lists each page or file with its hash and size. It is written last, so a snapshot never names
   something that is not there.
7. **Decode it.** The tables are made from the stored bodies with no request, so they can be made again at any time.
8. **Publish it.** Raw files first, then tables, then snapshots ([publishing](publishing.md)).

## The parts

```mermaid
flowchart TB
    subgraph rebuild ["src/minetl"]
        runner["<b>runner</b><br/>commands, order, publishing"]
        engine["<b>engine</b><br/>the only code that knows CocoIndex"]
        landing["<b>landing</b><br/>fetch, store as served, check"]
        connectors["<b>connectors</b><br/>one class for each protocol"]
        store["<b>store</b><br/>files here and on Hugging Face"]
        contracts["<b>contracts</b><br/>names, paths, keys, states:<br/>all of them use it"]
    end
    runner --> engine
    runner --> landing
    engine --> landing
    landing --> connectors
    landing --> store
    runner --> store
```

[CocoIndex](https://cocoindex.io) runs the fetch. Each page or file is one of its components, remembered by what was asked and by
the publisher's change marker. That is what lets a fetch that was killed go on from where it stopped. CocoIndex never
decides what is kept: `landing` alone writes to the store ([ADR 0009](../minetl/rebuild/adr/0009-fetching-inside-cocoindex.md)).

## Asking politely

Publishers' servers are slow, shared and not ours. Every request goes through one client, so every connector behaves alike.

```mermaid
flowchart TB
    request["A request"] --> wait["Wait this host's turn:<br/>one at a time, with a pause"]
    wait --> send["Send"]
    send -->|answered| body(["Use it"])
    send -->|busy, server error,<br/>cut connection| retry["Wait longer each time,<br/>or as long as it says"]
    retry -->|tries left| send
    retry -->|none left| fail(["Failed for now;<br/>tried on a later run"])
    send -->|refused| chrome["Ask with an ordinary headless<br/>browser, which says what it is"]
    chrome -->|served| body
    chrome -->|refused| refused(["Refused: the source is<br/>left for this run"])
```

- TLS certificates are always verified. A few listed servers leave out a public intermediate certificate, and minetl
  supplies it for those hosts alone (D179).
- It never solves a CAPTCHA, logs in, or uses credentials found in a site's code.
- A block stands unless the owner decides otherwise for that source (D175).

Every step of a refusal is in [fetching](fetching.md#when-we-are-refused), and the rules are in the [policies](policies.md#access).

## What is kept

| `storage` | Kept | For |
|---|---|---|
| `keep` | every body, and the tables made from it | most sources |
| `reference` | the publisher's listing: address, size and version of each item, not the items | imagery, map tiles, very large files |
| `never` | nothing; it is read when asked for | what is only passed through |

An entry can choose among the modes its connector supports. A source whose terms rule out passing it on stays on our
machine, and only the record of the fetch is published.

## What it protects against

| If | Then |
|---|---|
| a run is killed | the next one goes on, and asks only for what had not arrived |
| a publisher sends part of a table | the fetch is refused, and the last good copy stays |
| one page or file cannot be read | it is set aside, and the last readable one stays current |
| a column that the shared tables read disappears | the source is held until a person accepts it |
| a stored file is damaged | the run that reads it fails by name, and the next fetch puts it back |
| the disk is nearly full | a run does not start; each fetch has a limit on what may wait on disk |
| one source fails | only that source fails |

The requirements behind this page are in [`openspec/specs/landing`](../../openspec/specs/landing/spec.md).
