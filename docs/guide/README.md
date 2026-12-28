# The minetl guide

How minetl works, one part at a time, with a drawing of each. It is published, with search, at
**[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.

```mermaid
flowchart LR
    subgraph start ["Start"]
        concepts["Concepts"]
        using["Using the data"]
    end
    subgraph works ["How it works"]
        architecture["Architecture"] --> layer["Source layer"]
        layer --> connectors["Connectors"]
        layer --> fetching["Fetching"] --> checks["Checks and holds"] --> publishing["Publishing"]
        layer --> running["A run"]
        architecture --> model["Data model"]
    end
    subgraph part ["Take part"]
        adding["Adding a source"]
        corrections["Corrections"]
        roadmap["Roadmap"]
    end
    concepts --> architecture
    connectors --> adding
    model --> corrections
```

| Page | Answers |
|---|---|
| [Concepts](concepts.md) | What do the words mean? |
| [Using the data](using-the-data.md) | How do I read it, and follow a value back? |
| [Architecture](architecture.md) | What are the parts, where do they run, and why is it built so? |
| [Source layer](source-layer.md) | What happens to one source, from the publisher to Hugging Face? |
| [Connectors](connectors.md) | How is each kind of publisher read, and with which options? |
| [Fetching](fetching.md) | How is a source loaded, and what happens when it is unchanged, short or refused? |
| [Checks and holds](checks.md) | What has to pass before data is public, and who decides when it does not? |
| [Publishing](publishing.md) | How does it reach Hugging Face, and what is not sent? |
| [Policies](policies.md) | Which rules hold for access, licences, changes and safety? |
| [Sources](sources.md) | Which sources are there, which are read, and why are the others not? |
| [A run](running.md) | What does a run do, in what order, and what happens when something fails? |
| [Data model](data-model.md) | What is in the datasets, and how do the tables fit together? |
| [Adding a source](adding-a-source.md) | How does a new source get in? |
| [Corrections](corrections.md) | What happens when a publisher's record is wrong? |
| [Settings and limits](settings.md) | What can an entry say, and which numbers does a run keep to? |
| [Commands](commands.md) | What can be run, with which options? |
| [Roadmap](roadmap.md) | What is built, and what comes next? |

The **intermediate layer**, which turns source tables into shared ones, is being redesigned. Its page is written when the
design has passed its review. What is published of it today is in the [data model](data-model.md#the-shared-tables).

## Keeping it true

These files are the only copy: the website is built from them whenever they change on `main`. The references (connectors, sources,
settings, limits and commands) are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

A check fails when they differ, when a connector, source state or setting is missing, when a link leads nowhere, or when a drawing does
not draw. A pull request that changes how a part works changes its page too. How to write a page is in the
[docs skill](../../.agents/skills/minetl-docs/SKILL.md), which coding agents load by themselves.

This guide explains. What the software must do is in [`openspec/specs`](../../openspec/specs), why it is built this way
is in the [design](../minetl/rebuild/PLAN.md) and its [decision records](../minetl/rebuild/adr), and how the work is run is
in [OPERATING.md](../minetl/rebuild/OPERATING.md).
