# Tasks: fetch-integrity

Each defect is reproduced by a failing test before it is fixed (`tests/minetl/rebuild/test_fetch_integrity.py`, unless
another file is named).

## 1. Bodies

- [x] 1.1 A damaged waiting body, packed or a file of its own, of a table, a single file and a collection (ruling 1)
- [x] 1.2 Waiting bodies no current record names are removed before the fetch (ruling 2)
- [x] 1.3 An empty listing leaves what waits, and the access step survives a resume (ruling 7)

## 2. The engine's state

- [x] 2.1 The mark, the trial in a child process, and the discard, for the fetch and the decode (ruling 3)
- [x] 2.2 The public `ContextProvider` (ruling 10)

## 3. Kills, cancels and time

- [x] 3.1 A kill in the first decode asks for nothing again (ruling 4; `test_recovery.py`)
- [x] 3.2 A cancel waits for the marker and the listing (ruling 5)
- [x] 3.3 Time is checked after the host's pause (ruling 6)
- [x] 3.4 Twelve hours from the last record, for a table and a collection (rulings 9 and 13)

## 4. Commands

- [x] 4.1 `land` takes the store's lock (ruling 8; `test_cycle.py`)
- [x] 4.2 The audit's healthy run that ended with exit 1: find whether the errata merge caused it. It did not: a healthy
  run ends with 0, with the errata source in scope and whatever that source answers

## 5. Tests and documents

- [x] 5.1 The tests of landing's promises use the resumable driver, and `test_fill.py` says what may wait (ruling 11)
- [x] 5.2 The tests that failed now and then: repeated alone and under load, the cause found (ruling 12)
- [x] 5.3 ADR 0009 says why the records stay for paged sources; `OPERATING.md`
- [x] 5.4 The slow tests once on the merged code: on `bd8530ad`, 6 passed and the Access one skipped; with ten sources in
  place of one, fetching took 14% more memory and decoding 10%, against a limit of 20%

## 6. The architect's rulings on what was left open (2026-12-24)

- [x] 6.1 A damaged stored body, a file of its own or in a pack, is fetched again and put back; a healthy one is never
  written (`test_fetch_integrity.py`, `test_fill.py`)
- [x] 6.2 A state that two processes in a row ended with, and nothing finished, is discarded; one that gets further is kept
- [x] 6.3 `status` does not say that a stored source is fetched whole when its fetch may go on (`test_cycle.py`: the wording)
- [x] 6.4 `OPERATING.md`: what the gate script does now. ADR 0009: the limits
- [x] 6.5 The gate and the slow tests once on `main`: on `434af167`, 1805 passed and 2 skipped; slow, 6 passed and the
  Access one skipped; with ten sources in place of one, fetching took 11% more memory and decoding 10%
