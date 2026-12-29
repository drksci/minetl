# Roadmap

What works today, what is being built, and what comes after. minetl is built one layer at a time: a layer is specified, built and
proven before the next one starts, so what is marked as built can be relied on.

<!-- figure: roadmap -->

There are no dates. A part is finished when its checks pass, and a page of this guide loses its Draft mark when what it describes
is built.

## Built

| Part | Proven by | Read on |
|---|---|---|
| The source layer: every catalogued source is read, or says why not | the [list of sources](sources.md), with the state of each | [Architecture](architecture.md#pipeline) |
| Connectors for the protocols that publishers use | one contract suite that every connector passes, with no network | [Connectors](connectors.md) |
| Incremental, resumable runs | a killed run goes on where it stopped; bytes that did not change make nothing again | [Fetching](fetching.md) |
| Checks, holds and quarantine | the last good copy stays until a better one has passed | [Checks](checks.md) |
| Two public datasets, with a card for each source | `verify` reads the published bytes back and compares them | [Data](data.md) |
| A first version of the unified tables | published in `minetl-facets` | [Data](data.md#unify) |

## Building

| Part | Done when | Read on |
|---|---|---|
| The unify layer | every unified value is made by the new design, and can be followed back to its publisher | [Unify](unify.md) (draft) |
| Dataset cards in one layout | each published source and table has a card written from its files | [Data](data.md#cards) |
| A lake that is not only Hugging Face | the same run publishes to a folder or an S3 bucket by changing one setting | [Publishing](publishing.md#lake) (draft) |

## Next

| Part | What it adds | Read on |
|---|---|---|
| Documents | the text of reports, and values read from them with the page and the quote | [Unify](unify.md#documents) (draft) |
| Rules | gaps filled for chosen records, inside a stated budget | [Loading](loading.md#rules) (draft) |
| Corrections applied | a person's correction takes effect where the unified tables are made | [Corrections](corrections.md) |
| The serve layer | one site, or the sites in a box, answered over HTTP from the unified tables, with credit and the reason for every gap | [Serve](serve.md) (draft) |
| Scheduled runs | a run starts by itself; today a person starts it | [Runs](runs.md) |

How a part gets from an idea to "built" is in [contributing](../../CONTRIBUTING.md).
