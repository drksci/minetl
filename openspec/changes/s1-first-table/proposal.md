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

- New package `minetl.contracts`: pure functions for paths, keys and hashes; enums; JSON Schemas of the
  records; conformance vectors with a Python runner.
- New package `minetl.landing`: `Adapter` and `Raw` protocols, a local landing root, the `land`
  function, and one adapter (`arcgis`) that wraps the existing connector and `services/http`.
- New package `minetl.producers`: the producer registry and two producers, `decode_unit` (unit to the
  source's own table) and `map_site` (source table to the `site` base facet, calling the existing mapping
  interpreter in `sources/harmonise.py` as a function).
- New package `minetl.store`: the async `Files` port over fsspec (local in S1).
- New package `minetl.engine`: the CocoIndex v1 app (one component per unit), staging files, reuse of published rows by input hash.
- New package `minetl.runner`: `minetl add <source>` (records a pin only; URL probing is S8), `minetl run --pin`, compaction with DuckDB.
- New package `minetl.harness`: replay and expectations as a pytest plugin.
- Pin `tests/pins/au_qld_minocc/` (8 units) with `expect/`.
- Nothing existing is changed or removed. The current pipeline keeps running.

**Files touched:** `src/minetl/{contracts,landing,producers,engine,store,runner,harness}/**` (new),
`src/minetl/cli.py` (verbs `add` and `run` added), `tests/minetl/rebuild/**` (new), `tests/pins/au_qld_minocc/**` (new),
`tests/minetl/test_minetl_architecture.py` (ranks of the new packages, once the lead records the decision
of ADR 0008), `pyproject.toml` (`stamina`, `aiolimiter`), `docs/minetl/rebuild/**`, `docs/minetl/PLATFORM.md`
(package table).

**Success criteria** (iMac, native `uv`):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild -m fast` | all pass, including every conformance vector | 30 s |
| `uv run minetl run --pin tests/pins/au_qld_minocc` | writes `facets/site/v1/au_qld_minocc/part-00000.parquet`; makes no network request | 10 s |
| the same command again | zero producer calls reported; file bytes identical | 5 s |
| `uv run pytest -q tests/minetl/rebuild/test_side_by_side.py` | zero differing rows against the current pipeline's `site` output for the same pinned rows, on every shared column | 30 s |

## Capabilities

### New Capabilities

- `naming-and-contracts`: every name, path, key, hash, enum and record of the rebuild, with conformance vectors.
- `landing`: checking a source, fetching its units, storing them as served, and writing the snapshot.
- `harness`: pins, replay without a network, and expectations.
- `facets`: producing base facets from landed units through memoised producers, staging files and compaction.

### Modified Capabilities

None.

## Impact

- New dependencies: `stamina`, `aiolimiter` (both MIT, pure Python).
- Needs one lead decision before merge: seven new packages under `src/minetl/` and their ranks (ADR 0008).
- No effect on published datasets, jobs, the Worker or existing commands.
