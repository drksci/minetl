# Proposal

## Why

The owner (2026-12-24): "I suspect we need a way of storing source layer patches / errata files -- or a clever standard
way of doing that -- maybe rules / filters idk based on all the fixups we already had to map out in yaml files -- it will
just be really slow and cumbersome to do a whole cicd round if they live in source control".

The repository bears that out in one respect and not in another (inventory in `design.md`):

- **There is nowhere to put a correction to one record.** Faults of that kind are known and written down in prose, in
  comments and in rules that no code reads: a mine 2,015 m deep, a record created in 2099, a report filed under the
  wrong label. None of them is corrected.
- **A decision about one record costs a merge.** 13 commits on 2026-12-22 edited the site override files, and
  `catalog/dossier/` is among the paths whose merge starts the live edition of about 90 minutes.
- **Most of what the YAML holds is not errata.** It says what a publisher's columns and words mean. All 49 crosswalk
  files have been committed once and never changed since.

**Milestone M9** of `docs/minetl/rebuild/OPERATING.md`. It demonstrates that a correction committed to a Hugging Face
dataset is checked, counted and reported by the next run, with no code change, merge or edition.
**Time target:** not estimated. **Implementer:** Sonnet. **Lead and reviewer:** Opus.

## What Changes

- One list of errata, `errata/errata.csv` in `drksci/minetl-facets`: a row says which value of which record it is about,
  what to do, why, on what evidence, and what the publisher's value was when it was written.
- The list is a catalogue entry like any other (`xx_minetl_errata`, kind `file`, storage `keep`), landed and decoded by
  the ordinary code.
- An entry may name the JSON Schema its rows must meet. A list that does not meet it is set aside, and the last good one
  stays in use.
- `errata`, a command that says what would become of each erratum, and which no longer fit.
- Later, with the mapping layer: errata applied to a copy of the tables as they are read, and a published table of what
  was applied to what.

Source bytes and source tables are not changed by any of this (D176).

**Out of scope:** crosswalks and mappings, which stay in source control; the mapping layer itself; the frozen pipeline
and its files; a schedule or a webhook; any judgement about access, which stays private and so may not be in this public
list.

## Capabilities

### New Capabilities

- `errata`: the list of corrections, its checks and the dry run. Source layer; can be built now.
- `errata-application`: how errata take effect and how that is audited. Mapping layer; waits for it.

### Modified Capabilities

- `landing`: an entry may state the shape of its rows, and may be asked on every run.

## Impact

Files the first two task groups may touch: `src/minetl/contracts/{types,columns,names}.py`,
`src/minetl/contracts/schemas/erratum.json`, `src/minetl/contracts/vectors/**`, `src/minetl/sources/catalogue.py`,
`src/minetl/landing/{connector,quarantine}.py`, `src/minetl/runner/{__main__,fill,errata,facet_card}.py`,
`catalog/sources/xx.yaml`, `tests/minetl/rebuild/**`, `docs/minetl/rebuild/**`.

- **Built after** `source-coverage`, whose tasks 1.2 and 1.3 declare the common settings (`cadence`, `storage`) this
  extends, and then `source-layer-defects`, which changes the same files. Unaffected by `cocoindex-sources`: the entry is
  an ordinary single `file`.
- **Dependencies:** none new. `jsonschema` is here already.
- **Live edition:** merging the code and the entry starts one, once. Editing the list starts none.
- **Owner decisions touched, none contradicted:** two datasets (the list goes in the facets dataset, "everything in the
  ontology layer"; a third dataset would contradict it); source data unaltered (D176); no compatibility layer (D174);
  nothing twice (D79); no state beside the data (ADR 0002). PLAN.md section 17: "source state in the source dataset".

## Success

| Command, on the iMac, on pinned data | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_errata.py` | all pass | 60 s |
| `python -m minetl.runner errata --file <list with a bad row>` | exit 1; names the row's id and column | 10 s |
| `python -m minetl.runner errata` | a state for each erratum, and a count of each state; exit 0 | 60 s |
| `openspec validate --all --strict` | passes | 30 s |

## What is our own code, and why

One step is ours: finding the record an erratum names, comparing the publisher's value with the guard, applying the
operation, and reporting what no longer fits. Everything else exists: the file is on Hugging Face, the `file` kind reads
it, JSON Schema checks its shape, landing keeps the last good copy, the facets publisher publishes the result.

No tool found does that step. DuckDB SQL could apply a change, but a file of statements can do anything, so it cannot be
checked before it runs, and it says neither why nor that it is out of date. JSON Patch has the guard (`test`) and
`replace`, but addresses one document by a path and not a record by its key. JSON Logic decides and cannot set. Table
Schema checks and does not correct. SSSOM maps terms. The Hub keeps history and takes proposals, and applies nothing.
Recorded as [ADR 0010](../../../docs/minetl/rebuild/adr/0010-errata.md).

## Decision

**Recommended:** the list above. It is data in a dataset, read as a source, with one row shape for every correction to a record.

**What it costs.** One entry, one JSON Schema, one small command now. A function that matches and applies six
operations, one facet and one column on `statement` later.

**What it does not do.**

- It is live on the next *run*, not on the commit. The rebuild runs by hand.
- It does not redo only the rows a patch touches. The mapping step's unit of work is a whole source, so a patch redoes
  that source, and then the site list, which is built from all sources.
- It gives up review before the change. A commit to the dataset has no gate; the checks run when the list is read.

**Unsure of:**

- Whether the volume is worth it. The inventory finds about 15 decisions that would be errata today: 11 in the override
  files, and 4 known faults. The case rests on what will come as more than 38 mappings are written, which is a judgement.
- Whether our own list belongs in `minetl-source` too, where landing would publish it beside publishers' data.
- Whether Data Studio can add a row, and whether it works on one table of a dataset that has many. Its documentation
  shows cells being edited.

## Approval

**Approved by the architect, 2026-12-24**, with trims: six operations and not nine; every erratum names one record. The
owner asked for a way to store errata on 2026-12-24, and delegated decisions other than spending and deploys the same day
(`AGENTS.md`, "Live systems").

- **Groups 1 and 2** are built after `source-coverage` merges, and after `source-layer-defects`.
- **Group 3** is built with the mapping layer.
