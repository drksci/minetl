# Proposal

## Why

One machine is enough until it is not. This records, as an outline, what is added when a second runner is
really needed, and the other work that the design reserves room for and does not build. Nothing here is
approved to build. Design: [design.md](design.md).

**After sprint 4** (`docs/minetl/rebuild/SPRINTS.md`): nothing here is in a sprint. Moved here on 2026-12-23:
embeddings (`chunk_embedding`, the `Embedder` port and batched producers, from S4) until the query side that reads
them is built; since 2026-12-28 no local model is planned for them (`unify-layer` design section 3), so which model
makes them is open. `site_profile` (#255) and the other tables only the app reads were moved here too, and moved out
again by the review of sprint 2: they are S9 (`s9-app-tables`), sprints 3 and 4.

## What Changes

**Shared work, when a second machine is needed**
- Advisory lease files per partition with a time limit; `minetl run --part i/n` and `--where` for
  disjoint work without coordination; saved engine state per partition to spare a rebuild; the one image
  launched on Hugging Face Jobs or Cloud Run. The publish check from S2 already makes this safe.

**Spending: moved out, 2026-12-30.** Rules are `unify-layer`'s (design section 9, tasks 6.1 and 6.2): scope, fields, mode
and budget, worked out again on each run. Struck here because each contradicts a decision: a rule's `trigger` (the owner,
2026-12-28), and claims taken in through a Worker writing D1 with lanes of budgets (no queue and no service that must
stay up, `openspec/config.yaml`; a request is a row, D182 and D191).

**Inference**
- A record of every call is built with `unify-layer` (`calls.jsonl`, design section 5). Left here: lessons as data on a
  scope path; a new lesson never re-buys old results (design section 16.4).

**Blobs and delivery**
- Typed blobs at scale (packs for small ones); generated TypeScript types and a GraphQL schema from the
  ontology; the page compile owned by the consumer; the prospect cutover and deletion of the old pipeline.

**Named extensions** (design section 16.2)
- `time-layout`, `halo-reads`, `review-source`, `query-embedding`, `routing-role`, raster outputs. The
  contract fields they need are already reserved.

## Capabilities

### New Capabilities

None in this outline.

### Modified Capabilities

None in this outline.

## Impact

- Each item becomes its own change, with its own proposal, when the owner asks for it.

## Added by the owner, 2026-12-23 (PLAN.md section 1b)

- **Site selection as a facet** over every site (extensive underground mines, from recorded evidence only), replacing
  the old top list. The owner sees counts and a sample before it goes live.
- **Scale to design for:** 589 sources and more, 10 million sites, 1 billion statement rows, millions of documents and
  images. Known limit today: the `site` producer reads every statement partition into memory at once (2.5 million
  rows, 19 s). Its documented split, when needed: the registry's clustering is local (declared keys, then position and
  name within metres), so it runs per area (country, then H3 cell with a border margin) with one cheap pass that
  joins clusters across borders by declared key; ids stay stable because they come from the previous rows. Not built.
- `--part i/n` takes whole partitions by a stable hash of the name, so two machines never share one.
- The remaining tables the app reads (CUTOVER.md) move one at a time, each an existing facet executor called unchanged
  as a producer, compared with the frozen edition.