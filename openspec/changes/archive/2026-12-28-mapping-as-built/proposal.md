# Proposal

**Closed into `unify-layer` by the architect, 2026-12-28, and archived without its specs.** The owner approved the layer on 2026-12-28 as designed in `unify-layer`, which answers task 2.1 and replaces what is built here. None of this change's seven requirements was true as written (`unify-layer/findings.md`, section 1), and "Cell state" contradicts `unify-layer` design section 7, so its specs are **not** put in force.

## Why

The mapping of source tables to the shared model (`statement`, `site`) was specified and built inside `s1-first-table`.
**It was built without the owner's approval.** The owner approved layer 1 only (2026-12-24): sources fetched, stored
as served and decoded into their own tables. This change holds what belongs to layer 2, so that layer 1's specs can be
in force without it.

**On hold.** Nothing here is to be built on, corrected or archived until the owner decides what the mapping layer
is to be ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md), "Held, and waiting for the owner"). No milestone, no time
target, no implementer. **Reviewer:** none until then.

## What Changes

- Nothing in the code. The requirements and tasks are moved here from `s1-first-table`, unchanged in substance, ticks
  included. What was checked against the code on 2026-12-24 is said below, and is not put right here.

**What the check found.** None of the seven requirements is true as written:

| Requirement | Found | What differs |
|---|---|---|
| Cell state | untrue | no cell type exists; `cell_id` has no caller outside `contracts` |
| Producers are plain functions | partly | no producer imports CocoIndex, but the architecture test would not fail if one did |
| No work for unchanged inputs | stale | the behaviour holds (`test_run.py`); `run --pin` does not exist |
| A row that left is not published | partly | rows leave; `unit_id` is never set, so the scenario proves nothing |
| Reuse from published rows | stale | the behaviour holds; the cost it calls `paid` is `metered` |
| Base facets follow the ontology | partly | the comparison is skipped unless `MINETL_BASELINE` is set; no test reads `catalog/model` |
| Deterministic compaction | stale | staging files are copied or joined: no H3 sort, no bbox, no licence in the file's metadata |

Of the tasks, 1.5 is ticked for a copy, not the sorted compaction its text asks for; 1.4 has no test; 1.7 has one that
is skipped by default.

**Known faults, found on 2026-12-24 while `errata` was written.** No task: for whoever designs the layer.

- One changed crosswalk redoes the statements of every mapped source, because `shared_sha256`
  (`src/minetl/runner/catalogue.py`) hashes the ontology and all crosswalks together.
- Three settings are read by no code: the rule `depth_consistency_v1` (`catalog/model/rules.yaml`), the `check` on
  `date_recorded` (`catalog/mappings/au_qld_miningresources.yaml`) and `exclude_keys_in` (`catalog/sources/au.yaml`),
  which says which records become sites.

**Out of scope:** any code; the facets above `site` (the changes S2 to S9).

**Success criteria:** the owner's decision on the mapping layer. Until then, `openspec list` shows this change and
nobody works on it.

## Capabilities

### New Capabilities

- `facets`: producing facets from decoded tables through memoised producers, staging files and compaction.
### Modified Capabilities

- `naming-and-contracts`: the state of a cell.

## Impact

- **Files touched:** none. The code it describes is `src/minetl/producers/{statement,site}.py`,
  `src/minetl/runner/{run,compact}.py`, `src/minetl/engine/**` and `tests/minetl/rebuild/test_{run,side_by_side}.py`.
- **Owner decisions touched:** "The current ontology is the facet schema"; the scope of 2026-12-24, which this change
  exists to respect.
