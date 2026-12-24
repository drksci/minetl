# Proposal

## Why

`status` listed 24 sources as failing, all from tries by code that has since been replaced. Layer 1 closes when every
source works or says why it does not.

**Milestone M8** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- One `run --no-publish` over the 24, then for each that still failed its cause: a fault of ours is fixed, a wrong entry
  corrected, and a publisher that is down is said to be, with the day and what was seen.
- `wfs`: a service that ignores `startIndex` was asked for its one page until the time cap, again in every run. A page
  that repeats the one before is now a changed shape, and an entry can say `is_paged: false`.
- `wfs`: MapServer answers a page past the last feature with no body, which failed the whole fetch. After a page shorter
  than the first it ends the paging.
- `wfs`: a fetch whose pages end with fewer features than the service counted was `ok`. It is a changed shape:
  `eu_egdi_mines` was stored with 23,999 of 62,409.
- Three EGDI entries name an order for their pages. Without one the server's pages overlapped, and the right number of
  rows hid that features were missing. A comparison of every stored page of GeoJSON and Esri JSON found this nowhere else.
- A connection to the Hub that fails is `transient`. It was `invalid`, and was taken for one source's fault.

**Out of scope:** the facets, whose `site` row stays as it is until a run builds them; entries held for the live edition.

**Success:** the tests named in `tasks.md` pass, and each of the 24 is read, is still being read, or says why it is not.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: the paging of a WFS that does not page or answers with no body; the class of a failed connection to the Hub.

## Impact

`src/minetl/connectors/wfs.py`, `src/minetl/runner/hub.py`, seven files of `catalog/sources/`, their tests, `OPERATING.md`.
`wfs.py` is shared with the frozen pipeline (D172). What changes was a failed or an endless fetch before, and none of its 10
`wfs` sources gives either answer. **Owner decisions touched, none contradicted:** D79, D83, D175.

## Approval

Approved by the architect, 2026-12-24.
