# Roadmap

What works today, what is being built, and what comes after. minetl is built one layer at a time: a layer is specified, built and
proven before the next one starts, so what is marked as built can be relied on.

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
| The unify layer | every unified value is made by the new design, and can be followed back to its publisher | [Ontology](ontology.md) (draft) |
| Dataset cards in one layout | each published source and table has a card written from its files | [Data](data.md#cards) |
| A repository that is not only Hugging Face | the same run publishes to a folder or an S3 bucket by changing one setting | [Write](write.md#repository) (draft) |

## Next

| Part | What it adds | Read on |
|---|---|---|
| Documents | the text of reports, and values read from them with the page and the quote | [Polyfill](polyfill.md#documents) (draft) |
| Rules | gaps filled for chosen records, inside a stated budget | [Polyfill](polyfill.md#rules) (draft) |
| Corrections applied | a person's correction takes effect where the unified tables are made | [Corrections](corrections.md) |
| Tables split by area | a map or a query reads only the files for the place it asks about | [Write](write.md#partitions) (draft) |
| An API over the unified tables | an application asks for one site, or the sites in a box, and gets the source of each value | [API](api.md) (draft) |
| Scheduled runs | a run starts by itself; today a person starts it | [Runs](runs.md) |

How a part gets from an idea to "built" is in [contributing](../../CONTRIBUTING.md).
