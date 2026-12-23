# Proposal

## Why

The rebuild needs a base that later milestones add to and never rework: one module that owns every name,
path and key; a landing step that is the only code touching a publisher; a harness that is the production
path with the transport off; and one source carried end to end so the result can be compared, row for
row, with what the current pipeline produces. Design: `docs/minetl/rebuild/PLAN.md` sections 2, 3 and 7.

**Step S1, first table.** Agent time about 3 hours (20 tasks of 5 to 15 minutes, plus review). Gating
machine time on the iMac: `uv sync` 10 to 20 minutes (unmeasured), pinning under 5 minutes. Native `uv`
only. Nothing else is in this step: no `setup`, no cards, no publishing.
**Implementer:** Fable builds this step and the base adapter with its contract tests (owner decision,
2026-12-23), then hands concrete adapters to Sonnet. **Reviewer:** Opus, for `contracts` and the engine
wrapper, because both are frozen for every later step.

## What Changes

Rewritten on 2026-12-24 to what was built and is of layer 1, after every requirement and task was checked against the
code. Layer 2 (`statement`, `site`, compaction, the comparison with the current pipeline) is now in `mapping-as-built`. The
harness and the pin were never built; `source-coverage` specifies them anew.

- New package `minetl.contracts`: pure functions for paths, keys and hashes; enumerations; conformance vectors with a
  Python runner. JSON Schemas for `manifest` and `docs` only.
- New package `minetl.landing`: the `Adapter` and `Raw` protocols, the raw store, the `land` function, and one adapter
  that wraps every existing connector and `services/http`.
- New package `minetl.producers`: the producer registry and `decode` (stored units to the source's own tables).
- New package `minetl.store`: the async `Files` port over fsspec.
- New package `minetl.engine`: the CocoIndex v1 app, staging files, and reuse of published rows by input hash.
- New package `minetl.runner`: `python -m minetl.runner check`, `land` and `run`.
- New package `minetl.harness`: the contract suite an adapter passes.
- Nothing existing is changed or removed. The current pipeline keeps running.

**Files touched:** `src/minetl/{contracts,landing,producers,engine,store,runner,harness}/**` (new),
`tests/minetl/rebuild/**` (new), `tests/minetl/test_minetl_architecture.py` (ranks of the new packages, ADR 0008),
`docs/minetl/rebuild/**`, `docs/minetl/PLATFORM.md` (package table).

**Success criteria** (iMac, native `uv`):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild -m fast` | all pass, including every conformance vector | 30 s |
| `uv run pytest -q tests/minetl/rebuild/test_landing.py tests/minetl/rebuild/test_unchanged.py tests/minetl/rebuild/test_fill.py` | all pass: bodies stored as served, nothing fetched or decoded twice | 60 s |

## Capabilities

### New Capabilities

- `naming-and-contracts`: the names, paths, keys, hashes and enumerations of the rebuild, with conformance vectors.
- `landing`: fetching a source, storing it as served, writing the snapshot, and decoding it only when it changed.

### Modified Capabilities

None.

## Impact

- No new dependency: `stamina` and `aiolimiter` were planned and not needed.
- Needs one lead decision before merge: seven new packages under `src/minetl/` and their ranks (ADR 0008).
- No effect on published datasets, jobs, the Worker or existing commands.
