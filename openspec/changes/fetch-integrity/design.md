# Design: fetch-integrity

It amends `cocoindex-sources/design.md` sections 1 to 3 and ADR 0009.

## The rulings (architect, 2026-12-24)

| | Ruling | Built as |
|---|---|---|
| 1 | Hash every waiting body as it is packed or linked; a mismatch discards that unit and fetches it again | `StoreRaw.commit` raises `DamagedBodyError` after removing every damaged waiting body, and nothing of the snapshot is written. `land` goes through the units once more; the driver finds the record without its body and asks for that unit. A collection puts the damaged files back in its list, once each |
| 2 | Before fetching, delete waiting bodies no current record names; no retry loop | `_Fetching._make_room`. A record is current when its request and version are those of this fetch, so it now holds its request |
| 3 | Find the mark, prove the state readable in a child process, discard only if it fails | `engine.app.opened`, `engine/readable.py` |
| 4 | Forget only when the source has no fetch records | `runner/fill.py` |
| 5 | `to_its_end` for the marker and the listing by reference | `ConnectorAdapter` |
| 6 | Check inside the host's turn; nothing changes without a deadline | `services/http._in_time`. The first request of a source is still always sent |
| 7 | Keep the bodies; keep the step in the record | `NothingListedError`; `_Record.steps`, `Kept.steps` |
| 8 | `land` takes `only_run` | `runner/__main__.py` |
| 9 | Twelve hours from the last record written | `_too_old` |
| 10 | The public `coco.ContextProvider` | `engine/app.py` |
| 11 | Tests that state a promise about landing use the resumable driver | `tasks.md` 5.1 |
| 12 | A test that fails now and then is a race until shown otherwise | below |
| 13 | One rule for tables and collections | `_too_old` with `NO_MARKER` |

## A state that ends the process

LMDB maps its file into memory, so a page that was overwritten can end the process with SIGBUS. Nothing in that process
can catch it. LMDB's own checks (`mdb_stat`, `mdb_copy`) are command line tools that are not installed, and CocoIndex
1.4.0 has no check. Its public `inspect` module can go through what is kept of every component and target state.

The child process works on a copy: it goes through both, then adds and removes a few components, because a page that only a
write touches does the same harm. Where LMDB notices the damage itself it
raises an error, on opening or later, and the state is discarded at once, in the same run.

An ordinary kill leaves the mark too. The state is then whole, the child ends in order, and the fetch goes on. That
costs one short process for each state that a killed run had open, and nothing otherwise.

**What is left.** The first run that meets a page spoiled between two runs is ended by it, since no mark was left. The
next run finds the mark.

And the check is not a proof. Overwriting each page of a state of 40 units in turn (23 pages), an update was ended by 7 of
them and the check noticed 6; in states of 60 and 200 units it noticed all. The seventh page is CocoIndex's index of which
component owns a target state, for which `inspect` has no reader. A state spoiled only there ends each run until its
folder is removed by hand. **Open for the architect:** the `lmdb` package (free, a new dependency) could read every entry
in the child process. A reader of LMDB's pages of our own was not considered: that would be bespoke.

## How long an unfinished fetch goes on

Without a strong marker nothing says that the publisher's data stayed the same. Records are used until twelve hours after
the last of them was written, so a fetch that gets further with each run ends, however long it takes.

**The limit of this.** A table fetched in slices, whose count did not change, can hold pages of two versions of the
publisher's data until the next fetch that is due. That is accepted: the other choice was a source that never finishes.

Pages of one table stand or fall together. Files of a collection stand alone, so only the old ones are dropped.

## A damaged body that is already in the store

Not built; the architect decides. "A stored file SHALL NOT be overwritten" (`landing`, "Bodies are stored once, as
served") allows no repair of a body in place, and a large body's file is named by its hash, so a healthy copy has nowhere
else to go. A healthy body fetched later is skipped, because the hash counts as held.

- **(a) Keep the rule.** Reading a damaged body fails by name, and a person removes the file.
- **(b) One exception, recommended:** a stored file whose bytes no longer match the hash it is recorded under may be
  replaced by bytes that do. What the publisher served is then restored, not altered.

## The tests that failed now and then

`test_a_record_that_a_kill_left_half_written_…` and `test_a_killed_chain_…` kill their own process from the fake
publisher. The signal is not delivered at once: in 40 trials the thread that sent it ran on for up to 5,382 steps, so the
fake answered the page, and sometimes the whole fetch was finished. Under load 13 of 40 runs failed. The fake now sends
nothing after the kill, and 60 of 60 loaded runs passed. No assertion was changed, and the code that is tested was right.
