# Fetching

How minetl decides what to ask a publisher for, how much of it to take, and what it does when the answer is slow, short or a
refusal. Every number below is in [settings](settings.md#limits).

## Modes

The [catalogue entry](settings.md) decides. No code names a source.

```mermaid
flowchart TB
    entry["<b>Catalogue entry</b>"] --> read{"Is it read<br/>at all?"}
    read -->|not_filled| none(["Listed, with<br/>the reason"])
    read -->|yes| storage{"What is<br/>kept?"}
    storage -->|never| demand(["<b>On demand</b><br/>read when asked for"])
    storage -->|reference| listing(["<b>Listing only</b><br/>address, size, version"])
    storage -->|keep| many{"Too many files<br/>for one go?"}
    many -->|no| whole(["<b>Whole</b><br/>all of it, or nothing"])
    many -->|yes| slices(["<b>In slices</b><br/>a batch at a time"])
```

| Mode | Takes | Recorded as | Used for |
|---|---|---|---|
| Whole | every page or document of the source | one snapshot, only when all of it came | most sources |
| In slices | files, in the order the entry chooses, until its time is up | a snapshot for each batch, each adding to the last | scanned reports, elevation and image files |
| Listing only | what the publisher says it has, not the items themselves | one table, `listing`, or the publisher's own listing | imagery, map tiles, very large files |
| On demand | nothing | nothing | what is only passed through |
| Sample | the first pages, with `land --units` | a snapshot marked as a sample, never published. Files of a collection are kept as a run keeps them, and the next run publishes them | trying a source out |
| Supplied copy | a file that the owner gave us, named in the entry by its SHA-256 | as whole | what cannot be fetched by a program |

What `keep`, `reference` and `never` mean for the stored files is in the [source layer](pipeline.md#storage).

## Schedule

- An entry's `cadence` says how often it is worth asking. A source that is not due costs no request.
- A source whose tries fail is asked at the next run. After a few failures in a row it is left alone for longer each time.
- A source that is a set of files waits until the source that lists them is stored, and the table that orders them is built.
- A `one-off` or `frozen` source is not asked again by the clock. It is due when its entry asks for something else, such as another layer, or
  when a person runs `run <source> --accept <source>`. Any other source waits for its `cadence`.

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
| fails on a large page | the same page at half the size, down to a smallest size (`arcgis`, `arcgis_image` and `wfs`) |
| gives fewer rows than asked for and says nothing (ArcGIS) | the page is asked for in halves, down to `min_page_size`; what is still missing shows in the count |
| leaves out the geometry of some rows (ArcGIS) | the rows are kept, and `status` says how many have none, where the entry expects it |
| gives fewer records than it counts | it is asked for the count once more; still short, the fetch is refused |
| lists nothing, where there was something | nothing is removed, and the source is held |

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

What minetl will not do to get past a refusal is in the [policies](policies.md#access).

## CLI

```sh
python -m minetl.runner run au_act_minocc            # fetch and publish one source, if it is due
python -m minetl.runner land au_qld_minocc --units 3 # its first three pages, as a sample
python -m minetl.runner probe --compare au_act_minocc # our client beside a browser
```

The requirements behind this page are in [`openspec/specs/landing`](../../openspec/specs/landing/spec.md), and the code is in
[`landing`](../../src/minetl/landing) and [`engine/fetch.py`](../../src/minetl/engine/fetch.py).
