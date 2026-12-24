# Proposal

## Why

The owner's intent from the start was that CocoIndex is the core and our connectors are CocoIndex custom sources. What
was built fetches outside CocoIndex (ADR 0001). That ADR was written without the CocoIndex skill, and part of its
reasoning does not hold against the documentation. This change specifies fetching inside CocoIndex. The generic
source framework and the storage setting it rests on are built by `source-coverage`.

Three owner instructions of 2026-12-24 bind it:

- Connectors are CocoIndex custom sources, with a shared framework for what repeats.
- "really want this to be structured and generic and standardised for all connectors other than their own datasource
  relative nuances".
- "it's optional how we use them and configure the sources (might just be a pass-through without persistence".

**Milestone M7** of `docs/minetl/rebuild/OPERATING.md`. It demonstrates that a run killed while fetching goes on from
the last page received, using CocoIndex's memo and none of our own resume code, and that ten sources need less than 20%
more memory than one.

**Time target:** not estimated. **Implementer:** Sonnet, one task at a time. **Reviewer:** Opus for each pull request;
Fable for the close.

## Approval

**Option A is approved by the architect, 2026-12-24.** The owner delegated decisions inside the source layer to the
architect that day (`docs/minetl/rebuild/OPERATING.md`). It replaces ADR 0001 with ADR 0009. D173 had accepted ADR 0001;
the owner's instructions above are the reason to depart from it.

Option A keeps three things of our own, because CocoIndex does not provide them:

1. **The connector base.** CocoIndex has no connector interface to inherit, and the owner asked for one standard base.
2. **The HTTP client's pauses, back-off and `Retry-After`.** CocoIndex has no retry for a fetch function.
3. **The commit to the permanent store.** It already exists, and option B would rebuild it.

**Build order:** `source-coverage` merges, then `source-layer-defects`, then this change. Nobody builds any of it before.

## What Changes

- Each unit (a page, a file) is fetched in a memoised CocoIndex component. A page names the next page.
- The permanent store is still written by our own commit, after the update. CocoIndex owns only small records in the
  work folder, so it can never delete a stored body.
- A listing of no units, where the last whole fetch had some, is an error. A shorter one is decided by the rules in force.
- The time cap of a source works in the one getter every request passes. Nothing cancels an update.
- Removed from the rebuild: the listing thread and its queue, the rebuild's use of the page cache, the `resume` folder.

**No published byte changes.** Unit ids, snapshots, packs and tables stay as they are.

**Files the change may touch:**

- `src/minetl/engine/fetch.py` (new)
- `src/minetl/landing/`: `ports.py`, `connector.py`, `collection.py`, `land.py`, `raw.py`, `transport.py`
- `src/minetl/landing/`: `check.py` and `pins.py`, `src/minetl/harness/adapter_contract.py`, `src/minetl/runner/`:
  `__main__.py` and `discover.py`, which name the driver they use
- `src/minetl/connectors/`: `drive.py` and `bridge.py`, the plain driver's signature; `kind.py` and each kind that sets
  `Unit.at`, one declaration
- `src/minetl/engine/app.py`: the opening of an environment, shared with `fetch.py`
- `src/minetl/runner/`: `fill.py`, `cycle.py`, `run.py`
- `tests/minetl/rebuild/**`
- `docs/minetl/rebuild/**`, `openspec/config.yaml`

**Success criteria** (iMac, recorded bodies, no network):

| Command | Expected | Limit |
|---|---|---|
| `pytest -q tests/minetl/rebuild/test_engine_fetch.py` | all pass: resume after a kill, a failed or empty listing deletes nothing, no page asked for twice at once | 60 s |
| `pytest -q tests/minetl/rebuild/test_adapter_kinds.py` | every kind passes the contract suite through the component | 60 s |
| `pytest -q -m slow tests/minetl/rebuild/test_cycle.py` | the fetching memory test passes with its expected-failure mark removed | 60 s |
| the scripted run of `named-values` 1.1, before and after | every file of the store and both datasets identical | 5 min |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: fetching by memoised components, what CocoIndex may delete, an empty listing, the time cap, failure and
  partial runs, memory.

## Owner decisions this touches

| Decision | Effect |
|---|---|
| "Only landing touches a publisher. Only engine imports cocoindex" (`openspec/config.yaml`) | Kept in the code: kinds and the HTTP client stay free of CocoIndex. The engine now calls them. The sentence needs that addition |
| "CocoIndex starts at landed bytes. It never does network I/O" (PLAN.md section 2, rule 1) | Replaced |
| ADR 0001 (accepted as D173) | Superseded by ADR 0009 |
| ADR 0002; no queue, no service, a run exits | Kept |
| Nothing bespoke without agreement (`AGENTS.md`) | Three things of ours, named under Approval |

## Impact

- `source-coverage` builds the contract and the storage modes; this change adds neither, and adds one
  declaration to each kind that sets `Unit.at`.
- S2 task 2.2, the part about fetching, moves here.
- Until this is built the code follows ADR 0001: `landing` fetches and the engine starts at stored bytes.

## The options that were weighed

**A. Fetch inside CocoIndex; the permanent store is written by our commit after each update. Chosen.** CocoIndex tracks
only small records in the work folder, through its own `localfs` target. It needs no target connector of our own, and
stored bytes are out of its reach.

**B. As A, and the permanent store is a CocoIndex target too**, through a target connector of our own that never
deletes. More code of ours, and it would rebuild the packs and the snapshot that the commit already makes.

**C. Keep ADR 0001, and build only the standard contract in plain Python.** The least risk, but not CocoIndex as the
core, and we keep our own resume code. It was the fallback if finished pages were not skipped after a kill; they are.
