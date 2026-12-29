# Principles

The promises minetl keeps to publishers and to readers: what is published, how publishers' servers are treated, and what is never
said. Each is listed with the mechanism that makes it hold, because a promise without one is only an intention.

## Publication

Government data that is offered to the public is published here, with credit, unless the publisher's own terms rule out passing it
on. A licence that is not stated is recorded as not stated, never as an open one.

<!-- figure: publication -->

| Rule | What makes it hold |
|---|---|
| Public data is open by default | only `redistribute: no` keeps a source back, and it is checked again just before anything is sent |
| Data is published as the publisher served it: nothing removed, hidden or corrected | raw files are kept by their SHA-256; tables keep the publisher's columns |
| What minetl adds is in tables of its own that point back to the source | the two datasets, and `origin` on each value |
| A wrong record is reported in a public list, not changed | [corrections](corrections.md) |
| Each source has a card with its publisher, credit and licence | cards are made from the catalogue |
| Every row of the unified tables that comes from one source carries that source's licence | the licence is a column |
| Terms can change later | where a publisher's answers state them, a new text [holds the source](checks.md#licences) until a person has read it |
| A publisher can object | taking a source down is [one command](publishing.md#withdrawal) |

## Access

Publishers' servers are slow, shared and not ours. The rules are built into the one client that every request goes through.

| Rule | What makes it hold |
|---|---|
| One request at a time to each host, with a pause | one [HTTP client](../../src/minetl/services/http.py) for every connector and command |
| Nothing is asked for twice | [change markers](fetching.md#changes), and what has already arrived |
| A plain request says that it is minetl, and links to this project. One server that answers only an ordinary browser's headers is sent those instead | `User-Agent`, and the hosts' settings in `fetch.yaml` |
| A refusal is met with the [same steps](fetching.md#refusals) each time | the client climbs them; no connector has its own |
| It never solves a CAPTCHA, logs in, or uses credentials found in a site's code | there is no code for it, and a challenge page counts as a refusal |
| A source is called blocked only after a [test beside a browser](checks.md#diagnosis) | a test reads the note of every blocked entry |
| A block stands. Reading a blocked source another way is decided for that source alone, by a person, on its licence and terms | `not_filled: blocked`, with the date of the test |
| TLS certificates are always verified. Where a listed server leaves out a public intermediate certificate, minetl supplies it, for that host alone | `host_ca` in `fetch.yaml` |

## Safety

Old mine workings are dangerous. The data describes records, not places as they are today.

| Rule | What makes it hold |
|---|---|
| Nothing in minetl's own words says or implies that a mine is open, safe or accessible | review; a publisher's own words are kept as they are |
| A term that says something about access or safety is never added by a model alone | it is one of the three things a person is always [asked](unify.md#adaptation) *(draft)* |
| No key, password or token in code, logs, output or commits | errors are printed without local values, and a fetch record that looks like it has one is not sent |
| Checks of data print counts, not rows | commands print counts. Two show a value because it is what they are for: `probe` the start of an answer, `errata draft` the value to correct |

## Change

The published data can change at any time, and is never patched forward.

| Rule | What makes it hold |
|---|---|
| When a schema or an id changes, everything is made again from the stored originals. There are no migrations and no old forms to support | [publishing](publishing.md) replaces whole tables, and a version is a commit |
| Nothing is built without a written requirement | each change states its scenarios first: [contributing](../../CONTRIBUTING.md) |
| A framework's own way comes before one of ours | what is ours is small, and named as such where it appears |
