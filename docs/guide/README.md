# Guide

How minetl works, one part at a time. It is published, with search, at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**.
A page marked *draft* describes a part that is designed and not yet built.

| | Page | Answers |
|---|---|---|
| **Start** | [Why](why.md) | Which problem is this for, and why not an existing tool? |
|  | [How](how.md) | How does it answer nine common problems? |
|  | [Concepts](concepts.md) | Which ideas carry the design? |
|  | [Architecture](architecture.md) | What are the parts, and why is it built so? |
| **Examples** | [Gallery](examples/gallery.md) | What can I run, right now? |
|  | [Nearest](examples/nearest.md), [Trace](examples/trace.md), [Disagree](examples/disagree.md), [Search](examples/search.md), [Gaps](examples/gaps.md), [Export](examples/export.md), [Sync](examples/sync.md) | One program each, with its output |
| **Source** | [Pull](pull.md) | What is taken from publishers, and when? |
|  | [Read](read.md) | How is a publisher asked, and what if it answers badly? |
|  | [Write](write.md) | How is it stored, split, checked and made public? |
|  | [Errata](errata.md) | What if a publisher's record is wrong? (draft) |
| **Unify** | [Read](unify/read.md) | What does it take from the source layer? (draft) |
|  | [Ontology](ontology.md) | What is the shared model, and how does it grow? (draft) |
|  | [Map](map.md) | How does a publisher's column get its meaning? (draft) |
|  | [Match](match.md) | How do many records become one site? (draft) |
|  | [Polyfill](polyfill.md) | What happens to a gap? (draft) |
|  | [Write](unify/write.md) | Which tables come out, and how are they published? (draft) |
|  | [Ripple](ripple.md) | What is made again when something changes? (draft) |
| **API** | [Data](data.md) | What is published, and how do I read it? |
|  | [Read](api/read.md) | How does an application ask for one site? (draft) |
|  | [Write](api/write.md) | How does it ask for what is missing, and how much work is it? (draft) |
|  | [Cache](cache.md) | How is an answer found, and how long is it kept? (draft) |
| **Operate** | [Runs](runs.md) | What does a run do, and what if something fails? |
|  | [Settings](settings.md) | What can be set, and which limits hold? |
|  | [CLI](cli.md) | Which command does what? |
| **Extend** | [Catalogue](catalogue.md) | How does a new source get in? |
|  | [Connectors](connectors.md) | Which protocols are read, with which options? |
|  | [Plugins](plugins.md) | How do I write a connector? |
| **Reference** | [Principles](principles.md) | What does minetl promise on access, licences and safety? |
|  | [Roadmap](roadmap.md) | What is built, and what comes next? |
|  | [Glossary](glossary.md) | What does a word mean? |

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
