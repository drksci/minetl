# Proposal: guide-by-path

**Status: approved by the architect on 2026-12-29.** The owner found the guide "disorganised and confused … overall", asked for
Loading to become Sourcing and Fetching to be split into Read and Write, and noted that the live page shows "living / evolved tables /
data", so "not sure we really need to bake in the current data into the docs". Asked to choose the structure and whether a read may
request a fill, the owner left both to the architect ("can't you figure it out", 2026-12-29).

## Why

The menu was grouped by kind of reader, so one topic was on several pages: failures on five, the settings of a source on three. The
Unify page held six subjects. The Sources page was 106 kB of tables copied from the catalogue. How files are split was in no page.

## What Changes

1. **The menu follows the data:** Start, Source, Unify, Serve, Operate, Extend, Reference. Loading, Fetching, Checks, Publishing and Unify
   become Sourcing, Read, Write, Ontology, Mapping, Matching and Filling. Failures, holds and diagnosis are on Runs alone.
2. **The guide explains and the live page shows.** The Sources page and its search go. The reasons a source is not read stay, written
   from the code, on Catalogue.
3. **Partitions** are explained as they are built. What is only designed is marked.
4. **A read may leave a request for a fill**, where a rule of mode `request` allows it. Repeats are one request, and a reader without an
   account starts free work only. The fill is still a run's. This amends "reading never starts work" in `unify-layer`, which is not built.

## Capabilities

### Modified Capabilities

- `documentation`: one home for each topic; no copy of the current data; the pages that explain loading and filling.

## Impact

`docs/guide`, `site`, `minetl.runner.guide` and its test; the wording of `unify-layer` (requirement, design section 9),
`openspec/config.yaml` and ADR 0007. No data and no behaviour of a run changes. Old addresses of pages are not redirected (D174).
