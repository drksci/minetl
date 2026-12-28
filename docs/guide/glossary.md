# Glossary

The words this guide uses. Each means one thing.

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

## Layers

| Word | Means | For example |
|---|---|---|
| **Source layer** | what each publisher served, unchanged, and tables of it in their own columns | the dataset `minetl-source` |
| **Unify layer** | the same facts in one vocabulary, one record a site | the dataset `minetl-facets` |
| **Policy** | what decides which data is loaded, when and in what order | `cadence: weekly` |
| **Rule** | a policy for single records; designed, not built | the reports of the 25 deepest sites |
| **Lake** | where both layers are published, as open files | the live minetl's, on Hugging Face |
| **Mapping** | what a publisher's column means in the shared vocabulary | `DEPTH_FT` is `depth_m`, in feet |

## Fetching

| Word | Means | For example |
|---|---|---|
| **Catalogue** | the list of every source, as files of settings | [`catalog/sources`](../../catalog/sources) |
| **Source** | one thing a publisher serves | Queensland's mineral occurrences, `au_qld_minocc` |
| **Connector** | the code that reads one protocol, for every source that uses it | [`arcgis`](connectors.md#arcgis) |
| **Unit** | the smallest piece that is fetched by itself | one page of a table, one PDF |
| **Change marker** | what a small request says about change | an edit date, an ETag, a row count |
| **Due** | worth asking again, by how often the source changes | a weekly source, eight days on |

## Storing

| Word | Means | For example |
|---|---|---|
| **Body** | the bytes of one answer, exactly as served | the JSON of page 3 |
| **Blob** | one file's content, whatever address it came from | a report's PDF, in `blob` |
| **File origin** | one address at which a publisher offers a file | a row of `blob_origin` |
| **SHA-256** | a fingerprint of those bytes, and the name they are kept under | the same file twice in one source is kept once |
| **Snapshot** | the record of one fetch: every unit, its fingerprint and size | what a source held on one day |
| **Source table** | the bodies decoded, in the publisher's own columns | `tables/au_act_minocc/data` |
| **Key** | the column that tells the rows of a source table apart: `stated` by the service, or `found` by minetl | `objectid` |
| **Row hash** | a fingerprint of what one row says | `minetl_row_hash` |

## Joining

| Word | Means | For example |
|---|---|---|
| **Facet** | a table that minetl makes, on the model all sources share | `site` |
| **Statement** | one value that one source gives for one thing | "this source calls it Mount Example" |
| **Site** | one mine, prospect or occurrence, whoever recorded it | the records of two agencies, as one |
| **Origin** | how a value came to be | `source`, `derived` or `inferred` |
| **Conflict** | sources that disagree, kept and not hidden | two depths for one shaft |
| **Erratum** | our note that a publisher's record is wrong, with evidence | a point that falls in the sea |

## Code

The code uses a stricter vocabulary, written down in its [glossary](../minetl/rebuild/GLOSSARY.md). There a connector is called an
*adapter*, and a change marker a *watermark*.
