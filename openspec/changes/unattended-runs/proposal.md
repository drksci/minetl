# Proposal: unattended-runs

## Why

`run` is to be started once a day by a timer, with nobody watching. The review of the source layer
(`openspec/changes/source-review/review.md`, sections 3 and 10) found that it cannot be yet: one file that cannot be read, one
expired token or one full disk ends the day for every source, a host that is down is asked again by each of its sources,
and a run that did nothing looks to a timer like one that went well.

**Milestone 1**, "runs unattended and explains itself". **Demonstrates:** with a broken file, a broken entry, a dead host and a
refused token, one `run` still fetches and decodes everything else, ends, and says each of them in `status`.
**Time target:** agent time about 4 hours; no machine time beyond tests. **Implementer:** Opus. **Reviewer:** Opus.

## What Changes

Findings are named as in the review. Each was checked at `f128e9b9`, after `source-upkeep`: all twelve still hold.

1. **A host that fails is left alone, by `run` too** (P1, P3). `run` reads and writes the record that `check`, `land`, `probe`,
   `add` and `discover` share. A host that names a time to come back is not asked before it.
2. **A page is asked for in halves only when a smaller one may help** (P3): not after a 429, nor when no connection was made.
3. **One request at a time to a host** is what is promised, whichever sources it is for (P2). It is so today; the text said more.
4. **A source that failed or is held waits a day, then 2, 4 and 7** (U6). The settings `backoff.breaker_after` and
   `backoff.breaker_max_wait_s`, which no entry uses, are removed. A period counts as over half a day early, or a daily timer
   would find a daily source not quite due and ask it every second day. One that was accepted or mended since does not wait.
5. **What cannot be read costs its own source** (U1, U2, U5). A table that cannot be read is made again. An entry that cannot be read holds
   its source. A country file that is not YAML leaves its sources, their cards and the shared tables as they are, and is said once.
6. **A refused token stops publishing, not fetching** (U3).
7. **A failed upload is not one source's fault** (U11).
8. **A run ends** (U8, U10): a source has at most four turns in a run, and no fetch starts without room on the disk.
9. **A run that could not work says so** (U1, U4): it ends with its summary and the place of the fault, `status` repeats it, and a run that
   finds another working exits 1 and says since when.
10. **CocoIndex sends no usage data**, by one line that runs before anything of ours is loaded, in place of two that depend on the order
    of imports.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: politeness to a host, waits after a failure, and what one fault may cost a run.

## Impact

`src/minetl/__init__.py`, `src/minetl/connectors/{kind,ports}.py`, `src/minetl/core/{arrow,errors}.py`,
`src/minetl/services/{browser,http}.py`, `src/minetl/sources/catalogue.py`, `src/minetl/engine/{app,fetch,readable}.py`,
`src/minetl/landing/check.py`,
`src/minetl/runner/{__main__,catalogue,compact,cycle,discover,fill,guide,holds,hub,probe,publish,run,status}.py`, `tests/minetl/rebuild/`,
`tests/minetl/test_minetl_http.py`, `docs/guide/{checks,cli,fetching,policies,publishing,runs,settings}.md`,
`docs/minetl/rebuild/OPERATING.md`.

**Shared with the frozen pipeline (D172), accepted:** `services/http.py` (a wait over the cap ends the request instead
of being cut short), `connectors/kind.py` (no halving after a 429 or without a connection) and `__init__.py` (the usage setting). None changes
a byte that is stored; the first two send fewer requests.

**Owner decisions touched, none contradicted:** nothing twice (D79); the access ladder (D83); no migrations (D174: old history rows and
host records are read as they are). PLAN.md section 17: no row.

**Out of scope:** the timer, every other finding, and the frozen pipeline's own code.

## Success criteria

- `pytest tests/minetl/rebuild/test_unattended.py` passes in under 2 minutes, with no network
- the rest of `tests/minetl/rebuild` passes; the tests that state the old design are named in `tasks.md` and changed there only
- `openspec validate --all --strict`, `ruff check` and `pyright` have nothing to say

## Approval

Approved by the architect, 2026-12-29, with these rulings:

1. P2: the wording of the spec is corrected and a test holds it.
2. The shared files (`services/http.py`, `connectors/kind.py`, `minetl/__init__.py`) may change, provided that the frozen pipeline's own tests pass
   unchanged and the entry hashes of the live edition stay the same.
3. A period counts as over twelve hours early, but never by more than half of it.
4. The four tests of the old design that `tasks.md` names may change.
5. A missing `HF_TOKEN` stays as it is today.
6. U6: a source that was held for a licence or a wrong shape, and then accepted or corrected, is tried at the next run and not after its wait.
7. U8: the 8 GiB is a named constant with its reason.
