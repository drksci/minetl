# Proposal

## Why

Some sources could not work because of our readers or their catalogue entries, not because of the publisher. The owner
asked on 2026-12-24 that they be mended by options and the common adapters, never by code for one source.

**Milestone M4** ([OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md)): the sources that failed on our side
work. Written on 2026-12-24, after the work: the tasks and requirements stood in `s1-first-table`. No time target was set. **Implementer:** Sonnet for the readers, Opus for the catalogue. **Reviewer:**
Opus, who merged it; the architect's drift check (Fable) is still to do.

## What Changes

- `wfs`: an empty last page ends the paging, and pages are asked for in a JSON format the server lists.
- `arcgis`: a field the reader cannot hold is left out and named in the snapshot.
- Every table kind: a publisher's column keeps its name when it is one we add, and ours moves.
- CSV: a field of any length is read.
- A body that cannot be parsed is quarantined and the last readable one stays current.
- Catalogue entries that a common reader already reads name it; the others say why they cannot be read.

**Out of scope:** code for one source; fetching as CocoIndex custom sources (M7); `fr_brgm_mines`, whose features carry
no id, which the reader requires.

**Left:** task 1.6. The Norwegian service answered 503, so its entry is not confirmed.

**Success criteria** (iMac):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/test_table_columns.py tests/minetl/rebuild/test_quarantine.py tests/minetl/rebuild/test_adapter_wfs.py` | all pass, no request to a publisher | 60 s |
| `python -m minetl.runner check no_ngu_m4eu_wfs` | ok, which closes task 1.6 | one check |

## Capabilities

### New Capabilities

- `landing`: what is done with a field, a page or a body the reader cannot take. The capability is introduced by
  `s1-first-table`; no main spec exists yet.
- `naming-and-contracts`: a publisher's column is never displaced by ours. Introduced by `s1-first-table` too.

### Modified Capabilities

None.

## Impact

- **Files touched:** `src/minetl/connectors/**`, `src/minetl/landing/{connector,land,ports,quarantine,raw}.py`,
  `src/minetl/runner/{__main__,add,discover,fill,run}.py`, `catalog/sources/**`, `catalog/enrich/sources/us.yaml`,
  `tests/minetl/rebuild/{test_adapter_wfs,test_quarantine,test_table_columns}.py`, `tests/minetl/test_minetl_wfs.py`,
  `docs/minetl/rebuild/{NAMING,OPERATING}.md`. Pull requests #308 to #310.
- **Owner decisions touched, none contradicted:** source data is published as served (D176); only landing touches a
  publisher; PLAN.md section 17, "Delta fetch, raw before snapshot, row hash, quarantine, hold".
