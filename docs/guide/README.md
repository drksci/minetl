# The minetl guide

How minetl works, one part at a time, with a drawing of each. Start with the first page and stop when you have what you
need.

```mermaid
flowchart LR
    overview["<b>Overview</b><br/>the README"] --> layer["<b>Source layer</b><br/>one source, end to end"]
    layer --> connectors["<b>Connectors</b><br/>how publishers are read"]
    connectors --> sources["<b>Sources</b><br/>every one, by country"]
    layer --> running["<b>A run</b><br/>order, states, failures"]
    layer --> model["<b>Data model</b><br/>what is published"]
    connectors --> adding["<b>Adding a source</b>"]
    model --> corrections["<b>Corrections</b>"]
```

| Page | Answers |
|---|---|
| [Overview](../../README.md) | What is minetl, and what does it publish? |
| [Source layer](source-layer.md) | What happens to one source, from the publisher to Hugging Face? |
| [Connectors](connectors.md) | How is each kind of publisher read, and with which options? |
| [Sources](sources.md) | Which sources are there, which are read, and why are the others not? |
| [A run](running.md) | What does a run do, in what order, and what happens when something fails? |
| [Data model](data-model.md) | What is in the datasets, and how do the tables fit together? |
| [Adding a source](adding-a-source.md) | How does a new source get in? |
| [Corrections](corrections.md) | What happens when a publisher's record is wrong? |

The **intermediate layer**, which turns source tables into shared ones, is being redesigned. Its page is written when the
design has passed its review. What is published of it today is in the [data model](data-model.md#the-shared-tables).

## Keeping it true

The connector reference and the list of sources are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

A test fails when they differ, when a connector, source or state is missing, or when a link leads nowhere. A pull request
that changes how a part works changes its page too.

This guide explains. What the software must do is in [`openspec/specs`](../../openspec/specs), why it is built this way
is in the [design](../minetl/rebuild/PLAN.md) and its [decision records](../minetl/rebuild/adr), and how the work is run is
in [OPERATING.md](../minetl/rebuild/OPERATING.md).
