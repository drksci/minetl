# Checks

What a source has to pass between the publisher's answer and the public dataset, and who decides when it does not. One rule
holds everywhere: **the last good copy stays until a better one has passed.**

## Order

```mermaid
flowchart TB
    answer(["The publisher's answer"]) --> whole["<b>1. Is all of it there?</b><br/>short: refused, and tried again<br/>far smaller: held"]
    whole --> readable["<b>2. Can it be read?</b><br/>a page that cannot is set aside"]
    readable --> columns["<b>3. Are the columns we use there?</b><br/>gone, or another type: held"]
    columns --> send["<b>4. Is it safe to send?</b><br/>if not, it stays here and says why"]
    send --> public[("Hugging Face")]
```

| Check | When it does not pass |
|---|---|
| The entry has only keys and options that exist | the source fails; `check` says which key or option it is, and suggests the key that may have been meant |
| There is room on the disk | the run removes what it can make again; still too little, it does not start. Before each fetch it looks again, and starts no more without room |
| Every record that the publisher counts has come | the fetch is refused; for ArcGIS the message names the rows that are missing |
| A whole fetch is not far smaller than the last one | held; a collection is not compared, because it only adds files |
| The licence text that the publisher's answers state is the one last heard | held ([below](#licences)) |
| Each body can be read | the unreadable one is quarantined, and its last readable body stays in use |
| Each row has the shape that the entry states, where it states one | the body is refused whole, with the first faults named |
| The columns that the shared tables use are there, with the same type | held |
| No record of the fetch has what looks like a password or a key | nothing of that source is sent |
| The public dataset has no other bytes under the same raw or snapshot path | nothing of that source is sent |
| Only a few published site ids would disappear | `site` is held: the shared tables are not published |

## Holds

A hold is for a change that may be right, but that a program should not decide. The source keeps its last good data, and `status`
says why it is held and how to release it.

| Held because | `run <source> --accept <source>` does |
|---|---|
| the fetch was far smaller, or listed nothing | fetches the source again and takes what comes |
| the publisher's licence text says something new | fetches the source again and takes the new text as the one to compare with |
| a column that is used is gone, or has another type | builds the shared tables without it. Mending the mapping releases it too |
| many site ids would disappear (`site`) | publishes the shared tables without them. Those that only a [withdrawn](publishing.md#withdrawal) source named are not counted |

Without the first name, everything else that is due runs too. Accepting works once. If the same thing happens again, the source is held again. Accepting
releases only what the last hold found: a second reason that is found on the way holds the source again, and `status` then names both. What was
accepted stays accepted when the publisher then does not answer.

A held source is fetched again by itself after a day, then two, four and at most seven, in case the publisher put it right. Accepting it asks at once. So does
the next run when its catalogue entry or its connector was mended in the meantime.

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

- A text heard for the first time is recorded and holds nothing, because there is nothing to compare it with.
- A date or a time may change, and so may the year of a copyright notice. Any other year holds: "Terms 2024" may be other terms than
  "Terms 2019". Dates in words are known in English only.
- A text may go: that holds nothing.
- A first text with words such as "all rights reserved" or "non-commercial" holds nothing either, but `status` quotes it for a month.
- For `ckan`, a record under a licence that the source has not had before holds it.

## Quarantine

A body that cannot be read is stored like any other, as served, and marked `quarantined`. The last readable body of the same page
stays beside it and is the one that is used. When the reader is mended, the stored body is read again with no request.

- When no page of a source can be read, the source fails.
- A file of a collection that cannot be read becomes a row that says so, and is not quarantined.
- A stored file of a collection that is damaged is left out of the tables, and `status` asks for a person.

Every page or file in a snapshot has one of these:

| Status | Means |
|---|---|
| `landed` | new, or different from last time |
| `unchanged` | the same bytes as last time |
| `quarantined` | stored, but cannot be read |
| `gone` | the publisher no longer has it (not used yet; a file that is gone is counted as a failed file) |

## Failures

Each failure has one of five classes, which are what `status` and the public [state of each source](data.md) show.

| Class | Means | Tried again by itself |
|---|---|---|
| `transient` | no answer, or a temporary error | yes, within the request and on later runs |
| `refused` | the publisher refused, after [every step](fetching.md#refusals) | on later runs |
| `changed_shape` | the answer is not what it used to be | on later runs; a person should look |
| `invalid` | the entry, or something it needs here, cannot be used | on later runs; a person has to mend it |
| `resource` | a limit on memory, disk, time or size was reached | on later runs; a larger source may need another mode |

The waits between those runs are the same for every class: a day, then two, four and at most seven.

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

A host that keeps failing is [left alone](fetching.md#hosts) for a day by every command, `run` included.

## Tests

Where a connector's real answer is small enough, one is recorded with `check --record`; the other connectors run on answers that the tests
write. The tests need no network, so a change in
a connector that would read a publisher differently fails before it is merged
([contract suite](../../tests/minetl/rebuild/test_connector_contract.py)).

The code is in [`landing/check.py`](../../src/minetl/landing/check.py), [`landing/quarantine.py`](../../src/minetl/landing/quarantine.py) and
[`runner/holds.py`](../../src/minetl/runner/holds.py).
