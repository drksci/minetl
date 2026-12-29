# Loading

What happens between an application asking for a value and a publisher being asked for it, and why most requests never get that far.

## Why

Mine data has holes. One register has positions and no depths. Another has depths for a tenth of its sites. The rest is in
scanned reports: one portal alone lists 107,791 of them, about 2.4 TB. Loading everything would mostly
fetch what nobody needs. Loading nothing until someone asks would make each reader wait on a slow public server.

So each kind of data is loaded in the way that suits it:

| Way | In short | Suits | State |
|---|---|---|---|
| **Sync** | ask on a schedule, take only what changed | registers and map layers | built |
| **Backfill** | work through a long list, a slice each run | report files, elevation, images | built |
| **Listing** | keep the address and size, not the file | map tiles, very large files | built |
| **On demand** | keep nothing; it is read from the publisher | what is only passed through | built, no source uses it |
| **Polyfill** | fill a gap from the next best evidence | a depth that no register states | designed |

A **polyfill** is what a web browser does for a missing feature: supply it some other way, behind the same name. Here
the application reads `depth_m` for every mine. Whether a register stated it or a report was read for it is recorded beside it.

## Path

```mermaid
flowchart TB
    subgraph reading ["Reading"]
        direction TB
        app["<b>Application</b><br/>page, map, SQL"] --> edge["<b>Edge</b><br/>its own cache"]
    end
    subgraph filling ["Filling"]
        direction TB
        publisher["<b>Publisher</b><br/>asked politely"] --> source["<b>Source</b><br/>bytes and tables"] --> unify["<b>Unify</b><br/>one record a site"]
    end
    edge -->|"reads"| lake[("<b>Lake</b><br/>published files")]
    unify -->|"writes"| lake
```

Reading happens whenever someone asks. Filling happens when a run is due. The two meet only in the lake.

- **Reading** goes down until something answers: the application's cache, then the published files. minetl has no API server.
  The files are the API, and an application puts its own edge in front of them.
- **Filling** is done by a run. It compares what is wanted with what is there, and does the difference.

**Reading never starts a fill.** A crawler that opens every page costs nothing and sends no request to a publisher.

## Examples

### Sync

*Built.* A state's register is asked once a week. It has 40,000 rows in 40 pages. (The figures here are made up.)

```mermaid
flowchart TB
    due["A week has passed"] --> ask["One small request:<br/>when was it last edited?"]
    ask -->|"same date"| none(["<b>1 request</b><br/>nothing else happens"])
    ask -->|"newer date"| pages["Fetch 40 pages"]
    pages --> compare["Compare the bytes"]
    compare --> kept(["<b>41 requests</b><br/>1 page is new: only it is stored,<br/>and this one table is made again"])
```

