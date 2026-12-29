# Guide

How minetl works, one part at a time. It is published, with search, at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.

```mermaid
flowchart LR
    start["<b>Start</b><br/>the idea, the data"] --> design["<b>Design</b><br/>how it works"]
    design --> use["<b>Use</b><br/>running it"] --> extend["<b>Extend</b><br/>sources, connectors"]
```

| | Page | Answers |
|---|---|---|
| **Start** | [Concepts](concepts.md) | What is the idea? |
|  | [Cases](cases.md) | Which problems does it solve, and how? |
|  | [Data](data.md) | How do I read it, and follow a value back? |
|  | [Sources](sources.md) | Which sources are there, and which are read? |
| **Design** | [Architecture](architecture.md) | What are the parts, and why is it built so? |
|  | [Pipeline](pipeline.md) | What happens to one source, from end to end? |
|  | [Loading](loading.md) | How does data get from a publisher to a reader, and what fills a gap? |
|  | [Policies](policies.md) | What is loaded, when, how much and in what order? |
|  | [Unify](unify.md) | How will many sources become one record a site? (agreed, being built) |
|  | [Fetching](fetching.md) | How is a source read, and when is it skipped? |
|  | [Checks](checks.md) | What has to pass before data is public? |
|  | [Publishing](publishing.md) | How does it reach Hugging Face? |
|  | [Schema](schema.md) | What is in the datasets? |
|  | [Principles](principles.md) | What does minetl promise on access, licences and safety? |
| **Use** | [CLI](cli.md) | How do I run it? |
|  | [Runs](runs.md) | What does a run do, and what do the states mean? |
|  | [Settings](settings.md) | What can be set, and which limits hold? |
|  | [Corrections](corrections.md) | What if a publisher's record is wrong? |
| **Extend** | [Catalogue](catalogue.md) | How does a new source get in? |
|  | [Connectors](connectors.md) | Which protocols are read, with which options? |
|  | [Plugins](plugins.md) | How do I write a connector? |
| **Project** | [Roadmap](roadmap.md) | What is built, and what comes next? |
|  | [Glossary](glossary.md) | What does a word mean? |

The **unify layer**, which turns source tables into shared ones, has a new design, agreed on 28 December 2026. [Unify](unify.md) describes it,
and its building has begun. What is published of the layer today is in the [schema](schema.md#unify).

## Maintenance

These files are the only copy: the website is built from them whenever they change on `main`. The references (connectors, sources,
settings, limits, commands, and the examples and base class of Plugins) are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

A check fails when they differ, when a connector, source state or setting is missing, when a link leads nowhere, or when a drawing does
not draw. A pull request that changes how a part works changes its page too. How to write a page is in the
[docs skill](../../.agents/skills/minetl-docs/SKILL.md), which coding agents load by themselves.

This guide explains. What the software must do is in [`openspec/specs`](../../openspec/specs), why it is built this way
is in the [design](../minetl/rebuild/PLAN.md) and its [decision records](../minetl/rebuild/adr), and how the work is run is
in [OPERATING.md](../minetl/rebuild/OPERATING.md).
