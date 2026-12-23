# Tasks

Groups 1 and 2 are the source layer and can be built once this is approved. Group 3 is the mapping layer: it is not
started before the owner has decided what that layer is (`mapping-as-built` 2.1).

## 1. The list, as a source

- [ ] 1.1 `ErratumOp`, `ErratumState` and the column names in `contracts`; `contracts/schemas/erratum.json`; the path of the list in `contracts`; NAMING.md and GLOSSARY.md. Verify: `test_errata.py` accepts one row of each operation, refuses each missing part by name, and fails if the schema's operations differ from the enumeration; the vector tests pass.
- [ ] 1.2 `row_schema` on an entry, checked when the source is decoded, and quarantine of a body that does not meet it (`sources/catalogue.py`, `landing/{connector,quarantine}.py`). Verify: `test_errata.py` lands a good list and then a bad one, and the tables are still those of the good one; an entry without the key has the same entry hash and request hash as before.
- [ ] 1.3 `cadence: always` (`runner/fill.py`), after `source-coverage` 1.2. Verify: `test_fill.py` finds the entry due straight after a good run, and a 304 fetches no body and writes no snapshot; one live `check` of the entry reads the list from the Hub.
- [ ] 1.4 The entry `xx_minetl_errata`, the first list with its header, and a table for it on the generated dataset card (`catalog/sources/xx.yaml`, `runner/facet_card.py`). Try Data Studio on it once: edit a cell, add a row. Verify: `check xx_minetl_errata` answers `ok`; a facets publish on a test double leaves `errata/errata.csv` in place; what Data Studio could do is written in `design.md` section 9.

## 2. The checks and the dry run

- [ ] 2.1 `check` in `runner/errata.py`: sense, guard, reach, conflicts and the state of each erratum, against the stored tables. Verify: `test_errata.py` has a test for each state, shows the order of the rows changes nothing, and shows the store is the same before and after.
- [ ] 2.2 The command `errata`, with `--file`, printing ids, states and counts. Verify: a malformed file exits 1 and names the id and column; no publisher's value is printed.
- [ ] 2.3 `errata draft`, which prints a row with its guard filled in. Verify: the row it prints passes 2.2 and has the state it should, for a text, a number, an empty cell, a text over 200 characters and a geometry.
- [ ] 2.4 `status` counts errata by state and names those that need a person. Verify: `test_errata.py`, with a stale and a conflicting one.
- [ ] 2.5 The first rows: the 4 known faults of `design.md` section 7 (ALBION's depth, the date in 2099, General Grant's position, CR2109's labels), each looked at in the stored table first. Verify: `errata` reports none as `unmatched` or `stale`. How to write an erratum is in `docs/minetl/rebuild/README.md`.
- [ ] 2.6 An ADR for the matching of our own, with the owner's agreement and its date. Verify: it is in `docs/minetl/rebuild/adr/` before 2.1 is merged.

## 3. Applying them (waits for the mapping layer)

- [ ] 3.1 `corrected`, for the six operations on a record's own columns, called by `statement`; that source's errata in its input hash. Verify: a changed erratum redoes its own source and no other; the files under `tables/` are byte for byte the same.
- [ ] 3.2 `link` and `unlink` in `site` and in the producer of `site_document`. Verify: a pair is joined, a pair is parted, and a pair joined again through a third record is held.
- [ ] 3.3 The facet `erratum_use` and `erratum_id` on `statement`. Verify: a test goes from a corrected value of a site to the publisher's cell by the published tables alone.
- [ ] 3.4 The holds: a conflict, too many rows, no list. Verify: each leaves the published facets as they were, and `run` says why.
- [ ] 3.5 At the cutover: the 11 decisions on documents and grouped sites become rows, and their YAML and its reader are deleted in the same step. Verify: `errata` reports them `applied`, and nothing in `src/` reads `documents` or `members` from `catalog/dossier/sites/`.

## Workflow follow-up

- If groups 1 and 2 are done while the mapping layer is still on hold, group 3 and `specs/errata-application` move to a
  change of their own by a written ruling, so that this one can be archived.
