# Documentation

The guide is read at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**, with search. The rest of this folder is for those who
work on the repository.

The two pipelines are explained in [CONTRIBUTING.md](../CONTRIBUTING.md). A `D` followed by a number
(D172) is a row of [DECISIONS.md](DECISIONS.md).

## The guide

[guide/](guide/README.md) explains how minetl works, a page and a drawing for each part. Start
there. How to write a page of it is in the
[docs skill](../.agents/skills/minetl-docs/SKILL.md).

## Rebuild

Where new data-layer work is designed. [minetl/rebuild/README.md](minetl/rebuild/README.md) is the way in, with the
state of each step and how to run it.

| Document | For |
|---|---|
| [NAMING.md](minetl/rebuild/NAMING.md) | the rules for names, paths, ids and hashes |
| [adr/](minetl/rebuild/adr/) | the design records |
| [CUTOVER.md](minetl/rebuild/CUTOVER.md) | how the atlas moves over, and what is deleted then |
| [openspec/changes/](../openspec/changes/) | the steps, each with its proposal, design, specs and tasks |

## Current pipeline

Live and frozen (D172). These describe what runs until the cutover.

| Document | For |
|---|---|
| [ARCHITECTURE.md](minetl/ARCHITECTURE.md) | what it is and how it fits together; start here |
| [PLATFORM.md](minetl/PLATFORM.md) | the extension points, the package ranks and the invariants |
| [IDENTIFIERS.md](minetl/IDENTIFIERS.md) | URNs, slugs and permalinks |
| [DELIVERY.md](minetl/DELIVERY.md) | the data service, and how consumers read an edition |
| [HARMONISE.md](minetl/HARMONISE.md) | from source rows to statements, features and the registry |
| [FACETS.md](minetl/FACETS.md) | declaring a facet |
| [DOSSIER-RUNBOOK.md](minetl/DOSSIER-RUNBOOK.md) | making site dossiers |
| [PRINTS.md](minetl/PRINTS.md) | the contract for posters made from mine plans |
| [PIPELINE.md](minetl/PIPELINE.md) | the long design reference; ARCHITECTURE governs where they differ |
| [ONTOLOGY.md](minetl/ONTOLOGY.md) | the design of the site vocabularies, with the counts behind it |
| [WATER.md](minetl/WATER.md) | the water forecast; designed, not built |

## Records

| Document | For |
|---|---|
| [DECISIONS.md](DECISIONS.md) | every decision, why it was made and how to reverse it; rows are added, not rewritten |
| [COSTS.md](COSTS.md) | metered services, their limits and the caching in place |

The rebuild's first plan, sprint list, worked example, measurements and glossary were retired on 29 December 2026: what is built is in
the guide, and what is not is in `openspec/changes/`. A record or an open change that names one of them means the version of that day:
[PLAN](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/PLAN.md), [SPRINTS](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/SPRINTS.md), [EXAMPLE](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/EXAMPLE.md), [MEASUREMENTS](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/MEASUREMENTS.md),
[GLOSSARY](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/GLOSSARY.md).

The plans and task briefs from before the freeze are in the history:
[BACKLOG.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/BACKLOG.md) and [DELEGATION.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/DELEGATION.md).

## Studies

[research/](research/) holds studies, each true on its date and not kept up to date.

| Document | Question |
|---|---|
| [global-sources.md](research/global-sources.md) | which US and Czech sources test the schemas (2026-12-21) |

[ontology-proposed/](ontology-proposed/) and [attributes-proposed/](attributes-proposed/) are proposals of
December 2026 for the vocabularies and mappings of `catalog/`. The minetl page shows them beside each source
(`apps/minetl/scripts/build_snapshot.py` reads them), so they stay until that page changes.
