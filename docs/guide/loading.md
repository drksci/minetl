# Loading

What is loaded, when, how much and in what order, and why most requests for a value never reach a publisher. All of it is decided by
data in the catalogue: no code names a source, and nobody picks by hand what a run loads.

## Ways

Mine data has holes. One register has positions and no depths. Another has depths for a tenth of its sites. The rest is in scanned
reports: one portal alone lists 107,791 of them, about 2.4 TB. Loading everything would mostly fetch what nobody needs. Loading
nothing until someone asks would make each reader wait on a slow public server.

So each kind of data is loaded in the way that suits it:

| Way | In short | Suits | State |
|---|---|---|---|
| **Sync** | ask on a schedule, take only what changed | registers and map layers | built |
| **Backfill** | work through a long list, a slice each run | report files, elevation, images | built |
| **Listing** | keep the address and size, not the file | map tiles, very large files | built |
| **On demand** | keep nothing; it is read from the publisher | what is only passed through | built; no source uses it |
| **Polyfill** | fill a gap from the next best evidence | a depth that no register states | draft |

A **polyfill** is what a web browser does for a missing feature: supply it some other way, behind the same name. Here an application
reads `depth_m` for every mine. Whether a register stated it or a report was read for it is recorded beside the value.

## Path

Data moves in two directions that never touch each other.

<!-- figure: path -->

- **Filling** is done by a run. It compares what is wanted with what is there, and does the difference.
- **Reading** goes down until something answers: the application's cache, then the published files. minetl has no API server today.
  The files are the API, and an application puts its own cache in front of them. A [serve layer](serve.md) in front of the files
  is designed; it reads them and starts no fill.

## Modes

The [catalogue entry](catalogue.md) of a source chooses how it is loaded, with two settings.

<!-- figure: modes -->

| Mode | Takes | Used for |
|---|---|---|
| Whole | every page or document, recorded only when all of it came | most sources |
| Backfill | files, in the order the entry chooses, for up to 45 minutes a turn, until none is left | scanned reports, elevation and image files |
| Listing | what the publisher says it has, not the items | map tiles, very large files |
| On demand | nothing until someone asks, and then nothing is stored | what is only passed through |
| Sample | the first pages, with `land --units`; never published | trying a source out |
| Supplied | a file that was obtained by hand, named by its SHA-256 | what a program cannot fetch |

### Storage

The setting `storage` says what is kept. An entry can choose among the modes its connector supports.

| `storage` | Kept | For |
|---|---|---|
| `keep` | every body, and the tables made from it | most sources |
| `reference` | the publisher's listing: address, size and version of each item, not the items | imagery, map tiles, very large files |
| `never` | nothing; it is read when asked for | what is only passed through |

A source whose terms rule out passing it on stays on the machine that fetched it, and only the record of the fetch is published.

## Examples

### Sync

*Built.* A state's register is asked once a week. It has 40,000 rows in 40 pages. One small request asks when it was last edited, and
only a newer date starts the fetch. (The figures are made up.)

<!-- figure: sync -->

