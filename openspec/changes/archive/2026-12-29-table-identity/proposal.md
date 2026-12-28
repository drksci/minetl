# Proposal: table-identity

## Why

The next layer, Unify, is built on the tables of this one, and a table does not say enough about itself
(`source-review`, C4, C7, C8, C14 and section 7). No table states its coordinate system: a reader has to find it in the
catalogue. The column that names a record is known to the connector and written nowhere. The hash of each row is worked
out at every decode and thrown away. The publisher's own label and codes for a column are stored and never read.

**Milestone:** the source layer, reopened for what Unify needs (OPERATING.md gives it its number at the merge).
**Demonstrates:** a table file, opened alone, says its coordinate system, its key and how that was known, a hash for each
row, and the publisher's words for its columns; a second run uploads nothing. **Time target:** agent time about 4 hours; the
rebuild on the real store about 2 hours of the iMac, once, not part of the build. **Implementer:** Opus. **Reviewer:** Opus.

## What Changes

1. **CRS**: `minetl.crs` in the file's footer, and the standard GeoParquet `geo` entry made from it, so DuckDB, GDAL and
   GeoPandas know the geometry. An answer that states another CRS than the entry's is refused.
2. **Key**: `minetl.key_column` and `minetl.key_from` (`stated`, `found` or `none`).
3. **Row hash**: the column `minetl_row_hash`, last in every table.
4. **The publisher's words for a column** (label, description, coded values), as Arrow field metadata.
5. One dialect of WKB, ISO, in what is published.
6. The order of rows as served is promised and tested. No column: DuckDB gives `file_row_number`.
7. A table is the same when its rows and all it says of itself are the same. Else it is uploaded, once.
8. The docstring of `contracts.keys.unit_id` says what a page's id is (C14).

**The eight things Unify asks for** (`unify-layer/design.md`, section 14):

| | Asked | Here? | Why |
|---|---|---|---|
| 1 | key column, or a hash of the row | yes | only the connector knows what the service guarantees |
| 2 | a hash for each row | yes | it is computed here already |
| 3 | rows in the order served | yes, as a promise; no column | the file has that order, and DuckDB numbers its rows |
| 4 | the CRS, refused on a mismatch | yes | only the answer can contradict the entry |
| 5 | types that do not drift | **Unify**, by the architect's ruling | see design, section 6 |
| 6 | the publisher's description of a column | yes, where it is stored already | the raw answer is this layer's to read; making rows of it is Unify's `profile` |
| 7 | `blob` and `blob_origin` | **a change of its own**, in this layer | new tables made from the snapshots, not something a table says of itself; Unify needs them with documents, not first |
| 8 | which page a row came from; first seen | no | Unify says it is not needed |

From the catalogue Unify asks one thing, the number of a key space. It is not a fact of a table and is not here.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `naming-and-contracts`: the names and the row hash of a source table.
- `landing`: what a decoded table says of itself; when a table is the same.
- `cards`: the card of a source shows it.

## Impact

`src/minetl/contracts/{metadata,columns,states,records,keys,__init__}.py`,
`src/minetl/connectors/{kind,arcgis,wfs,ogc_api,stac,ckan,osm_pbf,arcgis_image,capabilities}.py` (new members only; `parse`
is not touched), `src/minetl/landing/{connector,collection,ports}.py`, `src/minetl/producers/decode.py`,
`src/minetl/engine/{app,stamp}.py`, `src/minetl/store/tables.py`,
`src/minetl/runner/{run,compact,publish,holds,card,card_page,guide}.py`, tests, `docs/guide/`,
`docs/minetl/rebuild/{NAMING,OPERATING}.md`. Nothing else.

**Owner decisions touched, none contradicted:** source data unaltered (D176: no publisher's column or value changes);
no migrations (D174: every table is decoded again from the stored bodies); nothing twice (D79); the frozen pipeline
(D172: what it calls gives what it gave); mainstream libraries first (GeoParquet, Arrow, pyproj). PLAN.md section 17: no row.

## Success criteria

- `check.sh table-identity <files> -- tests/minetl/rebuild/test_table_identity.py`: all pass, under a minute
- the connector contract suite and `test_live_entries.py` pass unchanged
- `openspec validate --all --strict`, `ruff check` and `pyright` have nothing to say
- two runs over the pinned sample with a publisher that only records: the second uploads 0 files

## Approval

Approved by the architect, 2026-12-28, with these rulings:

- C8, types that drift, moves to Unify; the architect passes it to that design.
- A key is `found` only in a table of 20 rows or more, in a column that is distinct and never empty, and not in one that
  reads as a decimal number, a date or a text (design, section 4). A key that no longer qualifies gives way to `none` and
  stops nothing.
- An id that a server may make up at each request stays in the row hash until two fetches show that it changes.
- GeoNames: the hash is proved on a made-up table of 14 million rows. The limit was 5 GB at the approval and is 3 GB since
  the iMac froze the same day.
- A source is rebuilt and published as it is today, so that a reader never sees a table half in the old form.
