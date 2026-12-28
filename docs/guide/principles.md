# Principles

The promises minetl works under, why each is there, and what makes it hold. They are the project owner's decisions, recorded with a `D` number in
the [decision log](../DECISIONS.md).

## Publication

```mermaid
flowchart TB
    source["Data that a government<br/>offers to the public"] --> terms{"Do its terms forbid<br/>passing it on?"}
    terms -->|yes| here(["Kept on our machine;<br/>only our record is public"])
    terms -->|no| stated{"Is a licence<br/>stated?"}
    stated -->|yes| credit(["Published, with<br/>credit and licence"])
    stated -->|no| unknown(["Published, with credit and<br/>marked as not stated"])
    credit --> objects["A publisher objects"]
    unknown --> objects
    objects --> down(["Taken down"])
```

What the terms say can change later. Where a publisher's own answers state them, a new text [holds the source](checks.md#licences) until a
person has read it. Taking a source down is [one command](publishing.md#withdrawal).

| Rule | What makes it hold | Decision |
|---|---|---|
| Public data is open by default. A missing licence is recorded as not stated, never as an open one | only `redistribute: no` keeps a source back, checked again just before it is sent | D177 |
| Data is published as the publisher served it: nothing removed, hidden or corrected | raw files are kept by their SHA-256; tables keep the publisher's columns | D176 |
| What minetl adds is in tables of its own that point back to the source | the two datasets, and `origin` on each value | D176 |
| A wrong record is reported in a public list, not changed | [corrections](corrections.md) | D176 |
| Each source has a card with its publisher, credit and licence | cards are made from the catalogue | D180 |
| Every row of the shared tables that comes from one source carries that source's licence | the licence is a column | D173 |

## Access

| Rule | What makes it hold | Decision |
|---|---|---|
| Publishers' servers are slow and shared: one request at a time to each, with a pause | one [HTTP client](../../src/minetl/services/http.py) for every connector and command | D83 |
| Nothing is asked for twice | [change markers](fetching.md#changes), and what has already arrived | D79 |
| A plain request says that it is minetl, and links to this project; one server that answers only an ordinary browser's headers is sent those instead | `User-Agent`, and `fetch.yaml` | D83 |
| A refusal is met with the [same steps](fetching.md#refusals) each time | the client climbs them; no connector has its own | D83 |
| It never solves a CAPTCHA, logs in, or uses credentials found in a site's code | there is no code for it, and a challenge page counts as a refusal | D83, D175 |
| A source is called blocked only after a [test beside a browser](checks.md#diagnosis) | a test reads the note of every blocked entry | D175 |
| A block stands, unless the owner decides otherwise for that source | `not_filled: blocked`, with the date of the test | D175 |
| Certificates are always verified. Where a listed server leaves out a public intermediate certificate, minetl supplies it, for that host alone | `host_ca` in `fetch.yaml` | D70, D179 |

## Safety

| Rule | What makes it hold |
|---|---|
| Nothing in our own words says or implies that a mine is open, safe or accessible | review; a publisher's own words are kept as they are |
| No key, password or token in code, logs, output or commits | errors are printed without local values, and a fetch record that looks like it has one is not sent |
| Checks of data print counts, not rows | commands print counts. Two show a value because it is what they are for: `probe` the start of an answer, `errata draft` the value to correct |

## Changes

| Rule | What makes it hold | Decision |
|---|---|---|
| When a schema or an id changes, everything is made again from the stored originals. There are no old forms to support | [publishing](publishing.md) replaces whole tables | D174 |
| Nothing is built without a written requirement | OpenSpec: [contributing](../../CONTRIBUTING.md) | |
| The framework's own way comes first; one of ours needs the owner's agreement | a [decision record](../minetl/rebuild/adr) for each | |
| The pipeline that feeds the live site is frozen until this one can replace it | only fixes for live breakage or security | D172 |
