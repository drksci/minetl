# Proposal

## Why

An ArcGIS server can leave rows out of an answer and not say so. `ca_on_aggregate_inactive` gives 1,281 of 2,802 rows
when geometry is asked for, and a wide window of object ids brings fewer geometries than narrow ones. Since
`short-tables` such a fetch fails, but nothing gets the rows, and geometry a `gappy` layer lacks is told to nobody.

**Milestone M8** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- `arcgis`: a page with fewer rows than were asked for is asked for at half the size, down to `min_page_size`. The
  halves of a geometry window that lack a row are asked for on their own, down to one row.
- A fetch that is still short fails by the rule of `short-tables`, and its message names the first rows that did not
  come. ArcGIS rows are counted by object id, so that a row that came twice does not hide one that did not come.
- `gappy`: the rows the server gives no geometry for are counted, in `status` and in `catalog_source`.
- `ca_on_aggregate_inactive` is read as `gappy`.

**Out of scope:** chunks of object ids (a study area), which the count alone holds; the frozen pipeline, which asks what
it did before, of a short answer too (`ConnectorContext.halves_short` is set by the rebuild's adapter alone).

**Success:** the tests named in `tasks.md` pass, and all 2,802 rows of `ca_on_aggregate_inactive` are read.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: short answers of an ArcGIS server, and geometry it leaves out.

## Impact

`connectors/arcgis.py`, `landing`, `status` and one entry. No line of `jobs`, `sources` or `facets` changes, and no
request hash but that of the one entry.

## Approval

Approved by the architect, 2026-12-24.
