# Proposal

## Why

The owner's intent from the start was that CocoIndex is the core and our connectors are CocoIndex custom sources. What
was built fetches outside CocoIndex (ADR 0001). That ADR was written without the CocoIndex skill, and part of its
reasoning does not hold against the documentation. This change specifies fetching inside CocoIndex, on one generic
source framework, with a storage setting for each catalogue entry.

Three owner instructions of 2026-12-24 bind it:

- Connectors are CocoIndex custom sources, with a shared framework for what repeats.
- "really want this to be structured and generic and standardised for all connectors other than their own datasource
  relative nuances".
- "it's optional how we use them and configure the sources (might just be a pass-through without persistence".

**Milestone M7** of `docs/minetl/rebuild/OPERATING.md`. It demonstrates that a run killed while fetching goes on from
the last page received, using CocoIndex's memo and none of our own resume code, and that ten sources need less than 20%
more memory than one.

**Status:** draft for the architect, then the owner. Nothing is built from it before the owner approves.
**Time target:** not estimated. The experiments of task group 1 come first and can change the size.
**Implementer:** Sonnet, one task at a time. **Reviewer:** Opus for each pull request; Fable for the experiments'
results and the close.

## What Changes

- One contract for a connector kind, in plain Python: how to list, how to fetch one unit, how to parse. Everything else
  is one shared base.
- Each unit (a page, a file) is fetched in a memoised CocoIndex component. A page names the next page.
- The permanent store is still written by our own commit, after the update. CocoIndex owns only small records in the
  work folder, so it can never delete a stored body.
- `storage` becomes a key of a catalogue entry: `keep` (default), `reference`, `pass_through`.
- Removed from the rebuild: the listing thread and its queue, the rebuild's use of the page cache, the `resume` folder.
- ADR 0001 is replaced. ADR 0002 (the published data is the only memory) stands.

**No published byte changes** for an entry that keeps the default. Unit ids, snapshots, packs and tables stay as they are.

**Files the change may touch:**

- `src/minetl/connectors/`: `kind.py` (new), `ports.py`, `registry.py`, `arcgis.py`, `wfs.py`, `ogc_api.py`, `ckan.py`,
  `file.py`
- `src/minetl/engine/fetch.py` (new)
- `src/minetl/landing/`: `ports.py`, `connector.py`, `collection.py`, `land.py`, `raw.py`, `transport.py`, `check.py`
- `src/minetl/runner/`: `fill.py`, `cycle.py`, `run.py`, `report_files.py`, `status.py`, `discover.py`, `__main__.py`
- `src/minetl/contracts/`: `types.py`, `records.py`, `states.py`, `vectors/enums.json`
- `src/minetl/harness/adapter_contract.py`, `tests/minetl/rebuild/**`
- `docs/minetl/rebuild/**`, `openspec/config.yaml`

**Success criteria** (iMac, recorded bodies, no network):

| Command | Expected | Limit |
|---|---|---|
| `pytest -q tests/minetl/rebuild/test_engine_fetch.py` | all pass: resume after a kill, a failed listing deletes nothing, a refusal stops the host | 60 s |
| `pytest -q tests/minetl/rebuild/test_adapter_kinds.py` | every table kind passes the contract suite through the component | 60 s |
| `pytest -q -m slow tests/minetl/rebuild/test_cycle.py` | the fetching memory test passes with its expected-failure mark removed | 60 s |
| the scripted run of S1 task 7.16, before and after | every file of the store and both datasets identical | 5 min |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: fetching by memoised components, what CocoIndex may delete, failure and partial runs, storage modes, one
  contract for all kinds.

## Owner decisions this touches

| Decision | Effect |
|---|---|
| "Only landing touches a publisher. Only engine imports cocoindex" (`openspec/config.yaml`) | Kept in the code: kinds and the HTTP client stay free of CocoIndex. The engine now calls them. The sentence needs that addition |
| "CocoIndex starts at landed bytes. It never does network I/O" (PLAN.md section 2, rule 1) | Replaced |
| ADR 0001 | Replaced by a new ADR, on approval |
| ADR 0002; no queue, no service, a run exits | Kept |
| Nothing bespoke without agreement (`AGENTS.md`) | Agreement is needed for three things of ours, listed below |
| Storage mode is per resource, `keep`, `reference`, `never` (PLAN.md section 1b, NAMING.md) | Per entry, and `never` becomes `pass_through` |

**What stays our own, and why it needs the owner's agreement:**

1. *The source base.* CocoIndex v1 has no connector interface to implement; its post on custom sources says so. A
   standard for all kinds has to be ours. It is plain Python.
2. *Our HTTP client's pause.* CocoIndex documents a `RateLimiter`. It spaces calls, and does not cover what the client
   does on a retry, a `Retry-After` or a refusal (design, section 4).
3. *The commit to the permanent store.* It exists and does not change.

## Impact

- The kinds in `src/minetl/connectors/` are shared with the frozen pipeline, which calls `pages()` and `decode()`. The
  base answers both until the cutover. Merges here start a live edition, so they are batched.
- Change `source-coverage` builds new kinds in the current landing at the same time. If its contract is the one in
  design section 8, its kinds move in unchanged. At the time of writing that branch held no commit, so this has not
  been compared.
- `s1-first-table` must be archived first: this change modifies two of its requirements.
- S2 task 2.2 (memory) moves here. S8 tasks B.1 and B.2 (`storage`) are replaced by group 6 here; `completion` stays in S8.

## The decision asked of the owner

**A. Fetch inside CocoIndex; the permanent store is written by our commit after each update. Recommended.** Listing and
fetching are CocoIndex components. CocoIndex tracks only small records in the work folder, through its own `localfs`
target. It is what the owner asked for, it needs no target connector of our own, and stored bytes are out of its reach.
The cost is about twenty source files, and four behaviours to prove first because the documentation does not state them.

**B. As A, and the permanent store is a CocoIndex target too**, through a target connector of our own that never
deletes. The documentation supports writing one. It is more code of ours, it holds bodies in the engine until they are
written, and it has to rebuild the packs and the snapshot that the commit already makes.

**C. Keep ADR 0001, and build only the standard contract and the storage modes in plain Python.** The least risk. It
gives the generic framework and the modes, but not CocoIndex as the core, and we keep our own resume code.

The contract (task group 2) is the same in A and C. If the experiments fail, the work falls back to C and that part is
not lost.
