# Guide

How minetl works, one part at a time. It is published, with search, at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.
A page marked *draft* describes a part that is designed and not yet built.

| | Page | Answers |
|---|---|---|
| **Start** | [Quickstart](quickstart.md) | How do I get from nothing to a map? |
|  | [Why](why.md) | Which problem is this for, and why not an existing tool? |
|  | [How](how.md) | How does it answer nine common problems? |
|  | [Concepts](concepts.md) | Which ideas carry the design? |
|  | [Architecture](architecture.md) | What are the parts, and why is it built so? |
| **[Data](data.md)** | [Columns](columns.md) | What does each column and code mean? |
|  | [Coverage](coverage.md) | Which sources are there, by country? |
|  | [Questions](questions.md) | May I use it, how good is it, and what if it is wrong? |
| **[Examples](examples.md)** | [Ten programs](examples.md) | What can I run, right now? |
| **[Source](source.md)** | [Pull](pull.md) | What is taken, when, and how much of it? |
|  | [Read](read.md) | How is a public server asked politely, and what if it answers badly? |
|  | [Write](write.md) | How is it stored, split into files, checked and made public? |
|  | [Errata](errata.md) | What if a publisher's record is wrong? (draft) |
| **[Unify](unify.md)** | [Read](unify/read.md) | What does it take from the source layer? (draft) |
|  | [Ontology](ontology.md) | What is the shared model, and how does it grow? (draft) |
|  | [Map](map.md) | How does a publisher's column get its meaning? (draft) |
|  | [Match](match.md) | When are two records the same site? (draft) |
|  | [Polyfill](polyfill.md) | How does a gap get a value, and within which budget? (draft) |
|  | [Write](unify/write.md) | Which tables come out, and how are they published? (draft) |
|  | [Ripple](ripple.md) | What is made again when something changes? (draft) |
| **[API](api.md)** | [Read](api/read.md) | How does an application ask for a site, over REST or GraphQL? (draft) |
|  | [Write](api/write.md) | How does it ask for what is missing, and how much work would that be? (draft) |
|  | [Cache](cache.md) | How is an answer found, and how long is it kept? (draft) |
| **[Operate](operate.md)** | [Runs](runs.md) | What does a run do, and what if something fails? |
|  | [Settings](settings.md) | What can be set, and which limits hold? |
|  | [CLI](cli.md) | How is it installed, and which command does what? |
| **[Extend](extend.md)** | [Catalogue](catalogue.md) | How does a new source get in? |
|  | [Connectors](connectors.md) | Which protocols are read, with which options? |
|  | [Plugins](plugins.md) | How do I write a connector? |
| **[Reference](reference.md)** | [Principles](principles.md) | What does minetl promise on access, licences and safety? |
|  | [Roadmap](roadmap.md) | What is built, and what comes next? |
|  | [Glossary](glossary.md) | What does a word mean? |
|  | [Contributing](../../CONTRIBUTING.md) | How is the code set up, checked and changed? |

This guide explains how minetl works. What is in the data today is on the [live page](https://drksci.com/dossier/minetl), which is written
from the data itself.

## Maintenance

These files are the only copy: the website is built from them whenever they change on `main`. The references (connectors, reasons,
settings, limits, commands, and the examples and base class of Plugins) are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

A check fails when they differ, when a connector, source state or setting is missing, when a link leads nowhere, or when a figure
does not draw. A pull request that changes how a part works changes its page too.
