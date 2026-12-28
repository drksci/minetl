# Proposal

## Why

The owner, 2026-12-28: "can you get fable to do a full review of the data layer and make any fixes, then plan the
harmonisation / uod / ontology / auto mapping stuff". This change is the first half: the review of the source layer as
built, and the fixes that are clearly right. The second layer, the unify layer, is planned in a change of its own.

The review is `review.md`, beside this file: a verdict for each area, every finding with its place in the code and what
goes wrong, how far CocoIndex is used, and what the unify layer needs from the source tables and does not get.

**Not yet approved.** The lead reads `review.md` and decides which of its recommendations become changes.

## What Changes

Two defects are fixed here. Each has a test that failed on the code before it.

- **An answer cut short under a size cap was taken for the whole.** A body read into memory under a cap is read with
  `read(n)`, which ends without an error when the connection drops. The client now compares what came with what the
  publisher said it would send, as it already did for a body that goes to a file and for a byte range.
- **Judging the stored bodies of a source held all of them in memory.** `quarantine` kept every readable body of rows to
  judge the other parts beside, also for a source that has no other part. It now keeps them only when there is one.

Everything else the review found is written up in `review.md` with a recommendation, and is not changed here: it is in a
file another change is editing (`source-upkeep`), in `src/minetl/connectors` where the frozen pipeline must send and
decode what it always did (D172), or it changes the design.

## Impact

- `src/minetl/services/http.py`: one line. The frozen pipeline uses the same client: a body that arrives whole is read as
  before, and one cut short is now a transient failure that is retried, where it was stored as served.
- `src/minetl/landing/quarantine.py`: what is judged, and what is set aside, is unchanged.
- `openspec/specs/landing`: two requirements added.
- No published data, schema or id changes.
