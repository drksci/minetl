# Roadmap

What works today, what is being built, and what comes after. The source layer works, and two additions to it are designed: other public stores, and errata. The unify layer has a first version, made
before its design was settled, and is being replaced by the one this guide describes.

<!-- figure: roadmap -->

There are no dates. A part is finished when its checks pass, and a page of this guide loses its Draft mark when what it describes
is built.

## Built

| Part | Proven by | Read on |
|---|---|---|
| The source layer: every catalogued source is read, or says why not | `status`, which puts each source in one state | [Architecture](architecture.md#pipeline) |
| Connectors for the protocols that publishers use | one contract suite that every connector passes, with no network | [Connectors](connectors.md) |
| Incremental, resumable runs | a killed run goes on where it stopped; bytes that did not change make nothing again | [Read](read.md#resume) |
| Checks, holds and quarantine | the last good copy stays until a better one has passed | [Write](write.md#checks) |
| Two public datasets, with a card for each source | `verify` reads the published bytes back and compares them | [Data](data.md) |
| A first version of the unified tables | published in `minetl-facets` | [Data](data.md#unify) |

## Building

| Part | Done when | Read on |
|---|---|---|
| The unify layer | every unified value is made by the new design, and can be followed back to its publisher | [Model](model.md) (draft) |
| A public store that is not only Hugging Face | the same run publishes to a folder or an S3 bucket by changing one setting | [Store](store.md) (draft) |

## Next

| Part | What it adds | Read on |
|---|---|---|
| Documents | values read from reports, with the page and the quote; the text of one publisher's reports is published already | [Polyfill](polyfill.md#documents) (draft) |
| Rules | gaps filled for chosen records, inside a stated budget | [Polyfill](polyfill.md#rules) (draft) |
| Corrections applied | a person's correction takes effect where the unified tables are made | [Errata](errata.md) |
| Tables split by area | a map or a query reads only the files for the place it asks about | [Write](write.md#partitions) (draft) |
| An API over the unified tables | an application asks for one site, or the sites in a box, and gets the source of each value | [Read](api/read.md) (draft) |
| Tracing | [OpenTelemetry](https://opentelemetry.io) spans over a whole run, from a request to the commit, so time and cost can be read for each step; today only requests are marked, and nothing collects them | [Runs](runs.md) |
| Streaming | one page at a time from the server to the table; today a response goes to disk as it arrives, and each page or file is then read whole into memory, one at a time | [Read](read.md) |
| Scheduled runs | a run starts by itself; today a person starts it | [Runs](runs.md) |
| Several computers sharing one catalogue | each takes sources that no other has, with a lease that runs out if it stops | [Runs](runs.md) |

How a part gets from an idea to "built" is in [contributing](../../CONTRIBUTING.md).
