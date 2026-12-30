# Read

Read makes the requests, and deals with whatever comes back. Every connector goes through one HTTP client, so all of them behave alike. This is what the Town Hall's server gets:

```http "If-None-Match"
GET /town_hall.csv HTTP/1.1
User-Agent: minetl/0.1.0 (+https://github.com/drksci/minetl)
If-None-Match: "4cef302896e12100"
```

The first header says who is asking, with a link, so a publisher can object. The second names the version we have. If the list has not changed, the server answers `304 Not Modified` and sends nothing.

## Politeness

Publishers' servers are slow, shared and not ours. Each host gets one request at a time, with a pause between them. After a failure the client waits, and then waits longer, or as long as the server asks. This is a server that is down:

```text title="Output"
  retry 1/4 after URLError: [Errno 61] Connection refused, in 1s
  retry 2/4 after URLError: [Errno 61] Connection refused, in 2s
  retry 3/4 after URLError: [Errno 61] Connection refused, in 6s
  retry 4/4 after URLError: [Errno 61] Connection refused, in 8s
xx_town_hall: failed transient (fetch) units=0 bytes=0
```

The last good table stays, and the next run tries again. The client always verifies TLS certificates: a few servers leave out a public intermediate certificate, and minetl supplies it for those hosts alone. It never solves a CAPTCHA, logs in, or uses
credentials found in a site's code. One server answers only an ordinary browser's name, and is sent one.

## Concurrency

Four servers are asked at once (async), and each gets one request at a time, so a slow publisher holds up only itself. Decoding and publishing go on beside the fetching: what one source is done with does not wait for the others.

## Streaming

> **Draft.** Today a response goes to disk as it arrives, and each page or file is then read whole into memory, one at a time.

Each page goes from the server to the table as soon as it is there, while the next is being asked for. A list of a thousand pages then needs no more memory than a list of three:

<!-- figure: stream -->

The rows are ready early, and still published together: the [checks](write.md#checks) run when the last page is in, so a reader never sees half a list. Answers are streamed as well: an application gets [what is known at once](api/write.md#loading), and the rest as it is found.

## Changes

A source that has not changed should cost a small request or two, and no download. Whether that small answer can be trusted depends on what the publisher gives:

<!-- figure: changes -->

Even a strong marker is believed only for so long. Then the source is fetched whole again, in case the marker is stuck.

## Resume

A fetch that was cut off goes on from where it stopped. Each page or file that arrives is remembered, by what was asked for and by the change marker, so the next run asks only for the rest. What waits is checked against its SHA-256 before it
is stored, and a damaged page is asked for again, alone.

The pages of one table have to come from the same moment. When the publisher's marker is new, or a fetch without a strong marker was left too long, its pages are dropped and the table is fetched again.
A source that reaches its time limit gives up its turn and is due again at once.

## Recovery

The hardest failure to see looks like success: the server answers `200 OK`, and rows are missing. So where a publisher says how many rows it has, they are counted. ArcGIS servers can leave rows out without a word, and
then the page is asked for in halves:

<!-- figure: silence -->

Each kind of bad answer has one response:

| The server | Then |
|---|---|
| is busy, fails or drops the connection | the same request again, after a wait that doubles, or as long as the server asks |
| fails on a large page | the same page at half the size, down to a smallest size (`arcgis`, `arcgis_image` and `wfs`) |
| gives fewer rows than asked for and says nothing (ArcGIS) | the page is asked for in halves, down to `min_page_size`; what is still missing shows in the count |
| leaves out the geometry of some rows (ArcGIS) | the rows are kept, and `status` says how many have none, where the entry expects it |
| gives fewer records than it counts | it is asked for the count once more; still short, the fetch is refused |
| lists nothing, where there was something | nothing is removed, and the source is [held](runs.md#holds) |

## Refusals

Many servers refuse any program, even for files that anyone can open in a browser. A refused request is tried in up to two more ways, always the same, and the first that gives the file is used. The snapshot names it. If all are refused, minetl stops there.

<!-- figure: refusals -->

The browser step needs Node, playwright-core and Chrome on the machine, and without them it counts as refused. Once it has given a file from a host, that host's later files go straight to it. Its cookies are never stored or logged, and are gone when the command
ends. A request for part of a file is asked plainly only, and a copy that was obtained by hand is used only where the entry names it.

A few hosts need their own headers, a longer pause or the certificate they leave out. Those rules are data, in [`catalog/minetl/fetch.yaml`](../../catalog/minetl/fetch.yaml). A source is called blocked only after a
[test beside a browser](runs.md#diagnosis), and what follows is in the [principles](principles.md#access).

## Licences

Some answers say on what terms the data may be used. That text is kept with the run, and when it changes the source is held for a person: `status` quotes the old words and the new. No page is asked for to find it.

| Connector | Reads it from |
|---|---|
| `arcgis`, `arcgis_image` | `copyrightText` of each layer or of the service; not for a layer whose rows are staged |
| `wfs` | `AccessConstraints` and `Fees`, when the entry names no `output_format`: only then are the capabilities asked for |
| `wms`, `wmts` | `AccessConstraints` and `Fees` |
| `stac` | `license` of each document that is followed |
| `ckan` | the licence of each record, when the entry reads one |
| the others | nothing: their answers do not state a licence, so a change is not noticed |

<details>
<summary>What counts as a change</summary>

- A text heard for the first time is recorded, and holds nothing. If it has words such as "all rights reserved" or "non-commercial", `status` quotes it for a month.
- A date or a time may change, and so may the year of a copyright notice. Any other year holds: "Terms 2024" may be other terms than "Terms 2019". Dates in words are known in English only.
- If a publisher drops its text altogether, nothing is held.
- For `ckan`, a record under a licence that the source has not had before holds it.

</details>

The code is in [`landing`](../../src/minetl/landing) and [`engine/fetch.py`](../../src/minetl/engine/fetch.py).

## Examples

<!-- figure: at_read -->
