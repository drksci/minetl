# Proposal: unify-inputs

**Approved by the architect, 2026-12-29**, to build after #408 (`unify-layer` milestone 0) is merged.

## Why

`unify-layer` asks eight things of the source layer (its design, section 14). `table-identity` (#407, archived) was
checked against the code on 2026-12-29:

| | Asked | In the code | Left |
|---|---|---|---|
| 1 | a key column, or a row hash | `producers/decode.py` writes `minetl.key_column` and `minetl.key_from` | nothing |
| 2 | a hash for each row | `engine/stamp.py` appends `minetl_row_hash` | nothing |
| 3 | rows in the order served | no column: the file keeps the order (`test_the_rows_of_a_file_keep_the_order_served`, a CSV) | a test for Access, whose tables need it |
| 4 | the CRS, refused on a mismatch | `minetl.crs`; `ArcGisKind.crs`, the WFS kind and `parse` refuse | nothing |
| 5 | types that drift | not asked: `unify-layer` task 2.10 | nothing |
| 6 | the publisher's description of each column | ArcGIS only (`ArcGisKind.described`: alias, description, codes); every other kind gives `{}` | the other kinds, where their answers hold it |
| 7 | `blob` and `blob_origin` | not in `src/` | both tables |
| 8 | the page of a row; first seen | not needed | nothing |

And the order of key spaces, which `unify-layer` had as its task 2.9 and which the catalogue is better asked for.

## What Changes

- `blob` (one row a content) and `blob_origin` (one row an address a listing offers a file at), made from the stored
  snapshots. A file not fetched has an origin and no SHA-256. A single downloaded file and the assets of a STAC item have
  neither until something needs them.
- For each kind other than ArcGIS: first a count of the stored answers that describe columns, then `described` for
  those that do. No new request to a publisher. Tables decoded before this get the words by the ordinary re-decode, of
  decode version 2: the change adds nothing to what a decode is keyed by.
- A test that an Access table's rows are in the order of `mdb-export`.
- `catalog/key_spaces.yaml`: one line a key space with its own source. New lines at the end; none moves or goes.
  **First order:** the day the source's entry was first committed, then the source id.

**Milestone:** unify milestone 0; `blob` is needed by unify milestone 5, key spaces by milestone 2. **Time target:**
4 agent hours. **Implementer:** Sonnet. **Reviewer:** Opus.

## How it is shown

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_unify_inputs.py` | the scenarios below | 30 s |
| `run --offline` twice on the pinned sample | the second writes no `blob` row and uploads nothing | 2 min |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: descriptions of columns for every kind that states them; `blob` and `blob_origin` of listed files.
- `naming-and-contracts`: the order of key spaces.

## Impact

`src/minetl/{connectors,contracts,producers,runner,store}/**`, `catalog/key_spaces.yaml`, `tests/minetl/rebuild/**`,
`docs/guide/**`, `docs/minetl/rebuild/NAMING.md`. `parse` is not touched (D172). Owner decisions touched,
none contradicted: D79, D174, D176.
