# Proposal

## Why

The closing audit of layer 1 (sources and connectors into tables), made at `79796e50`, found seven faults, some untidy
code and documents that no longer say what is true. Two of the faults stop work for good or hide a failure: a spoiled
record of a fetch fails its source on every later run, and a collection none of whose files arrived is recorded as `ok`.

The architect approved this change on 2026-12-24.

## What Changes

- **Faults** (tasks 1): one spoiled line, record, snapshot or stored file costs itself, is counted or named, and ends
  nothing else. A collection that got nothing has failed. An image in another CRS is not stored.
- **Tidying** (tasks 2): the long functions of `fill` and `land_collection` are split by what they do. No behaviour
  changes.
- **Two behaviours** (tasks 3): each word for a cadence has its own period, and a misspelt key of an entry is refused.
- **Documents** (tasks 3): what they say of layer 1 is true, and a count that would go stale is a command.

**Out of scope:** the frozen pipeline and its files; the layers above; any load of data.

## Capabilities

### Modified Capabilities

- `landing`: what a spoiled file costs, when a collection has failed, how often each cadence is asked, and which keys an
  entry may have.

## Impact

`engine/fetch.py`, `landing/`, `runner/`, `connectors/ports.py`, `connectors/rasters.py`, `docs/minetl/rebuild/`. No
stored file, published path or schema changes.
