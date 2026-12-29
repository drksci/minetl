# Runs

`python -m minetl.runner run` does the whole job: it works out what is due, fetches it, decodes it and publishes what changed.
Nothing has to be remembered between runs beyond what is in the store.

> **Today a run is started by hand, on one machine.** Nothing is scheduled.

## Order

<!-- figure: run -->

- **Fair order.** Sources that were never fetched come first, then those tried longest ago. One that keeps failing is tried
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

Every state. A source is in one at a time.

| State | Means | What moves it on |
|---|---|---|
| `not filled` | cannot be read, with the [reason](catalogue.md#reasons) | a change at the publisher, or a decision |
| `on demand` | read when asked for; nothing is stored | nothing: it is meant to be so |
| `waiting` | needs another source or a setting first | that source or setting |
| `no reader` | no connector for it yet | writing one |
| `held` | something changed that a person should look at | `run <source> --accept <source>` |
| `failing` | the last try failed; the last good copy stays published | the next run, or a person after a day |
| `due` | the next run asks for it or publishes it | the next run |
| `live` | stored, published and not yet due again | time |
| `stored` | on our machine: its terms keep it here, or publication was not checked | a run, or nothing where its terms keep it |

## Holds

A hold is for a change that may be right, but that a program should not decide. The source keeps its last good data, and `status`
says why it is held and how to release it.

| Held because | `run <source> --accept <source>` does |
|---|---|
| the fetch was far smaller, or listed nothing | fetches the source again and takes what comes |
| the publisher's licence text says something new | fetches the source again and takes the new text as the one to compare with |
| a column that is used is gone, or has another type | builds the unified tables without it. Mending the mapping releases it too |
| many site ids would disappear (`site`) | publishes the unified tables without them. Those that only a [withdrawn](write.md#withdrawal) source named are not counted |

Without the first name, everything else that is due runs too. Accepting works once. If the same thing happens again, the source is held again. Accepting
releases only what the last hold found: a second reason that is found on the way holds the source again, and `status` then names both. What was
accepted stays accepted when the publisher then does not answer.

## Failures

Each failure has one of five classes, which are what `status` and the public [state of each source](data.md) show.

| Class | Means | Tried again by itself |
|---|---|---|
| `transient` | no answer, or a temporary error | yes, within the request and on later runs |
| `refused` | the publisher refused, after [every step](read.md#refusals) | on later runs, less and less often |
| `changed_shape` | the answer is not what it used to be | on later runs; a person should look |
| `invalid` | the entry, or something it needs here, cannot be used | on later runs; a person has to mend it |
| `resource` | a limit on memory, disk, time or size was reached | on later runs; a larger source may need another mode |

What a failure never does is lose published data:

- **One source fails alone.** The others go on, and it is asked less and less often.
- **A killed run** is made good by the next, which asks only for what had not arrived.
- **A damaged file** in the store is found by hashing it again and comparing with its record. The next fetch puts it back, if the publisher still serves the same.
- **A full disk** stops a run before it starts.
- **Hugging Face is busy or away:** publishing pauses, fetching goes on, and what was not sent goes later.

## Diagnosis

```sh
python -m minetl.runner check au_act_minocc
python -m minetl.runner probe --compare au_act_minocc
```

`check <source>` reads one record and says whether the source still works: the publisher answers, a page arrives, it can be read, a
row comes out, and the key column is there. It stores nothing.

`probe --compare <source>` asks the same address with our client and with an ordinary headless browser, after a control site that must
answer both.

| Our client | The browser | Then |
|---|---|---|
| served | | it works |
| not served | served | our client is at fault, and is mended |
| no answer | no answer | the server is down: try another day |
| refused | refused | the source is blocked, and what happens is [a decision](principles.md#access) |

A host that keeps failing is left alone for a day by `check`, `land`, `add`, `discover` and `probe`. `run` keeps its own count, for each
source.

## Rehearsal

| Command | Does |
|---|---|
| `run --dry-run` | says what would be done; asks and writes nothing |
| `run --no-publish` | fetches, stores and decodes; the next run publishes |
| `run --offline` | decodes and builds from what is stored; no request at all |
| `run --rehearse` | publishes into a temporary folder, reads it back as a reader would, and removes it |
| `verify <source>` | reads a published source back without an account, and compares it with what is here |

## History

Each try of a source adds one line to the history, good or bad: when, how it ended, the class of failure, how many pages or files, rows and
bytes, how many requests and retries, and what the publisher's change marker was. The order, the waits and the states above are worked out from
that history each time. It is public too, as the table `run`, without messages that are only for us. Pages of an unfinished fetch wait in the work folder; losing them costs only requests.

## CLI

```sh
python -m minetl.runner run --dry-run     # say what is due; asks and writes nothing
python -m minetl.runner run               # do it
python -m minetl.runner status            # count the sources by state, and list what needs a person
python -m minetl.runner status --all      # a line for every source
python -m minetl.runner run au_act_minocc --accept au_act_minocc   # release a hold
```

Every option is in the [CLI](cli.md#reference).
