# Design

## Context

What was built, moved from the "As built" section of `s1-first-table`. The full design is in that change and in
`docs/minetl/rebuild/PLAN.md`. The owner has approved none of it (see the proposal).

## Goals / Non-Goals

**Goals:** say what the code does, so that the owner can decide on it.

**Non-Goals:** correcting it, extending it, or a new design of the mapping layer.

## Decisions

- **The table the app reads is the registry, so S1 compares that.** Today's per-source output is `statements`; `site`
  is the cross-source registry. The producers are `statement` (the existing `sources.harmonise`, unchanged, one
  partition per source) and `site` (the existing `registry.sites.build_registry`, unchanged, partition `all`, writing
  `site`, `site_member`, `site_conflict`, `site_alias`). There is no `map_site`.
- **The previous edition is the registry's memory.** `site` reads the earlier `site` and `site_alias` rows to keep ids
  stable, and their content hashes are in the input hash. While the statements stay the same, the earlier rows are the
  ones the published sites were built from (`minetl.previous`), so an unchanged run calls nothing; rows changed by
  another hand are a changed input, so the step runs.
- **Three stages, each reading only published files:** `tables` (`decode`), `base` (`statement`), `derived` (`site`).
  Each is an `Engine` with its own staging folder and CocoIndex state. A stage's input hashes come from the published
  files' `minetl.content_hash` metadata.
- **`id` is the one name for a facet's own identity**; a single id column is renamed in place, and `unstamp` restores
  the producer's names for a producer that reads a facet.
- **Compaction is a copy in S1:** one step per partition and output gives one staging file, published as it is. DuckDB,
  the `(h3_fine, id)` sort, the `bbox` column and content-defined chunking arrive with the first partition that has
  several staging files or passes `contracts/sizes.TARGET_FILE_BYTES` (S2).
- **The comparison** is `tests/minetl/rebuild/test_side_by_side.py` against the frozen inputs of edition 2026-12-22.13
  (`docs/minetl/rebuild/CUTOVER.md`): zero differences on 22 sources and the four registry tables.

## Risks / Trade-offs

- **Work above layer 1 is built on this by habit.** The circuit breaker in OPERATING.md stops it.
