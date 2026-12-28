# A run

`python -m minetl.runner run` does the whole job: it works out what is due, fetches it, decodes it and publishes what changed.
Nothing has to be remembered between runs beyond what is in the store.

> **Today a run is started by hand, on the owner's iMac.** Nothing is scheduled.

## In order

```mermaid
flowchart TB
    start(["run"]) --> ready{"Alone, and room<br/>on the disk?"}
    ready -->|no| stop(["Stop, and say so"])
    ready -->|yes| repair["Finish what an earlier run left:<br/>decode, publish, shared tables"]
    repair --> any{"Anything due<br/>to fetch?"}
    any -->|no| say(["Say what needs a person"])
    subgraph pass ["One pass"]
        direction TB
        fetch["Fetch from four hosts at once,<br/>one source at a time on each"] --> decode["Decode each as it arrives"]
        decode --> gather["Publish, many sources in a commit"]
        gather --> shared["Rebuild the shared tables<br/>that changed, and publish them"]
    end
    any -->|yes| fetch
    shared --> any
```

- **Fair order.** Sources that were never fetched come first, then those fetched longest ago. One that keeps failing is tried
  less and less often.
- **Nothing twice.** A source that is not due is not asked. A table whose source did not change is not decoded, and a file that
  is already published is not sent.
- **Time limit.** One source may fetch for 45 minutes. What arrived is kept, and it goes on from there next time.

## The state of a source

`status` puts each source in exactly one state. This is the life of a source that is read and published:

```mermaid
stateDiagram-v2
    direction TB
    waiting --> due: what it needs is there
    due --> live: fetched and published
    due --> failing: the try failed
    due --> held: a change needs a person
    live --> due: time to ask again
    failing --> live: a later try works
    held --> live: a person accepts
```

Every state, in the order they are tried. The first that fits is the source's.

| State | Means | What moves it on |
|---|---|---|
| `not filled` | cannot be read, with the [reason](sources.md) | a change at the publisher, or a decision |
| `on demand` | read when asked for; nothing is stored | nothing: it is meant to be so |
| `waiting` | needs another source or a setting first | that source or setting |
| `no reader` | no connector for it yet | writing one |
| `held` | something changed that a person should look at | `run --accept <source>` |
| `failing` | the last try failed; the last good copy stays published | the next run, or a person after a day |
| `due` | the next run asks for it or publishes it | the next run |
| `live` | stored, published and not yet due again | time |
| `stored` | on our machine: its terms keep it here, or publication was not checked | a run, or nothing where its terms keep it |

## When something fails

| What | Then |
|---|---|
| a publisher does not answer | that source waits longer before each new try; the others go on |
| a publisher changes a column that is used | that source is held, and its last good data stays published |
| Hugging Face says slow down, or is away | publishing pauses and fetching goes on; what was not sent goes later |
| the run is killed | the next one repairs what was half done and goes on |

A commit carries as many sources as fit, because Hugging Face limits how often a dataset is committed to.

## Commands

| `python -m minetl.runner …` | Does |
|---|---|
| `status` | says how every source is, and what needs a person |
| `run --dry-run` | says what a run would do; asks and writes nothing |
| `run <source> --no-publish` | fetches, stores and decodes, and publishes nothing |
| `run` | everything |
| `check <source>` | one small test of whether a source still works |
| `verify <source>` | reads a published source back and compares every byte |

All commands and their options are in the [rebuild's README](../minetl/rebuild/README.md#running-it).
