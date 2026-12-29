# Read

How minetl reads a source: how it treats publishers' servers, what it skips, how it continues after a stop, and what it does when an answer is slow,
incomplete or refused. [Pull](pull.md) decides what is due, and every limit is in [settings](settings.md#limits).

## Politeness

Publishers' servers are slow, shared and not ours. Every request goes through one HTTP client, so every connector behaves alike and
none can forget a rule.

- **One request at a time to each host**, with a pause between them.
- **It says who it is.** Each request names minetl and links to the project, so a publisher can see who is asking, and object. One server answers only an ordinary browser's name, and is sent one. A request that is [refused](#refusals) may be tried again in an ordinary browser, under a browser's name.
- **It waits longer after each failure** (exponential backoff), or as long as the server asks.
- **It always verifies TLS certificates.** A few servers leave out a public intermediate certificate. minetl supplies it for those
  hosts alone, and verification stays on.
- **It knows where to stop.** It never solves a CAPTCHA, logs in, or uses credentials found in a site's code.

## Changes

A source that has not changed should cost a small request or two, and no download. How far to trust that request depends on what the publisher provides. Even a strong marker is believed only for so long. Then the source is fetched whole again, in case the marker
is stuck.

<!-- figure: changes -->

## Resume

Each page or file that arrives is remembered, by what was asked for and by the change marker. After a crash or a time limit, the next run asks
only for the rest.

- The pages of one table have to come from the same moment. When the publisher's marker is new, or a fetch without a strong marker was left too
  long, its pages are dropped and the table is fetched again.
- What waits is checked against its SHA-256 before it is stored. A damaged page is asked for again, alone.
- A source that reaches its time limit gives up its turn and is due again at once.

## Recovery

The hardest failure to see is the one that looks like success: the server answers `200 OK`, and rows are missing. So where a publisher
says how many rows it has, they are counted. Each kind of bad answer has one response.

<!-- figure: silence -->

| The server | Then |
|---|---|
| is busy, fails or drops the connection | the same request again, after a wait that doubles, or as long as the server asks |
| fails on a large page | the same page at half the size, down to a smallest size (`arcgis`, `arcgis_image` and `wfs`) |
| gives fewer rows than asked for and says nothing (ArcGIS) | the page is asked for in halves, down to `min_page_size`; what is still missing shows in the count |
| leaves out the geometry of some rows (ArcGIS) | the rows are kept, and `status` says how many have none, where the entry expects it |
| gives fewer records than it counts | it is asked for the count once more; still short, the fetch is refused |
| lists nothing, where there was something | nothing is removed, and the source is [held](runs.md#holds) |

## Refusals

Many servers refuse any program, even for files that anyone can open in a browser. So a refused request is tried in up to two more ways, always the same,
and the first that gives the file is used. The snapshot names it. If both are refused, minetl stops there.

<!-- figure: refusals -->

- A request for part of a file is asked plainly only.
- The browser step needs Node, playwright-core and Chrome on the machine. Without them it counts as refused.
- Once the browser has given a file from a host, that host's later files go straight to it, so its check runs once in a run.
- Cookies stay inside the browser and are gone when the command ends. They are never stored or logged.
- A copy that was obtained by hand is used only where the entry names it, and then the publisher is not asked.
- A few hosts need their own headers, a longer pause or the certificate they leave out. Those rules are data, in
  [`catalog/minetl/fetch.yaml`](../../catalog/minetl/fetch.yaml).

A source is called blocked only after a [test beside a browser](runs.md#diagnosis), and what follows is in the
[principles](principles.md#access).

## Licences

Some answers that minetl asks for anyway say on what terms the data may be used. That text is kept in the run history, and one that says
something new holds the source: the message in `status` quotes the old words and the new. No page is asked for to find it.

| Connector | Reads it from |
|---|---|
| `arcgis`, `arcgis_image` | `copyrightText` of each layer or of the service; not for a layer whose rows are staged |
| `wfs` | `AccessConstraints` and `Fees`, when the entry names no `output_format`: only then are the capabilities asked for |
| `wms`, `wmts` | `AccessConstraints` and `Fees` |
| `stac` | `license` of each document that is followed |
| `ckan` | the licence of each record, when the entry reads one |
| the others | nothing: their answers do not state a licence, so a change is not noticed |

- A text heard for the first time is recorded. It does not hold the source, because there is nothing to compare it with.
- A date or a time may change, and so may the year of a copyright notice. Any other year holds: "Terms 2024" may be other terms than
  "Terms 2019". Dates in words are known in English only.
- If a publisher drops its text altogether, nothing is held.
- A first text with words such as "all rights reserved" or "non-commercial" does not hold it either, but `status` quotes it for a month.
- For `ckan`, a record under a licence that the source has not had before holds it.

The code is in [`landing`](../../src/minetl/landing) and [`engine/fetch.py`](../../src/minetl/engine/fetch.py).

## Examples

<!-- figure: at_read -->
