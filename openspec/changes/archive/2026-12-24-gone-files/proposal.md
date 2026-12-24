# Proposal

## Why

Since `layer-1-closing`, a collection that got none of the files it asked for has failed. One that holds its files, and
lacks only some that the publisher has removed, would then be `failing` for good, and ask a person for what nobody can
mend. The architect approved this change on 2026-12-24.

## What Changes

- Such a collection's row is `ok`, with the count and class of the gone files. `status` shows them and asks for nobody,
  and the source keeps its cadence.
- It still fails when it holds nothing, or when any file failed for another reason than 404 or 410.

## Capabilities

### Modified Capabilities

- `landing`: when a collection has failed.

## Impact

`landing/land.py`, `runner/fill.py`.
