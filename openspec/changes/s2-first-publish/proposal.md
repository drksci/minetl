# Proposal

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
- `runner`: data commits in batches during a run; one edition commit per dataset; `editions/<edition>.json`
  and `current.json`; the generated `README.md` with one viewer config per facet.
- Catalogue: `title`, `summary`, `caveats`, `unit`, with load-time validation for published entries.
- Cards: the catalogue as tables (`catalog_source`, `catalog_resource`, `catalog_facet`,
  `catalog_property`, `catalog_mapping`, `catalog_stat`) and one source card and one facet card rendered
  from them.
- `minetl run` (without `--pin`) publishes to the configured stores.

**Files touched:** `src/minetl/store/**`, `src/minetl/runner/**`, `src/minetl/cards/**` (existing package,
extended; D156 is the prior art), `src/minetl/contracts/**` (schemas of edition and current, already
reserved), `catalog/**` (descriptive keys for `au_qld_minocc` and `site`), `tests/minetl/rebuild/**`,
`docs/minetl/rebuild/**`, `docs/COSTS.md` (Hugging Face storage row).

**Success criteria** (iMac, native `uv`, `MINETL_SOURCE_URL` and `MINETL_FACETS_URL` set to `file://` paths):

| Command | Expected | Limit |
|---|---|---|
| `minetl run --pin tests/pins/au_qld_minocc` with `MINETL_SCRATCH_CAP=2MB` | both stores hold the layout of NAMING.md section 2; `current.json` names the edition; scratch never above the cap | 20 s |
| inspect the work directory after the run | engine state only; no unit body, no staging file | |
| the same command again | no new edition; no file written | 5 s |
| kill the run after the data commit and before the edition commit, then run again | one edition; `current.json` never named a partial one | 30 s |
| a second runner publishes from a stale head (test) | its commit is refused; it re-plans | |
| open `cards/sources/au_qld_minocc.md` and `cards/facets/site.md` | licence, row count and fill rates equal those measured from the facet; a runnable DuckDB query | |
| with the owner's OK: the same run against the two Hugging Face datasets | `load_dataset("drksci/minetl-facets", "site")` returns the pinned rows | 2 min |

## Capabilities

### New Capabilities

- `publish`: durable, atomic publication of data and editions to a store, safe against crashes and concurrent runners.
- `cards`: catalogue metadata as data, and source, facet and property cards rendered from it.

### Modified Capabilities

- `landing`: adds the bounded scratch requirement.

## Impact

- Creates the two public datasets on first live publish (owner's OK; names in NAMING.md).
- Uses a Hugging Face write token from the Keychain service `minetl`, as existing jobs do.
- `docs/COSTS.md` gains the storage position: public storage unmetered today, watched in `status` later.
