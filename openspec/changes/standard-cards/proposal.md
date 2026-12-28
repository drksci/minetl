# Proposal

**Asked for by the owner, 2026-12-28:** "I would like to publish all raw and intermedite data in a structured / useful /
stanadrdised cards for each, and yes to all of the above". Approved by the architect the same day.

## Why

The two datasets do not describe themselves alike. The source dataset has one `README.md` and no card for a source: a
reader cannot see what columns a table has, or how full they are, without opening it. Its viewer names 20 tables of about
500, so the README's own `load_dataset` call fails for the others. The facets dataset has a card for each source and
facet, in a layout of its own, and none for the catalogue tables.

## What Changes

- One layout for every card of both datasets, in `runner/card_page.py`: front matter in the names of Hugging Face's dataset
  card specification, title, id, what it is, the warning, `At a glance`, `Columns`, what the layer adds, `Reading it`,
  `Citation`.
- A card for each published source in `drksci/minetl-source`, at `cards/sources/<source>.md`: its tables, and each column
  with its type and the share of rows that hold a value, measured from the footers of the files.
- Every published table is named in the README, so each is in the viewer and can be loaded by name.
- A card for each `catalog_*` table. Every card of the shared tables says that the layer's design is under review.
- An ordinary `run` publishes both layers. No option to send source data alone is built: the owner wants both.

**Not in this change:** what the shared tables hold. Their design is `intermediate-layer`, which is not to be built until
its review has passed. Publishing what is built today is what the owner asked for; the data can be replaced at any
time (D174).

**The framework's own way:** Hugging Face renders one card a repository, the `README.md`. For parts of one it offers named
tables (`configs`), which this uses for all. Its viewer reads at most 4,000 (the project's own chart, read
2026-12-28) and there are 497. A repository for each source is ruled out by the owner's decision of two datasets.

## Impact

`src/minetl/runner/{card_page,card,facet_card,publish,publish_facets,docs_json}.py`, `contracts/paths.py`, their tests,
`NAMING.md`, `OPERATING.md`, `AGENTS.md` (the certificate rule, which the owner approved in the same words). The frozen
pipeline uses none of these. No cost.

**Milestone:** M12. **Implementer and reviewer:** Opus; the audit is by an agent that did not write it. **Time target:** one day.

**Success:** after `run`, each source with a published snapshot has a card in the source dataset, each facet and catalogue
table has one in the facets dataset, and a second `run` with nothing new sends no card.
