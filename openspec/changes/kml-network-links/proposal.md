# Proposal

## Why

`ca_on_mineral_inventory` is a KML file that holds no sites: it links to hundreds of small KMZ files, one for each map
tile, that do. No kind follows such links. The one collection kind, `ckan_files`, lists its files from the stored
tables of a CKAN portal. The ruling is to read the files one by one, at the host's pause (D178).

**Milestone M10**, the entry that waits for it. **Time target:** two hours. **Implementer:** Sonnet. **Reviewer:** Opus.

## What Changes

- The `file` format `kml` follows the network links of the document it is given, as units of the same source.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: a KML document's network links are read.

## Impact

`src/minetl/connectors/{file,ogr}.py` or one new kind, whichever the design settles; `catalog/sources/ca.yaml`; a test on a
written tree of three files. Hundreds of requests to one host at its pause, once, by the run and not by the change.

**Owner decisions touched, none contradicted:** nothing twice (D79); D178.

**Success:** `check ca_on_mineral_inventory` answers `ok` with rows, within 2 minutes.

## Approval

**On hold (2026-12-24): waiting for the owner.** The certificate exception for the Ontario host is a decision of the owner
that was not asked for before it was merged. Until they answer, it stays as it is, no request is made to that host, and
this change is not designed from the document alone.

Not approved yet, and not designed: whether it is an option of `file` or a kind is settled first.

Held until `cocoindex-sources` group 3 (collections) is merged, since its links are a collection (architect, 2026-12-24).
