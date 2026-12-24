# Proposal

## Why

The owner's order (2026-12-24): "I want whatever we need for sources done completely bar stuff that's impossible
inaccessible". Of 525 catalogue entries, 172 have a kind no connector reads or are marked as not filled, and many of
them point at a web page without saying whether a dataset exists behind it. The owner also asked for the connectors to
be "structured and generic and standardised for all connectors other than their own datasource relative nuances", and
for how a source is kept to be a choice of its entry, a "pass-through without persistence" included. And no kind is
proven on recorded bytes of a real publisher: `tests/pins` and `harness.replay` were ticked in S1 and never existed.

**Milestone M10, every source works or says why not.** It demonstrates that each entry either passes `check` or
carries a dated reason, and that every kind meets one contract, proven with no network.
**Time target:** one working session, about 3 hours; most of it is publishers' pauses and the gates.
**Implementer:** Sonnet, up to three at once. **Lead and reviewer:** Opus.

## What Changes

- One contract for every connector kind: one base class, one block of settings, one lifecycle, one proof. A kind that
  does not satisfy it is refused when it is registered.
- `storage` is a setting of every entry, with the values `contracts.Storage` has had since S1: `keep` (today's
  behaviour, the default), `reference` (the listing only) and `never` (the owner's pass-through).
- A pin: the answers one `check` of a real source received, committed, and replayed through the adapter contract suite
  for every kind. This replaces what S1's harness spec promised and was not built.
- New kinds `wmts`, `wms` and `stac`. `arcgis_image` and `cog_grid` give their listing as tables. `file` reads
  Parquet and nested XML. `wfs` reads features without an id.
- Every entry is corrected, or says why it cannot work, from a fixed list of reasons, after one polite look.

## Out of scope

Anything above the source layer; pixels; the `run` on the real store; a schedule; fetching as CocoIndex sources (the
change `cocoindex-sources`: this contract is the listing, fetch and decode it needs, and adds no scheduler, cache or
state of its own); the `wfs` option names held for the cutover (`source-metadata` 1.4); source parameters from SQL.

## Capabilities

### New Capabilities

- `harness`: pins and replay. `s1-first-table` once promised them; they were never built, so no spec in force has them.

### Modified Capabilities

- `landing`: the connector contract, storage modes, services read by reference, the reasons an entry may give.
- `cards`: `catalog_connector` gives the storage modes of a kind, and loses `is_filled` and `not_filled_reason`, which
  would say the same of every kind now (`source-metadata` adds the requirement, so it is archived first).

## Impact

Files this change may touch: `src/minetl/connectors/**`, `src/minetl/landing/**`, `src/minetl/harness/**`,
`src/minetl/contracts/{types,states}.py`, `src/minetl/sources/catalogue.py`, `src/minetl/runner/{__main__,catalogue,
catalog_tables,status,fill,holds,add,discover,docs_json,card,publish,run,report_files}.py`, `catalog/sources/*.yaml`,
`catalog/minetl/rebuild/facets.yaml`, `catalog/certs/`, `tests/minetl/**`, `tests/pins/**`, `pyproject.toml`, `uv.lock`,
`docs/minetl/rebuild/**`.

`connectors` and `sources` are shared with the frozen pipeline (D172). What it reads through them must not change: no
entry it extracts gets another hash, and its own tests pass unchanged.

**Dependencies:** `owslib` (WMS and WMTS capabilities) and `pystac-core` (STAC). Parquet, vector files and rasters are
read by `pyarrow`, `pyogrio` and `rasterio`, which are here already.

**Owner decisions touched:** mainstream libraries before our own code (followed); no compatibility layers (D174); a
block stands (D175); data is never altered (D176); open by default (D177). PLAN.md section 1b, storage mode: this
builds it, for a whole entry and not for each resource, because no entry mixes modes.

## Success

| Command, on the iMac | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_adapter_kinds.py` | every registered kind runs the contract suite, on its pin or on a written body with the reason | 60 s |
| `pytest tests/minetl/rebuild/test_catalogue_reasons.py` | every entry has a registered kind or a dated reason | 10 s |
| `python -m minetl.runner check <source>` for each entry this change makes work | `ok` | 2 minutes each |
| `openspec validate --all --strict` | passes | 30 s |
