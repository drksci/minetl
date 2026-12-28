# Proposal: fetch-checks

**Proposed, as a proposal only**: no requirements and no tasks until the architect takes it up.

## Why

Three rows of `PARITY.md` are in no change: P4, P6 and H2. They judge a fetch before anything is mapped, so they are the
source layer's. The rebuild holds a fetch under half the last one, a fetch short of the publisher's own count, and a
source whose mapped column has gone. The current pipeline does more.

## What Changes

- **P4**, the ten checks of `checks/admission.py`: count mismatch, rows down by a tenth, a missing native id, a
  duplicated and a repeated one, rows without geometry, a column removed, retyped or new, positions outside the country.
- **P6**: a table that loses more than a tenth of its rows is held until it is accepted.
- **H2**: the `admission` limits of 12 source entries are read, each with its reason. Today nothing in the rebuild
  reads them. H2's identity and precedence are `unify-layer`'s.

Not twice: a repeated id and positions outside the country are also `unify-layer`'s bounds on a table. This change
judges the fetch; where a check here already holds a table, the bound there has nothing to add.

**Milestone:** before cutover (parity). **Time target:** 4 agent hours. **Implementer:** Sonnet. **Reviewer:** Opus.

## How it is shown

A pinned fixture for each check, passing and breaching; on the pinned store, the number of tables each check would hold,
printed before any hold is switched on.

## Impact

`src/minetl/{landing,runner,contracts}/**`, `catalog/sources/**` (read), tests, `docs/guide/connectors.md`. Owner
decisions touched, none contradicted: D176 (a held fetch is stored as served), D172.
