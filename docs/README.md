# Documentation

Every document here is read at **[drksci.github.io/minetl](https://drksci.github.io/minetl/)**, with search. These are its source files.

Start with the [README](../README.md) of the repository, which explains the two pipelines. A `D` followed by a number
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
| [PLAN.md](minetl/rebuild/PLAN.md) | the design |
| [EXAMPLE.md](minetl/rebuild/EXAMPLE.md) | one record followed from source to published facet |
| [GLOSSARY.md](minetl/rebuild/GLOSSARY.md), [NAMING.md](minetl/rebuild/NAMING.md) | the vocabulary; names, paths and keys |
| [adr/](minetl/rebuild/adr/) | the design records |
| [CUTOVER.md](minetl/rebuild/CUTOVER.md) | how the atlas moves over, and what is deleted then |
| [NOTES.md](minetl/rebuild/NOTES.md) | friction met while building |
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
| [BACKLOG.md](BACKLOG.md) | the current pipeline's list of work, kept from before the freeze |
| [DELEGATION.md](DELEGATION.md) | task briefs from before the freeze |

## Studies

[research/](research/) holds studies, each true on its date and not kept up to date.

| Document | Question |
|---|---|
| [global-sources.md](research/global-sources.md) | which US and Czech sources test the schemas (2026-12-21) |
| [architecture-audit.md](research/architecture-audit.md) | where minetl and prospect departed from their design (2026-12-22) |
| [cocoindex-review.md](research/cocoindex-review.md) | how the current pipeline uses CocoIndex v1 (2026-12-22) |
| [source-health.md](research/source-health.md) | which catalogued sources answered (2026-12-22) |

[ontology-proposed/](ontology-proposed/) and [attributes-proposed/](attributes-proposed/) are proposals of
December 2026 for the vocabularies and mappings of `catalog/`. The minetl page shows them beside each source
(`apps/minetl/scripts/build_snapshot.py` reads them), so they stay until that page changes.
