## Why

The independent audit of `cocoindex-sources` at `3796278d` found that the fetch is not fit to run unattended. A body that
is damaged while it waits is stored for good, a source can lock itself out of its scratch, and one spoiled state file ends
every run. Each defect below was reproduced with a failing test before it was fixed.

## What Changes

1. A waiting body is hashed as it is stored. One that is damaged is dropped, and its unit alone is fetched again.
2. Waiting bodies that no record of the current fetch names are removed before anything is asked.
3. A state folder is marked while it is open. When the mark is found, the state is tried in a process of its own, and is
   discarded only when that process fails.
4. A kill while a first fetch is decoded costs no request: a source is forgotten only when it has no fetch records.
5. A cancel during the marker or listing request waits for that request.
6. The time that is left is checked after the host's pause, just before a request is sent.
7. An empty listing leaves the waiting bodies, and a resumed fetch still names the access step that answered.
8. `land` takes the store's lock, as `run` does.
9. The twelve hours of an unfinished fetch without a strong marker count from the last record written, for a table and
   for a collection alike.
10. CocoIndex's public `ContextProvider` replaces a private attribute.
11. The tests of what landing promises run with the driver that `run` uses.
12. Two tests that kill a process failed now and then. The cause was their fake publisher, which answered after the kill.

ADR 0009 says why paged sources keep records too.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: damaged bodies, the scratch, a state that cannot be used, how long an unfinished fetch goes on, the time cap.

Three of the requirements changed here were added by `cocoindex-sources`, which is not archived until its audit is closed.
This change is archived after it.

## Impact

`src/minetl/engine/{app,fetch,readable}.py`, `src/minetl/landing/{raw,land,collection,connector,transport,ports}.py`,
`src/minetl/services/http.py`, `src/minetl/core/errors.py`, `src/minetl/runner/{fill,__main__}.py` and their tests.
The frozen pipeline (D172) gives the client no deadline, so nothing changes for it. **Owner decisions touched, none
contradicted:** nothing twice (D79); source data is never altered (D176); no compatibility layer (D174): a fetch record
written before this change is not read, so an unfinished fetch asks for those units once more.

## Approval

Approved by the architect, 2026-12-24, with rulings 1 to 13 (`design.md`).
