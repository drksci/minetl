# Fetching

How a source is read once it is due: how publishers' servers are treated, what is skipped, how a stopped fetch goes on, and what
happens when an answer is slow, short or a refusal. What is due, and how much of it is taken, is decided in [loading](loading.md).
Every number below is in [settings](settings.md#limits).

## Politeness

Publishers' servers are slow, shared and not ours. Every request goes through one HTTP client, so every connector behaves alike and
none can forget a rule.

| The client | So that |
|---|---|
| sends one request at a time to each host, with a pause between them | a small server is never loaded by us |
| says that it is minetl, and links to the project | a publisher can see who is asking, and object |
| waits longer after each failure (exponential backoff), or as long as the server asks | a struggling server is given room |
| always verifies TLS certificates | nothing is read from an impostor |
| never solves a CAPTCHA, logs in, or uses credentials found in a site's code | a publisher's "no" is respected |

A few listed servers leave out a public intermediate certificate. minetl supplies it for those hosts alone, and verification stays on.

## Changes

A source that has not changed should cost one small request. Whether that request can be believed depends on what the publisher
gives.

<!-- figure: changes -->

Even a strong marker is believed only for so long. Then the source is fetched whole again, in case the marker is stuck.

## Resume

Each page or file is remembered when it has arrived, by what was asked and by the change marker. After a kill or a time limit, the
next run asks only for the rest.

- Pages of one table have to be of one time. When the publisher's marker is new, or a fetch without a strong marker was left too
  long, its pages are dropped and the table is fetched again.
- What waits is checked against its SHA-256 before it is stored. A damaged page is asked for again, alone.
- A source that reaches its time limit gives up its turn and is due again at once.

## Recovery

The hardest failure to see is the one that looks like success: the server answers `200 OK`, and rows are missing.

<!-- figure: silence -->

Each kind of bad answer has one response:

| The server | Then |
|---|---|
| is busy, fails or drops the connection | the same request again, after a wait that doubles, or as long as the server asks |
| fails on a large page | the same page at half the size, down to a smallest size (`arcgis`, `arcgis_image` and `wfs`) |
| gives fewer rows than asked for and says nothing (ArcGIS) | the page is asked for in halves, down to `min_page_size`; what is still missing shows in the count |
| leaves out the geometry of some rows (ArcGIS) | the rows are kept, and `status` says how many have none, where the entry expects it |
| gives fewer records than it counts | it is asked for the count once more; still short, the fetch is refused |
| lists nothing, where there was something | nothing is removed, and the source is [held](checks.md#holds) |

## Refusals

When a server refuses a plain request, the steps are always the same and stop at the first that gives the file. The snapshot names
the step that worked.

<!-- figure: refusals -->

- A request for part of a file is asked plainly only.
- The browser step needs Node, playwright-core and Chrome on the machine. Without them it counts as refused.
- Once the browser has given a file from a host, that host's later files go straight to it, so its check runs once in a run.
- Cookies stay inside the browser and are gone when the command ends. They are never stored or logged.
- A copy that was obtained by hand is used only where the entry names it, and then the publisher is not asked.
- A few hosts need their own headers, a longer pause or the certificate they leave out. Those rules are data, in
  [`catalog/minetl/fetch.yaml`](../../catalog/minetl/fetch.yaml).

A source is called blocked only after a [test beside a browser](checks.md#diagnosis), and what follows is in the
[principles](principles.md#access).

## CLI

```sh
python -m minetl.runner run au_act_minocc             # fetch and publish one source, if it is due
python -m minetl.runner land au_qld_minocc --units 3  # its first three pages, as a sample
python -m minetl.runner probe --compare au_act_minocc # our client beside a browser
```

The code is in [`landing`](../../src/minetl/landing) and [`engine/fetch.py`](../../src/minetl/engine/fetch.py).
