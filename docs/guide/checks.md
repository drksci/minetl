# Checks and holds

What a source has to pass between the publisher's answer and the public dataset, and who decides when it does not. One rule
holds everywhere: **the last good copy stays until a better one has passed.**

## From an answer to the public

```mermaid
flowchart TB
    answer["The publisher's answer"] --> whole{"All of it<br/>there?"}
    whole -->|short| retry(["Refused:<br/>tried again later"])
    whole -->|far smaller| held(["<b>Held</b><br/>until a person accepts"])
    whole -->|yes| readable{"Can it<br/>be read?"}
    readable -->|a page cannot| aside(["That page is set aside"])
    readable -->|yes| columns{"Columns we use<br/>still there?"}
    columns -->|no| held
    columns -->|yes| send{"Safe<br/>to send?"}
    send -->|no| kept(["Not sent,<br/>and it says why"])
    send -->|yes| public[("Hugging Face")]
```

| Check | When it does not pass |
|---|---|
| The entry has only keys and options that exist | the source fails, and the message names the key that may have been meant |
| There is room on the disk | the run removes what it can make again; still too little, it does not start |
| Every record that the publisher counts has come | the fetch is refused; for ArcGIS the message names the rows that are missing |
| The fetch is not far smaller than the last one | held |
| Each body can be read | the unreadable one is quarantined, and its last readable body stays in use |
| Each row has the shape that the entry states, where it states one | the body is refused whole, with the first faults named |
| The columns that the shared tables use are there, with the same type | held |
| No record of the fetch has what looks like a password or a key | nothing of that source is sent |
| The public dataset has no other bytes under the same raw or snapshot path | nothing of that source is sent |
| Only a few published site ids would disappear | `site` is held: the shared tables are not published |

## Holds

A hold is for a change that may be right, but that a program should not decide. The source keeps its last good data, and `status`
says why it is held and how to release it.

| Held because | `run --accept …` does |
|---|---|
| the fetch was far smaller, or listed nothing | fetches the source again and takes what comes |
| a column that is used is gone, or has another type | builds the shared tables without it |
| many site ids would disappear (`site`) | publishes the shared tables without them |

Accepting works once. If the same thing happens again, the source is held again.

## Set aside

A body that cannot be read is stored like any other, as served, and marked `quarantined`. The last readable body of the same page
stays beside it and is the one that is used. When the reader is mended, the stored body is read again with no request.

Every page or file in a snapshot has one of these:

| Status | Means |
|---|---|
| `landed` | new, or different from last time |
| `unchanged` | the same bytes as last time |
| `quarantined` | stored, but cannot be read |
| `gone` | the publisher no longer has it (reserved; a file that is gone is counted as a failure of the run today) |

## Kinds of failure

Each failure has one of five classes, which are what `status` and the public [state of each source](using-the-data.md) show.

| Class | Means | Tried again by itself |
|---|---|---|
| `transient` | no answer, or a temporary error | yes, within the request and on later runs |
| `refused` | the publisher refused, after [every step](fetching.md#when-we-are-refused) | on later runs, less and less often |
| `changed_shape` | the answer is not what it used to be | on later runs; a person should look |
| `invalid` | the entry, or something it needs here, cannot be used | on later runs; a person has to mend it |
| `resource` | a limit on memory, disk, time or size was reached | on later runs; a larger source may need another mode |

## Is it them, or us?

`check <source>` reads one record and says whether the source still works: the publisher answers, a page arrives, it can be read, a
row comes out, and the key column is there. It stores nothing.

`probe --compare <source>` asks the same address with our client and with an ordinary headless browser, after a control site that must
answer both.

| Our client | The browser | Then |
|---|---|---|
| served | | it works |
| not served | served | our client is at fault, and is mended |
| no answer | no answer | the server is down: try another day |
| refused | refused | the source is blocked, and what happens is [a decision](policies.md#access) |

A host that keeps failing is remembered, and is left alone for a day by every command that a person runs.

## Checked without a publisher

A real answer of each connector is recorded once, with `check --record`. The tests read those recordings with no network, so a change in
a connector that would read a publisher differently fails before it is merged
([contract suite](../../tests/minetl/rebuild/test_connector_contract.py)).

The code is in [`landing/check.py`](../../src/minetl/landing/check.py), [`landing/quarantine.py`](../../src/minetl/landing/quarantine.py) and
[`runner/holds.py`](../../src/minetl/runner/holds.py).
