# Concepts

The words this guide uses, from the outside in. Each means one thing.

```mermaid
flowchart TB
    entry["<b>Entry</b><br/>in the catalogue"] -->|describes| source["<b>Source</b>"]
    entry -->|names| connector["<b>Connector</b>"]
    connector -->|lists| unit["<b>Units</b><br/>pages or files"]
    unit -->|arrive as| body["<b>Bodies</b><br/>known by SHA-256"]
    snapshot["<b>Snapshot</b><br/>one fetch"] -->|names| body
    body -->|decode into| table["<b>Source tables</b>"]
    table -->|say things as| statement["<b>Statements</b>"]
    statement -->|are about| site["<b>Site</b>"]
```

## Reading publishers

| Word | Means | For example |
|---|---|---|
| **Catalogue** | the list of every source, as files of settings | [`catalog/sources`](../../catalog/sources) |
| **Source** | one thing a publisher serves | Queensland's mineral occurrences, `au_qld_minocc` |
| **Connector** | the code that reads one protocol, for every source that uses it | [`arcgis`](connectors.md#arcgis) |
| **Unit** | the smallest piece that is fetched by itself | one page of a table, one PDF |
| **Change marker** | what a small request says about change | an edit date, an ETag, a row count |
| **Due** | worth asking again, by how often the source changes | a weekly source, eight days on |

## Keeping what they serve

| Word | Means | For example |
|---|---|---|
| **Body** | the bytes of one answer, exactly as served | the JSON of page 3 |
| **SHA-256** | a fingerprint of those bytes, and the name they are kept under | the same file twice in one source is kept once |
| **Snapshot** | the record of one fetch: every unit, its fingerprint and size | what a source held on one day |
| **Source table** | the bodies decoded, in the publisher's own columns | `tables/au_act_minocc/data` |

## Making one picture of many sources

| Word | Means | For example |
|---|---|---|
| **Facet** | a table that minetl makes, on the model all sources share | `site` |
| **Statement** | one value that one source gives for one thing | "this source calls it Mount Example" |
| **Site** | one mine, prospect or occurrence, whoever recorded it | the records of two agencies, as one |
| **Origin** | how a value came to be | `source`, `derived` or `inferred` |
| **Conflict** | sources that disagree, kept and not hidden | two depths for one shaft |
| **Erratum** | our note that a publisher's record is wrong, with evidence | a point that falls in the sea |

## Four promises

1. **The source is not altered.** What a publisher said is published as they said it. Anything we add is in another table.
2. **Every value can be followed back** to the source, the record and the bytes that said it.
3. **Nothing is done twice.** Data that has not changed is not decoded or sent again. Where a publisher can say reliably that
   nothing changed, it is not fetched again either, for up to 30 days.
4. **A gap has a reason.** A source that is not read is [listed](sources.md) with why.

The code uses a stricter vocabulary, written down in its [glossary](../minetl/rebuild/GLOSSARY.md). There a connector is called an
*adapter*, and a change marker a *watermark*.
