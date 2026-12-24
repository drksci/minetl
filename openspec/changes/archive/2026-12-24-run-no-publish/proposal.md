# Proposal

## Why

`run` cannot fetch without publishing: `--offline` turns off both. So the commands could not be shown on the real store
without changing the public datasets, and the facets, which are on hold, are built by every run.

**Milestone M8** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- `run --no-publish` fetches what is due, stores it and decodes it, and stops there. It builds no facet, neither reads nor
  changes a dataset, needs no token, and says so in its last line. The one flag does both: a facet that was built and
  not published would have no use.
- The next ordinary `run` builds and publishes what is stored, with no new code: a run already starts with that.

**Out of scope:** `--offline`, which still builds the facets; the run on the real store.

**Success:** the tests named in `tasks.md` pass, and `openspec validate --all --strict` reports no failure.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: a run that stops after the sources' tables.

## Impact

`src/minetl/runner/{cycle,__main__}.py`, `tests/minetl/rebuild/test_cycle.py`, `docs/minetl/rebuild/{README,NAMING,OPERATING}.md`.
The frozen pipeline (D172) is not touched. **Owner decisions touched, none contradicted:** nothing twice (D79).

## Approval

Approved by the architect, 2026-12-24.