Not every publisher gives a date that can be trusted. Without one the pages are fetched, and identical bytes still make no new
snapshot ([changes](fetching.md#changes)).

### Backfill

*Built.* Queensland's report portal lists far more files than are worth taking at once. The question worth answering first
is "what do the reports near known underground mines say?", so the source's entry says so:

```yaml
options:
  from: au_qld_gsq_reports
  select: {near: site, has: depth_m, within_km: 5}
```

```mermaid
flowchart LR
    wanted["<b>Wanted</b><br/>files within 5 km<br/>of a site with a depth"] --> left["<b>Left</b><br/>nearest first"]
    have["<b>Have</b><br/>files stored"] --> left
    left --> slice["<b>One slice</b><br/>up to 45 minutes"] -->|"next run"| have
```

Nothing remembers a position in a queue. If the machine dies halfway, the next run works out the same difference and goes on. If another
mine gains a depth, its reports are in the next difference.

### Polyfill

*Designed.* No register gives a depth for a mine we will call Lady Jane. A [rule](#rules) asks for the depth of the 25
mines that most registers know and none gives a depth for. The cheapest evidence is tried first:

```mermaid
flowchart TB
    gap["<b>depth_m is missing</b>"] --> free["<b>1. Text we hold</b><br/>a remark in a register<br/><i>free</i>"]
    free -->|"nothing"| pdf["<b>2. A report's own text</b><br/>fetch the file, read it<br/><i>requests</i>"]
    pdf -->|"a scan, no text"| ocr["<b>3. OCR</b><br/>of the pages that need it<br/><i>computer time</i>"]
    ocr -->|"still unclear"| model["<b>4. An AI model</b><br/>shown those pages only<br/><i>money</i>"]
    free -->|found| value(["<b>45 m</b><br/>with its evidence"])
    pdf -->|found| value
    ocr -->|found| value
    model -->|found| value
```

It stops at the first step that answers. What is found never replaces what a publisher states: that comes first in the
[order of values](unify.md#values), so when a register does add a depth, the register's is shown and the other is kept.

### Request

*Designed.* Someone opens the page of a site outside those 25.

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

The page is never held up. Asking adds a row to a list, and only a rule with a limit acts on that list. A thousand
people asking for the same depth are one row of work.

## Acceptance

The reader decides how strong the evidence must be, because each value says where it came from. This works on today's
[first version](schema.md#unify) of the tables:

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

In the new design an empty value also says why, such as `not_asked`, `pending` or `not_fillable`
([all seven](unify.md#values)). An application can then show "not looked for yet" and "nobody knows" as different things.

## Rules

A source's [policy](policies.md#modes) decides which files are taken. A [rule](policies.md#rules) decides which records get
work that is too dear for all of them:

```yaml
missing_depths:
  scope: "site_id IN (SELECT id FROM site WHERE depth_m IS NULL ORDER BY len(sources) DESC LIMIT 25)"
  fields: [site.depth_m]
  mode: background
  limit: {usd: 5, by: month, requests: 2000}
```

| `mode` | The value is there | Use it for |
|---|---|---|
| `upfront` | before the build is published | what every page needs |
| `background` | some runs later; until then `pending` | a long tail |
| `request` | after someone has asked | what few will want |

The scope is a query, so it moves by itself: when a depth is found, that mine leaves it and the next one enters.
What costs only a little computer time needs no rule: it is done for every record, upfront.

## Deduplication

The same work can turn up again at every level, and each has its own way to notice.

```mermaid
flowchart LR
    a["<b>40</b><br/>pages asked for"] -->|"same bytes?"| b["<b>1</b><br/>page stored"] -->|"same inputs?"| c["<b>1</b><br/>table made"] -->|"same file?"| d["<b>1</b><br/>file sent"]
```

That is the register from the first example, in a week when one row changed. In a week when none did, it is one small request and nothing after it.

| Repeated | Noticed by | Saves | State |
|---|---|---|---|
| asking for what has not changed | the publisher's change marker | the fetch | built |
| a page already fetched before a run was killed | what was asked, and the marker | the request | built |
| the same bytes from one source | SHA-256 | storage | built |
| a table whose inputs are the same | a hash of the inputs and the code's version | the decoding | built |
| a file already published | its hash | the upload | built |
| one mine in three registers | matching keys, places and names | three answers to one question | a first version |
| one report in two portals | SHA-256 of the file | reading it twice, or paying twice | designed |

## Dependencies

Each step names what it reads, so a change flows up only as far as it matters.

```mermaid
flowchart LR
    bytes["One page<br/>changed"] --> table["Its table"] --> statements["What its<br/>records say"] --> area["Sites in<br/>its areas"] --> files["Their files<br/>in the lake"]
```

| A change to | Makes again |
|---|---|
| nothing | nothing: every step finds its inputs as they were |
| one source | its table, then the shared tables that read it |
| what a column means | that table's statements, and the areas its records are in *(designed)* |
| a name or a position | the matching around it too *(designed)* |
| a program that reads tables | what that program makes, from stored bytes, with no request |

It works the other way too. A source that needs another one first is `waiting` until it is there. The backfill above needs
two: the list of reports, and the sites that have a depth.

## Preflight

Before anything runs, a dry run says what it would do. It reads the store and the run history, sends no request and writes nothing.

```sh
python -m minetl.runner run --dry-run <source>
```

For a backfill it gives the files left and the size the publisher declares for them, such as
`files left=1200 declared_bytes=3400000000`. For any
other source that is due it says whether the fetch starts with the small question or takes everything.

```mermaid
flowchart LR
    before["<b>Before</b><br/>what is left,<br/>and how large"] --> during["<b>During</b><br/>stops at<br/>its limit"] --> after["<b>After</b><br/>what it<br/>really took"]
    after -->|"improves the<br/>next estimate"| before
```

| | Built | Designed |
|---|---|---|
| Before | files and bytes left | a rule's cost: gaps × price of the step that fills them |
| During | time for each source, size of each file, room on the disk | money and requests for each rule, set aside *before* each paid call |
| After | requests, retries, bytes and time of each source, in the public table `run` | the same for each fill, with tokens and money, from which the next estimate is made |

An example of a rule's estimate, with made-up figures. The rule needs the reports about its 25 mines:

| Step | Count | Cost |
|---|---|---|
| Reports about those mines | 140 | |
| Already read | − 90 | nothing |
| The same file under a second listing | − 8 | nothing |
| With text inside the PDF | 30 | 30 requests |
| Scans, for OCR | 12 | 12 requests, 40 minutes of the computer |
| Pages still unclear, for a model | 60 | 60 × 0.002 = 0.12 US dollars |

The limit is 5 dollars a month, so it runs. Had it come to 9, the run would stop at 5 with the rest still `pending`.

## Failure

- **A fill is safe to repeat.** The same inputs give the same result, kept once, so nobody has to know how far a failed run got.
- **There is no queue.** What is left to do is always worked out again from what is there.
- **The last good data stays.** A fetch that fails or comes up short replaces nothing.
- **A failing source is asked less and less often**, and holds up no other.

Next: the [policies](policies.md) that choose, how a source is [fetched](fetching.md), and what a [run](runs.md) does.
