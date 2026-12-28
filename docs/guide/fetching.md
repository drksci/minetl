# Fetching

How a source is read once it is due: what is skipped, how a stop is made good, and what happens when the answer is slow, short or a
refusal. What is due, and how much of it is taken, is decided by the [policies](policies.md). Every number below is in [settings](settings.md#limits).

## Changes

```mermaid
flowchart TB
    due["The source is due"] --> marker{"What does the<br/>publisher say?"}
    marker -->|same strong marker| skip(["Nothing is fetched"])
    marker -->|new, weak or none| fetch["Fetch it"]
    fetch --> same{"Same bytes<br/>as before?"}
    same -->|yes| unchanged(["No new snapshot"])
    same -->|no| snapshot(["A new snapshot"])
```

| The publisher gives | For example | Is it enough to skip a fetch? |
|---|---|---|
| a strong marker | the date a layer was edited, the hash of a listing | yes, while the entry still asks for the same thing |
| a weak marker | a count of rows, a list of addresses | no: a row can change and the count stay the same |
| a validator for one file | an `ETag` | the server is asked, and answers that nothing changed |
| nothing | | no: it is fetched each time it is due |

Even a strong marker is believed only for so long. Then the source is fetched whole again, in case the marker is stuck.

## Resume

Each page or file is remembered when it has arrived, by what was asked and by the change marker. After a kill or a time limit, the next
run asks only for the rest.

- Pages of one table have to be of one time. When the publisher's marker is new, or a fetch without a strong marker was left too long, its pages are
  dropped and the table is fetched again.
- What waits is checked against its SHA-256 before it is stored. A damaged page is asked for again, alone.
- A source that reaches its time limit gives up its turn and is due again at once.

## Recovery

| The server | Then |
|---|---|
| is busy, fails or drops the connection | the same request again, after a wait that doubles, or as long as the server asks |
| asks for a wait that is [too long](settings.md#retries) | the source gives up, and nobody asks the host before that time |
| fails on a large page | the same page at half the size, down to a smallest size (`arcgis`, `arcgis_image` and `wfs`); not when it answers "too many requests" or takes no connection, which a smaller page does not mend |
| gives fewer rows than asked for and says nothing (ArcGIS) | the page is asked for in halves, down to `min_page_size`; what is still missing shows in the count |
| leaves out the geometry of some rows (ArcGIS) | the rows are kept, and `status` says how many have none, where the entry expects it |
| gives fewer records than it counts | it is asked for the count once more; still short, the fetch is refused |
| lists nothing, where there was something | nothing is removed, and the source is held |

## Hosts

One host is sent one request at a time, with a pause after each, whichever sources the requests are for. A source keeps its host until its turn is
over, so two sources with the same address are never asked side by side.

`run`, `check`, `land`, `add`, `discover` and `probe` share one record of hosts, in the work folder:

- After three failures in a day with no answer in between, a host is left alone until the day is over. A silence or a refusal is a failure; an
  answer that cannot be used is not.
- A host that names a time to come back is left alone until then.
- One answer ends the count.

A source that was not asked for this reason has not failed: it stays due.

## Refusals

The steps are always the same, in this order, and stop at the first that gives the file. The snapshot names the step.

```mermaid
flowchart TB
    plain["<b>1. A plain request</b><br/>that says it is minetl"] -->|refused| other["<b>2. Another official address</b><br/>where the publisher lists one"]
    other -->|refused, or none| chrome["<b>3. An ordinary headless browser</b><br/>the site's own check runs in it"]
    chrome -->|refused| stop(["Refused:<br/>left for this run"])
```

- A copy that the owner supplied is used only where the entry names it, and then the publisher is not asked.
- A request for part of a file is asked plainly only.
- The browser step needs Node, playwright-core and Chrome on the machine. Without them it counts as refused.
- Once the browser has given a file from a host, that host's later files go straight to it, so its check runs once in a run.
- Cookies stay inside the browser and are gone when the command ends. They are never stored or logged.
- A few hosts need their own headers, a longer pause or a certificate that they leave out. Those rules are data, in
  [`catalog/minetl/fetch.yaml`](../../catalog/minetl/fetch.yaml). An address there can also be tied to one machine, named to the program in
  `MINETL_RUNTIME`; anywhere else it counts as refused.

What minetl will not do to get past a refusal is in the [principles](principles.md#access).

## CLI

```sh
python -m minetl.runner run au_act_minocc            # fetch and publish one source, if it is due
python -m minetl.runner land au_qld_minocc --units 3 # its first three pages, as a sample
python -m minetl.runner probe --compare au_act_minocc # our client beside a browser
```

The requirements behind this page are in [`openspec/specs/landing`](../../openspec/specs/landing/spec.md), and the code is in
[`landing`](../../src/minetl/landing) and [`engine/fetch.py`](../../src/minetl/engine/fetch.py).
