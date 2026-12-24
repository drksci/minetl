# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

The cutover waits for the tables the app reads, not for anything else the rebuild can do. `site` and its three
companions are proven equal to the frozen edition; ten more tables are still built only by the old pipeline
(`docs/minetl/rebuild/CUTOVER.md`). Until each has a producer in the rebuild, the old edition keeps running and
the app keeps reading it. Proposed by the review of sprint 2 (`docs/minetl/rebuild/SPRINTS.md`, ruling 8), which
moved this work ahead of the mentions, the layout parser and the PDFs.

**Step S9, the app's tables. Sprints 3 and 4.** Group 1 is sprint 3's task 3.4, the pathfinder. The other groups
are written at sprint 3's review, from what group 1 showed.
**Demonstrates:** `run` builds `site_profile` through the registry, with no edit to `run.py` or `publish_facets.py`,
and its rows equal edition 2026-12-22.13.
**Implementer:** Sonnet. **Reviewer:** Opus runs the slow comparison. Architect: Fable.

## What Changes

- Each table of CUTOVER.md marked "old pipeline" becomes a declared producer: the existing executor called
  unchanged as a pure function in `producers/`, a module in `runner/derived/` with its steps, one line of the list,
  and its text in `facets.yaml`. Nothing of the old executor is rewritten before the cutover.
- Each is compared with the frozen edition, row for row, by a slow test of its own, as `site` was.
- Group 1: `site_profile` (#255 has the producer; its comparison has never been run and it is not wired).
- Later groups, in outline: `site_geography`, `vocabulary` and `site_neighbours`; `site_land` and `site_access`;
  `site_ground` and `site_scene` (rasters by reference, sized before they are tasked); the five place tables
  (OpenStreetMap, ODbL on their files only); `registry/sources` read from `catalog_source`.
- Not in this change: the reader change in the app and the switch, which are the owner's; the dossier, which is
  kept as it is.

**May touch:** `src/minetl/producers/`, `src/minetl/runner/derived/`, `catalog/minetl/rebuild/facets.yaml`,
`tests/minetl/rebuild/`, `docs/minetl/rebuild/**`, this change. Not `src/minetl/facets/**`, `registry/` or `jobs/`:
the old code is called, not changed (D172).

## Capabilities

### New Capabilities

- `app-tables`: the tables the app reads, built by declared producers and proven equal to the frozen edition.

### Modified Capabilities

None.
