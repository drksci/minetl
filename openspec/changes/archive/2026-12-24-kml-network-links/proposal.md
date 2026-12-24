# Proposal

## Why

`ca_on_mineral_inventory` is a KML file that holds no sites: it links to hundreds of small KMZ files, one for each map
tile, that do. No kind follows such links. The one collection kind, `ckan_files`, lists its files from the stored
tables of a CKAN portal. The ruling is to read the files one by one, at the host's pause (D178).

**Milestone M10**, the entry that waits for it. **Time target:** two hours. **Implementer:** Sonnet. **Reviewer:** Opus.

## What Changes

- `kml_links` lists the files that a KML document and the documents below it link to, and stores those documents.
- `kml_link_files` is the collection of those files: one unit a file, one table with the rows of all of them.
- A file of a collection is asked for again with the server's ETag, and one that has not changed adds no row.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: a KML document's network links are read.

## Impact

`connectors/kml_links.py`; the KML reader in `file_tables.py`, split so that both use it; `landing`, `engine/fetch.py`
and `runner/run.py` for the ETag; two entries in `catalog/sources/ca.yaml`. 1,379 requests to one host at its pause, once,
by the run and not by the change.

**Owner decisions touched, none contradicted:** nothing twice (D79); D178.

**Success:** `check ca_on_mineral_inventory` answers `ok` with rows, within 2 minutes.

## Approval

**The hold is lifted (architect, 2026-12-24).** The owner has allowed the certificate for the Ontario host (D179), and
the collections of `cocoindex-sources` are merged.

Approved to build by the architect on 2026-12-24, at 1,389 requests for a full read, on the condition that a fetch that is
killed or capped goes on from where it was.
