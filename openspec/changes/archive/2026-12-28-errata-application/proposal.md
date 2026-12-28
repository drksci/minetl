# Proposal

**Closed into `unify-layer` by the architect, 2026-12-28, and archived without its specs.** Its requirements and its task 1.5 are in `unify-layer` (the `errata` delta; tasks 3.2 and 3.9), with one difference ruled on: two errata on one cell hold the table, not the source. Nothing of it was built, so its specs are **not** put in force from here.

## Why

`errata` keeps a public list of corrections to single records and says what would become of each. Nothing yet uses them:
a correction takes effect where a source's tables are read into the shared model, and that is the mapping layer.

**On hold.** The mapping layer (`mapping-as-built`) is not approved. Nothing here is to be built until it is. These
requirements and tasks were group 3 of `errata`, moved here by the architect's written ruling of 2026-12-24 so that
`errata` can be closed as part of the source layer.

## What Changes

- Errata are applied to a copy of a source's tables as they are read, before the mapping. The stored tables stay as the
  publisher served them (D176).
- `link` and `unlink` are applied where the relation they name is built.
- Each use of an erratum is a row of a published table, and a corrected value names its erratum.
- At the cutover, the 11 decisions on documents and grouped sites become rows of the list.

## Capabilities

### New Capabilities

- `errata-application`: how errata take effect and how that is audited.

## Impact

`src/minetl/producers/{statement,site,resolve}.py`, `src/minetl/runner/run.py`, the facet `erratum_use`, and
`erratum_id` on `statement`. No dependency is added. ADR 0010 holds the decision.
