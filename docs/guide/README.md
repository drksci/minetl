# Guide

How minetl works, one part at a time. It is published, with search, at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.
A page marked *draft* describes a part that is designed and not yet built.

| | Page | Answers |
|---|---|---|
| **Start** | [Run it](https://drksci.github.io/minetl/#run) | How do I run it on my own computer? |
|  | [Why](why.md) | Which problem is this for, and why not an existing tool? |
|  | [Concepts](concepts.md) | Which ideas carry the design? |
|  | [Architecture](architecture.md) | What are the parts, and why is it built so? |
| **[Examples](examples.md)** | [Twins](examples/twins.md) | How do two records of one house become one? |
|  | [Versions](examples/versions.md) | What did an office change in its list? |
|  | [Mine](examples/mine.md) | What do five public lists say about one real mine? |
|  | [Slip](examples/slip.md) | Where does a number come from that cannot be right? |
|  | [Reports](examples/reports.md) | How do I search the text of old reports? |
|  | [Basins](examples/basins.md) | Which rivers do abandoned mines drain to? |
|  | [Publisher](examples/publisher.md) | How do I read a real public server? |
|  | [Gap](examples/gap.md) | How is a missing number found? (draft) |
|  | [Typo](examples/typo.md) | How is a wrong number corrected? (draft) |
|  | [Flood](examples/flood.md) | Can it work out what no office publishes, from terrain, water and rain? |
|  | [Newcomer](examples/newcomer.md) | How do I add a source? |
|  | [Acme](examples/acme.md) | Which program runs this on my computer? |
| **[Source](source.md)** | [Pull](pull.md) | What is taken, when, and how much of it? |
|  | [Read](read.md) | How is a public server asked politely, and what if it answers badly? |
|  | [Write](write.md) | How is it stored, split into files, checked and made public? |
|  | [Store](store.md) | Where is it published, and could it be somewhere else? (draft) |
|  | [Errata](errata.md) | What if a publisher's record is wrong? (draft) |
| **[Unify](unify.md)** | [Read](unify/read.md) | What does it take from the source layer? (draft) |
|  | [Write](unify/write.md) | Which tables come out, and how are they published? (draft) |
|  | [Model](model.md) | What are the shared words, and how do they grow? (draft) |
|  | [Map](map.md) | How does a publisher's column get its meaning? (draft) |
|  | [Match](match.md) | When are two records the same thing? (draft) |
|  | [Polyfill](polyfill.md) | How does a gap get a value, and within which budget? (draft) |
|  | [Ripple](ripple.md) | What is made again when something changes? (draft) |
| **[API](api.md)** | [Read](api/read.md) | How does an application ask for a house, over REST or GraphQL? (draft) |
|  | [Write](api/write.md) | How does it ask for what is missing, and how much work would that be? (draft) |
|  | [Cache](cache.md) | How is an answer found, and how long is it kept? (draft) |
| **[Operate](operate.md)** | [Runs](runs.md) | What does a run do, and what if something fails? |
|  | [Withdrawal](withdrawal.md) | How is a source taken down, if its publisher objects? |
|  | [Settings](settings.md) | What can be set, and which limits hold? |
|  | [CLI](cli.md) | How is it installed, and which command does what? |
| **[Extend](extend.md)** | [Catalogue](catalogue.md) | How does a new source get in? |
|  | [Connectors](connectors.md) | Which protocols are read, with which options? |
|  | [Plugins](plugins.md) | How do I write a connector? |
|  | [Interface](interface.md) | Which methods, types, options and errors does a connector have? |
| **[Reference](reference.md)** | [Data](data.md) | What is published for mine sites, and how is it read? |
|  | [Principles](principles.md) | What does minetl promise on access, licences and safety? |
|  | [Roadmap](roadmap.md) | What is built, and what comes next? |
|  | [Glossary](glossary.md) | What does a word mean? |
|  | [Contributing](../../CONTRIBUTING.md) | How is the code set up, checked and changed? |

This guide explains how minetl works. What is in the data today is on the cards of the datasets, linked from [data](data.md).

## Maintenance

These files are the only copy: the website is built from them whenever they change on `main`. The references (connectors, reasons,
settings, limits, commands, the examples of Plugins, and the base class in Interface) are written by the code and the catalogue:

```sh
python -m minetl.runner.guide
```

Figures and pages are flat, as ink on paper: lines and plain fills, with no shadow, glow or gradient.

A check fails when they differ, when a connector, source state or setting is missing, when a link leads nowhere, when a figure
does not draw, or when something is not flat. A pull request that changes how a part works changes its page too.
