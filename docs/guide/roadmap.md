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

## Draft

These are designed, and described where they belong. Each section there is marked Draft, and says what happens today.

| Part | Read on |
|---|---|
| Streaming, page by page, into the tables and out to an application | [Read](read.md#streaming), [API](api/write.md#loading) |
| Polyfills: from formulas, documents and AI, lazy, sync or async, by rule | [Polyfill](polyfill.md) |
| An API over the unified tables | [API](api.md) |
| Corrections that take effect | [Errata](errata.md) |
| Tables split by area | [Write](write.md#partitions) |
| Schedules, several computers, and tracing | [Runs](runs.md#schedule) |

How a part gets from an idea to "built" is in [contributing](../../CONTRIBUTING.md).
