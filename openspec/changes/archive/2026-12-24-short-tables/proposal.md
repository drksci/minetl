# Proposal

## Why

`eu_egdi_mines` was stored with 23,999 of 62,409 rows and called `ok`. The check added for it that day held for `wfs`
alone, though three more kinds ask the publisher for a count and none compared it with what arrived.

**Milestone M8** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- A whole fetch that ends with fewer records than the publisher counts fails, for `arcgis`, `ogc_api`, `ckan` and `wfs`.
  The last table stays. The count is the one asked for with the change marker, and is asked for once more before the
  fetch fails, since a table may shrink while it is read. It is one check in `landing`; the one in `wfs` goes.
- Nothing of a short fetch is gone on from: the next try asks for every page again.
- Every stored table with a stored count is compared with it, offline, and so is every published one.
- `eu_egdi_mines` and `us_ky_eec_mine_permits` are `down`, with the day and what was seen.

**Out of scope:** geometry that a server leaves out of a window without saying so (`gappy`); any change to the published
datasets.

**Success:** the tests named in `tasks.md` pass, and every short table is named.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: the count of a WFS becomes the rule of every kind that has one.

## Impact

`connectors` (`Kind.records`, in the four kinds), `landing`, the message of a run's row, two entries' reasons and one
note. No line of `jobs`, `sources` or `facets` changes. A fetch reads each page it stored once more, and makes no
further request unless it came short; `ogc_api` asks for its count once, not twice.

## Approval

Approved by the architect, 2026-12-24.
