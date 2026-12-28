# Policies

A policy says what is loaded, when, how much and in what order. It is written as data, so nobody has to start a backfill by hand and no code
names a source.

```mermaid
flowchart LR
    policy["<b>Policy</b><br/>what we want"] --> compare{"What is<br/>missing?"}
    have["<b>State</b><br/>what we have"] --> compare
    compare --> work["<b>Work</b><br/>in a fair order"] --> have
```

Each run works out what is missing again, from the policies and from what is stored. There is no queue to lose or repair: a run that was killed is
made good by the next.

| Level | Decides for | State |
|---|---|---|
| [Source](#modes) | a whole source, or which of its files | built |
| [Record](#rules) | one record or value, such as "read the reports of the 25 deepest sites" | designed, not built |

## Modes

The [catalogue entry](catalogue.md) chooses how a source is loaded.

```mermaid
flowchart TB
    entry["<b>Catalogue entry</b>"] --> read{"Is it read<br/>at all?"}
    read -->|not_filled| none(["<b>Not read</b><br/>listed, with why"])
    read -->|yes| storage{"What is<br/>kept?"}
    storage -->|never| demand(["<b>On demand</b><br/>read when asked for"])
    storage -->|reference| listing(["<b>Listing</b><br/>address, size, version"])
    storage -->|keep| many{"One table,<br/>or many files?"}
    many -->|table| whole(["<b>Whole</b><br/>all of it, or nothing"])
    many -->|files| slices(["<b>Backfill</b><br/>a slice each run"])
```

| Mode | Takes | Used for |
|---|---|---|
| Whole | every page or document, recorded only when all of it came | most sources |
| Backfill | files, in the order the entry chooses, for up to 45 minutes a turn, until none is left | scanned reports, elevation and image files |
| Listing | what the publisher says it has, not the items | map tiles, very large files |
| On demand | nothing until someone asks, and then nothing is stored | what is only passed through; no source uses it today |
| Sample | the first pages, with `land --units`; never published | trying a source out |
| Supplied | a file the owner gave us, named by its SHA-256 | what a program cannot fetch |

## Settings

| To decide | Set | Without it |
|---|---|---|
| how often to ask | `cadence`: `always`, `daily`, `weekly`, `monthly`, `semi-annual`, `annual`, `one-off`, `frozen` | weekly |
| what is kept | `storage`: `keep`, `reference`, `never` | what its connector does by default |
| which files, and in what order | `options.select`: `near`, `has`, `within_km` | every file, by its id |
| the largest file to take | `options.max_bytes` | 256 MiB |
| how hard to try | `backoff` | the [usual waits](settings.md#retries) |
| what must be there first | `waits_for`, or the source in `options.from` | nothing |
| never to read it | `not_filled`, with the reason | it is read |
| never to publish it | `redistribute: no` | it is published |

Every setting is in [settings](settings.md#sources).

This one backfills the reports of a portal, nearest first to mines whose depth is known, and leaves out those over 5 km away:

```yaml
xx_example_report_files:
  title: Report files of the example portal
  publisher: Example Geological Survey
  country: XX
  url: https://data.example
  kind: ckan_files
  options:
    from: xx_example_reports                                # the source that lists the files
    select: {near: site, has: depth_m, within_km: 5}
  cadence: weekly
  licence: CC-BY-4.0
```

It uses the harmonised layer to decide what the source layer fetches. When more mines have a depth, more reports are in reach, and the next
run takes them.

## Order

1. Sources that were never fetched, then those fetched longest ago.
2. One source at a time from each publisher, and four publishers side by side.
3. A backfill stops when its turn is up, and goes on at the next. A file that failed goes to the end.
4. A source that keeps failing is asked less and less often.
5. A source that is not due costs no request. `one-off` and `frozen` are due again only when their entry asks for something else, or a person says so.

## Rules

**Designed, not built.** Some work is too large or too dear to do for every record: reading scanned plans, or asking a model. A rule will say
which records get it.

```mermaid
flowchart LR
    rule["<b>Rule</b><br/>which, when,<br/>how much"] --> fill["Fill"] --> value["Value"]
    reader["Reader"] -->|sees| value
    reader -.->|never starts| fill
```

| Part | Says | For example |
|---|---|---|
| `trigger` | what makes it look again | a source changed; a new edition; a request |
| `scope` | which records, as a query over our own tables | the 25 deepest sites |
| `fields` | what to fill for them | the text of their reports |
| `mode` | when | upfront, before publishing; in the background; only on request |
| `limit` | the most it may cost, in money, time or requests | 5 US dollars a run |

- **Reading never starts a fill.** Only a rule does, so a visitor or a query cannot spend money.
- **Every gap says why it is one:** not asked for, pending, failed, not valid, or cannot be filled.
- **A fill is safe to repeat.** The same inputs give the same result, which is kept once.
- **A source's own limits come first.** A rule can ask for less than a publisher allows, and never for more.

The rules are part of the design of the [harmonised layer](roadmap.md), whose tables their scope is a query over.

## CLI

```sh
python -m minetl.runner run --dry-run        # what the policies make due now; asks and writes nothing
python -m minetl.runner status --all         # the state each source is in, and why
python -m minetl.runner run <source>         # one source, if it is due
```
