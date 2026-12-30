# Proposal: errata-sources

**Status: approved by the architect on 2026-12-29 as a design (D188). Building waits until the owner resumes work on code.** The owner asked that
errata be kept where the architecture already keeps things, not in a file that somebody edits: "maybe each source just gets a shadow child
source ... that way we just reuse the existing arch and concepts".

## Why

All corrections are in one list, `errata/errata.csv`, read as the source `xx_minetl_errata`. One bad row holds back every correction, a change to
the list concerns every source, and somebody has to edit a file.

## What Changes

- A source can have a **shadow**, `<source>_errata`: a source like any other, with snapshots, a table, history and a card.
- The first correction makes it. It takes its country and terms from its parent, and needs no entry written by hand.
- `errata add` lands a new snapshot of the shadow: the rows before, and the new ones. Every row is checked before anything is stored.
- Withdrawing a source withdraws its shadow.
- `xx_minetl_errata` and `errata/errata.csv` go, with no alias (D174).

The operations, the guard, the states and the rule for conflicts stay as they are.

## Capabilities

### Modified Capabilities

- `errata`: where a correction is kept, how it gets there, and what one bad row does.

## Impact

`contracts/paths.py`, `runner/errata.py`, `runner/catalogue.py`, and the task of `unify-layer` that applies errata, which then reads one shadow for
each table it maps.
