# Runs

`python -m minetl.runner run` does the whole job: it works out what is due, fetches it, decodes it and publishes what changed.
Nothing has to be remembered between runs beyond what is in the store.

> **Today a run is started by hand, on one machine.** Nothing is scheduled.

## Order

```mermaid
flowchart TB
    start(["run"]) --> ready{"Alone, and room<br/>on the disk?"}
    ready -->|no| stop(["Stop, and say so"])
    ready -->|yes| repair["Finish what an earlier run left:<br/>decode, publish, unified tables"]
    repair --> any{"Anything due<br/>to fetch?"}
    any -->|no| say(["Say what needs a person"])
    subgraph pass ["One pass"]
        direction TB
        fetch["Fetch from several hosts at once,<br/>one source at a time on each"] --> decode["Decode each as it arrives"]
        decode --> gather["Publish, many sources in a commit"]
        gather --> shared["Rebuild the unified tables<br/>that changed, and publish them"]
    end
    any -->|yes| fetch
    shared --> any
```

- **Fair order.** Sources that were never fetched come first, then those fetched longest ago. One that keeps failing is tried
  less and less often.
- **Nothing twice.** A source that is not due is not asked. A table whose source did not change is not decoded, and a file that
  is already published is not sent.
- **Time limit.** One source may fetch only for [so long](settings.md#limits). What arrived is kept, and it goes on from there next time.

## States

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
| `held` | something changed that a person should look at | `run <source> --accept <source>` |
| `failing` | the last try failed; the last good copy stays published | the next run, or a person after a day |
| `due` | the next run asks for it or publishes it | the next run |
| `live` | stored, published and not yet due again | time |
| `stored` | on our machine: its terms keep it here, or publication was not checked | a run, or nothing where its terms keep it |

## Failures

| What | Then |
|---|---|
| a publisher does not answer | that source waits longer before each new try; the others go on |
| a publisher's licence text changes | that source is held, where [its answers state one](checks.md#licences) |
| a publisher changes a column that is used | that source is held, and its last good data stays published |
| Hugging Face says slow down, or is away | publishing pauses and fetching goes on; what was not sent goes later |
| the run is killed | the next one repairs what was half done and goes on |

What is checked, held and set aside is in [checks](checks.md), and how a commit is made is in [publishing](publishing.md).

## History

Each try of a source adds one line to the history, good or bad: when, how it ended, the class of failure, how many pages or files, rows and
bytes, how many requests and retries, and what the publisher's change marker was. The order, the waits and the states above are worked out from
that history each time. Pages of an unfinished fetch wait in the work folder; losing them costs only requests.

## CLI

```sh
python -m minetl.runner run --dry-run     # say what is due; asks and writes nothing
python -m minetl.runner run               # do it
python -m minetl.runner status            # count the sources by state, and list what needs a person
python -m minetl.runner status --all      # a line for every source
python -m minetl.runner run au_act_minocc --accept au_act_minocc   # release a hold
```

Every option is in the [CLI](cli.md#reference).
