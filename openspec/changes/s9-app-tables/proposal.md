# Proposal

**On hold.** No task of it is to be started until the architect writes the approval and its date here.

**Re-based 2026-12-29** on `unify-layer` (design sections 8 and 11): what it still promises stays; what `unify-layer`
now does is dropped. `design.md` is as first written; where it differs, this file and the specs hold.

## Why

The cutover waits for the tables the app reads. Some are now what `unify-layer` publishes; the rest are still built only
by the current pipeline (`docs/minetl/rebuild/CUTOVER.md`).

## What Changes

- Each remaining table is a declared producer that calls the existing rule unchanged, **over views that give
  `unify-layer`'s tables in the old shape**, and is compared row for row with the frozen edition:
  `site_neighbours`, `heritage_links`, `site_land`, `site_access`; the nearest tables (`site_places`, `place_places`,
  `site_public_places`, `nearest_cities`, `nearest_state_watercourse`); `site_terrain`, `site_ground`, `site_scene`;
  `registry/sources`.
- **The views in the old shape are transient.** The cutover removes them, when the app reads the new tables.
- Built after `unify-layer` milestone 3, when its tables exist.

| Changed | Why |
|---|---|
| `site_profile` (group 1, the pathfinder), `vocabulary`, `site_geography` and `places` are dropped | `unify-layer` section 11: its properties, `term` and `property`, the kind `place` and the relation `within` |
| "calls the rule unchanged over `site`, `site_member`, `statement`" now reads views | those tables' columns and names change |

## To answer before this is approved

The app reads `site_profile`, `vocabulary`, `site_geography` and `places`, and no change builds a table of those names.
Who builds each, or how the app does without it? Each is an open row of `PARITY.md` (O10, O11, O12, O17) that blocks
the cutover.

## How it is shown, and who builds

A slow test a table against edition 2026-12-22.13: zero differences by key, or each written in `CUTOVER.md`.
**Implementer:** Sonnet. **Reviewer:** Opus.

## Capabilities

### New Capabilities

- `app-tables`: the tables the app reads, built by declared producers and proven equal to the frozen edition.

### Modified Capabilities

None.

## Impact

`src/minetl/producers/`, `src/minetl/runner/derived/`, `catalog/minetl/rebuild/facets.yaml`, tests,
`docs/minetl/rebuild/**`. The old code is called, not changed (D172).
