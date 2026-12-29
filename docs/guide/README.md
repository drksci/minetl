# Guide

How minetl works, one part at a time. It is published, with search, at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.
A page marked *draft* describes a part that is designed and not yet built.

| | Page | Answers |
|---|---|---|
| **Start** | [Concepts](concepts.md) | Why does this exist, and what is different about it? |
|  | [Cases](cases.md) | Which problems does it solve, and how? |
|  | [Data](data.md) | What is published, and how do I read it? |
|  | [Sources](sources.md) | Which sources are there, and which are read? |
| **Design** | [Architecture](architecture.md) | What are the parts, and why is it built so? |
|  | [Loading](loading.md) | What is loaded, when, and what fills a gap? |
|  | [Fetching](fetching.md) | How is a source read, and when is it skipped? |
|  | [Checks](checks.md) | What has to pass before data is public? |
|  | [Publishing](publishing.md) | How does it reach the lake? |
|  | [Unify](unify.md) | How do many sources become one record a site? (draft) |
|  | [Serve](serve.md) | How would an application get one small answer? (draft) |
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

## Maintenance

These files are the only copy: the website is built from them whenever they change on `main`. The references (connectors, sources,
settings, limits, commands, and the examples and base class of Plugins) are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

A check fails when they differ, when a connector, source state or setting is missing, when a link leads nowhere, or when a figure
does not draw. A pull request that changes how a part works changes its page too.
