# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here. The guardrails of fetching that
layer 1 needed are built (milestones M3 and M7).

## Why

Streaming makes publishing part of the core path, not a late milestone: bytes go from the publisher
through a hash to the store, and scratch is deleted as soon as the content is durable. Doing it second
also gives the owner a real, documented dataset to look at early. Design: `docs/minetl/rebuild/PLAN.md`
sections 2a, 2b and 12.

**Step S2, first publish.** Agent time about 2.5 hours (14 tasks). Gating machine time: uploads of a pin
are seconds; nothing else. **The first live publish needs the owner's OK**; until then every criterion is
met against a `file://` store, which is the same code path.
**Implementer:** Sonnet. **Reviewer:** Opus, for the publish check and the commit sequence; Opus runs the
first live publish.

## What Changes

- `store`: the `Publisher` port with two adapters, `file://` (rename-based) and Hugging Face
  (`preupload_lfs_files`, then one `create_commit` with `parent_commit`); bounded `Scratch`.
- `runner`: data commits in batches during a run; one commit per dataset, with `manifest.json`
  for the facets; the generated `README.md` with one viewer config per facet.
- Catalogue: `title`, `summary`, `caveats`, `unit`, with load-time validation for published entries.
- Cards: the catalogue as tables (`catalog_source`, `catalog_resource`, `catalog_facet`,
  `catalog_property`, `catalog_mapping`, `catalog_stat`) and one source card and one facet card rendered
  from them.
- `run` publishes to the two datasets.

**Files touched:** `src/minetl/store/**`, `src/minetl/runner/**`, `src/minetl/cards/**` (existing package,
extended; D156 is the prior art), `src/minetl/contracts/**` (schema of the manifest), `catalog/**` (descriptive keys for `au_qld_minocc` and `site`), `tests/minetl/rebuild/**`,
`docs/minetl/rebuild/**`, `docs/COSTS.md` (Hugging Face storage row).

**Success criteria** (`python -m minetl.runner run` against folder publishers, `FilePublisher`, the same port as the
Hub; the tests use fake publishers' servers, `run --rehearse` does the same for a real store):

| Run | Expected |
|---|---|
| `run` on a clean store | both datasets hold the layout of NAMING.md section 2; `manifest.json` lists the facet files |
| a whole listing larger than the scratch cap | that source fails as `resource` and publishes nothing; scratch is never above the cap; the others go on |
| the work folder deleted after a run, then `run` | nothing fetched that was not due; nothing published again |
| `run` again | no commit |
| `run` killed at any point, then run again | the same published tree as a run never killed; no reader saw a partial commit |
| a commit whose parent is no longer the head | refused; the run re-plans |
| `cards/sources/au_qld_minocc.md`, `cards/facets/site.md` | licence, row count and fill rates equal those measured from the facet; a runnable DuckDB query |
| `run --rehearse` | both datasets published to a temporary folder and read back; the store is not changed |
| live, with the owner's OK only | task 1.3; then `load_dataset("drksci/minetl-facets", "site")` returns the rows |

## Capabilities

### New Capabilities

- `publish`: durable, atomic publication of data and facets to a store, safe against crashes and concurrent runners.
- `cards`: catalogue metadata as data, and source, facet and property cards rendered from it.

### Modified Capabilities

- `landing`: adds the bounded scratch requirement.

## Impact

- Creates the two public datasets on first live publish (owner's OK; names in NAMING.md).
- Uses a Hugging Face write token from the Keychain service `minetl`, as existing jobs do.
- `docs/COSTS.md` gains the storage position: public storage unmetered today, watched in `status` later.

## Added by the owner, 2026-12-23 (PLAN.md section 1b)

- Carried from S1: JSON Schemas for the records, the scratch cap, size-based
  file splitting at `contracts/sizes.TARGET_FILE_BYTES`, DuckDB compaction for partitions with several staging files.
- The `run` table (NAMING.md section 7) is published with the facets and shown on the cards: last checked, last
  successful update, state, latest error, success rate over 30 days. A failed publish is visible in `status`.
  Tasks 6.2 and 6.3 (sprint 2).
- Citations on the cards for the dataset and each source: the `urn:minetl:…` id with `@<commit>` and where the
  commit is read (a card cannot name the commit it is part of); the resolver URL when there is a resolver.
  No DOI is created. Dataset, source and document carry `identifiers` (`scheme`, `value`). Task 6.4 (sprint 2).
- Publishing is idempotent by key: the content and its parent commit. Uploads are left to `huggingface_hub`.
- Reads from Hugging Face are range reads of the bytes needed, neighbouring ranges merged.