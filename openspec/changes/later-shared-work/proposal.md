# Proposal

## Why

One machine is enough until it is not. This records, as an outline, what is added when a second runner is
really needed, and the other work that the design reserves room for and does not build. Nothing here is
approved to build. Design: `docs/minetl/rebuild/PLAN.md` sections 11, 12, 16.

## What Changes

**Shared work, when a second machine is needed**
- Advisory lease files per partition with a time limit; `minetl run --part i/n` and `--where` for
  disjoint work without coordination; saved engine state per partition to spare a rebuild; the one image
  launched on Hugging Face Jobs or Cloud Run. The publish check from S2 already makes this safe.

**Spending**
- Rules as data (trigger, scope in SQL, properties, limits) as the only thing that spends; claims
  deduplicated by cell, taken in through a Worker writing D1; lanes with budgets.

**Inference**
- The inference port with a record per call; lessons as data on a scope path; a new lesson never re-buys
  old results (PLAN.md section 16.4).

**Blobs and delivery**
- Typed blobs at scale (packs for small ones); generated TypeScript types and a GraphQL schema from the
  ontology; the page compile owned by the consumer; the prospect cutover and deletion of the old pipeline.

**Named extensions** (PLAN.md section 16.2)
- `time-layout`, `halo-reads`, `review-source`, `query-embedding`, `routing-role`, raster outputs. The
  contract fields they need are already reserved.

## Capabilities

### New Capabilities

None in this outline.

### Modified Capabilities

None in this outline.

## Impact

- Each item becomes its own change, with its own proposal, when the owner asks for it.