Not every publisher gives a date that can be trusted. Without one the pages are fetched, and identical bytes still make no new
snapshot ([changes](fetching.md#changes)).

### Backfill

*Built.* Queensland's report portal lists far more files than are worth taking at once. The question worth answering first is "what
do the reports near known underground mines say?", so its entry says `select: {near: site, has: depth_m, within_km: 5}`.

<!-- figure: backfill -->

Nothing remembers a position in a queue. If the machine dies halfway, the next run works out the same difference and goes on. If
another mine gains a depth, its reports are in the next difference. The unify layer is deciding here what the source layer fetches.

### Polyfill

> **Draft.** Designed, not built.

No register gives a depth for a mine we will call Oak Hill. A [rule](#rules) asks for the depth of the 25 mines that most registers
know and none gives a depth for. The cheapest evidence is tried first:

<!-- figure: polyfill -->

It stops at the first step that answers. What is found never replaces what a publisher states: that comes first in the
[order of values](unify.md#values), so when a register does add a depth, the register's is shown and the other is kept.

### Request

> **Draft.** Designed, not built.

Someone opens the page of a site outside those 25. The page is never held up: asking adds a row to a list, and only a rule with a
limit acts on that list.

```mermaid
sequenceDiagram
    participant P as Reader
    participant A as Application
    participant L as Lake
    participant R as Run
    P->>A: open the site
    A->>L: read its row
    L-->>A: empty: not_asked
    A-->>P: "not known yet"
    P->>A: please look for it
    A->>R: a row in a list
    Note over L,R: next run: a rule accepts it,<br/>and there is budget left
    R->>L: value, or why not
```

A thousand people asking for the same depth are one row of work. How a request would be sent, and what keeps it from being abused,
is on the [Serve](serve.md#requests) page.

## Settings

A policy is a few keys of the entry. Every one has a default, so most entries set two or three.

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

This entry backfills the report files of a portal, nearest first to mines whose depth is known, and leaves out those over 5 km away:

```yaml
xx_example_report_files:
  title: Report files of the example portal
  publisher: Example Geological Survey
  country: XX
  url: https://data.example
  kind: ckan_files
  options:
    from: xx_example_reports  # the source that lists the files
    select: {near: site, has: depth_m, within_km: 5}
  cadence: weekly
  licence: CC-BY-4.0
```

Every setting is in [settings](settings.md#sources).

## Order

A run takes the work in an order that is fair to sources and gentle on publishers.

1. Sources that were never fetched, then those fetched longest ago.
2. One source at a time from each publisher, and four publishers side by side.
3. A backfill stops when its turn is up, and goes on at the next. A file that failed goes to the end.
4. A source that keeps failing is asked less and less often.
5. A source that is not due costs no request. `one-off` and `frozen` are due again only when their entry asks for something else, or
   a person says so.

## Rules

> **Draft.** Designed, not built.

Some work is too large or too dear to do for every record: reading scanned plans, or asking a model. A source's policy decides which
files are taken. A rule decides which *records* get such work.

| Part | Says | In the Oak Hill example |
|---|---|---|
| `scope` | which records, as a query over the unified tables | `SELECT id FROM site WHERE depth_m IS NULL ORDER BY len(sources) DESC LIMIT 25` |
| `fields` | what to fill for them | `site.depth_m` |
| `mode` | when | `background` |
| `limit` | the most it may cost, in money, time or requests | 5 US dollars and 2,000 requests a month |

| `mode` | The value is there | Use it for |
|---|---|---|
| `upfront` | before the build is published | what every page needs |
| `background` | some runs later; until then `pending` | a long tail |
| `request` | after someone has asked | what few will want |

The scope is a query, so it moves by itself: when a depth is found, that mine leaves it and the next one enters. Every run looks at
every rule, so nothing has to set one off. What costs only a little computer time needs no rule: it is done for every record.

- **Reading never starts a fill.** Only a rule does, so a visitor or a query cannot spend money.
- **Every gap says why it is one:** not asked for, pending, failed, not valid, or cannot be filled ([all seven](unify.md#values)).
- **A fill is idempotent.** The same inputs give the same result, which is kept once, so it is safe to repeat.
- **A source's own limits come first.** A rule can ask for less than a publisher allows, and never for more.

## Origins

The reader decides how strong the evidence must be, because each value says how it came to be. This works on the tables published
today:

```sql
SELECT name, depth_m, depth_m__origin, depth_m__source_id
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE depth_m IS NOT NULL
  AND depth_m__origin = 'source';  -- only what a publisher stated
```

| Origin | Means |
|---|---|
| `source` | a publisher stated it |
| `derived` | a rule worked it out from what was stated |
| `inferred` | a model read or judged it |

## Deduplication

The same work can turn up again at every level, and each level has its own way to notice.

| Repeated | Noticed by | Saves | State |
|---|---|---|---|
| asking for what has not changed | the publisher's change marker | the fetch | built |
| a page already fetched before a run was killed | what was asked, and the marker | the request | built |
| the same bytes from one source | SHA-256 | storage | built |
| a table whose inputs are the same | a hash of the inputs and the code's version | the decoding | built |
| a file already published | its hash | the upload | built |
| one mine in three registers | matching keys, places and names | three answers to one question | a first version |
| one report in two portals | SHA-256 of the file | reading it twice, or paying twice | draft |

## Dependencies

Each step names what it reads, so a change flows up only as far as it matters.

<!-- figure: ripple -->

| A change to | Makes again |
|---|---|
| nothing | nothing: every step finds its inputs as they were |
| one source | its table, then the unified tables that read it |
| what a column means | that table's statements, and the areas its records are in *(draft)* |
| a name or a position | the matching around it too *(draft)* |
| a program that reads tables | what that program makes, from stored bytes, with no request |

It works the other way too. A source that needs another one first is `waiting` until it is there. The backfill above needs two: the
list of reports, and the sites that have a depth.

## Preflight

Before anything runs, a dry run says what it would do. It reads the store and the run history, sends no request and writes nothing.

```sh
python -m minetl.runner run --dry-run <source>
```

For a backfill it gives the files left and the size the publisher declares for them, such as
`files left=1200 declared_bytes=3400000000`. For any other source that is due, it says whether the fetch starts with the small
question or takes everything.

| | Built | Draft |
|---|---|---|
| Before | files and bytes left | a rule's cost: gaps × the price of the step that fills them |
| During | time for each source, size of each file, room on the disk | money and requests for each rule, set aside *before* each paid call |
| After | requests, retries, bytes and time of each source, in the public table `run` | the same for each fill, with tokens and money, from which the next estimate is made |

A rule's estimate, with made-up figures:

<!-- figure: cost -->

Had it come to 9 dollars, the run would stop at 5 with the rest still `pending`.

## Failure

- **There is no queue.** What is left to do is always worked out again from what is there, so a killed run is made good by the next.
- **The last good data stays.** A fetch that fails or comes up short replaces nothing.
- **A failing source is asked less and less often**, and holds up no other.

Next: how a source is [fetched](fetching.md), and what a [run](runs.md) does.
