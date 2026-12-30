# Proposal: choose-in-slices

**Status: approved by the architect, 2026-12-28**, as proposed: slices by thing inside an area, the area still the
unit of files (`unify-layer` design section 10). Nothing of it is built. **Milestone:** 2 of `unify-layer`. **Shows:** an
area of any size is chosen under 3 GB. **Time:** with milestone 2. **Implementer:** Sonnet. **Reviewer:** Opus.

## Why

`unify-layer` chooses the shown values one area at a time, "one area in memory; an area is bounded by its cell"
(design section 10). Nothing bounds the number of things in a cell, and milestone 0 found that memory follows that
number: 450,000 things took 4.05 GB, and 1,000,000 (17.5 million statements), with DuckDB limited to 4 GB, starved
the iMac until macOS restarted it. The limit on a step of ours there is now 3 GB. Today's densest one-degree cell holds
6,394 of 142,061 sites; at the design's 10 million sites the same share is about 450,000.

## What Changes

- `choose` runs over a **slice** of things: those whose id hashes to it, at most 45,000 things. One slice after
  another, each in a process of its own.
- The area stays the unit of the files and of what a change redoes. An area under the limit is one slice, so nothing
  changes for it. A larger one is chosen in slices and then **put together**: its rows are read from the slices, sorted
  by place and written as the area's files.
- `memory_limit` is set on every DuckDB step, with its spill on the SSD.

**Readers see no change:** the same files, one set an area, sorted by place. The slices are work files.

**The other way, not proposed:** slices by hash over the whole layer in place of areas. Ids spread evenly over such
slices, so any change of more than a few hundred things touches nearly every slice and every area's files are written
again. Publishing the slices as they are would be worse for a reader: every file would cover the whole world, and a
query of a box would read all of them.

## Measured

On the iMac (i5-7500, 16 GB), 28 December: DuckDB 2 GB and 2 threads, through `heavy.sh`. Synthetic areas made from
today's statements, 17.5 a thing.

| Things | Slices | Choosing | Putting together | Peak |
|---|---|---|---|---|
| 100,000 | 1 | 5.2 s | not needed | 1.20 GB |
| 250,000 | 1 | 15.2 s | not needed | 2.15 GB |
| 450,000 | 2 | 32 s | 6 s | 2.15 GB |
| 1,000,000 | 4 | 86 s | 15 s | 2.11 GB |

At 250,000 things, two slices give the same rows as one: 3,294,512 cells and 250,000 sites, no row only on one side
(lists compared without their order). At 450,000 and 1,000,000 the counts add up; the values were not compared.

With the real rows of Queensland, copied six times (31 December), 128,334 things in one slice took 2.46 GB and 725 s, and
45,000 took 2.03 GB: real things hold more than the synthetic ones, so the limit is 45,000.

Not measured: sorting by H3 (the trial sorted by latitude and longitude), a real area, and more than 1,000,000 things.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `unify`: how much of the layer one step of the choice holds.

## Impact

Design sections 10 and 16 of `unify-layer`; `src/minetl/unify/**` when built. No published name or file changes.
