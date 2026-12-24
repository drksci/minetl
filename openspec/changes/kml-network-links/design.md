# Design

## Context

`file` is one address and one body (`connectors/file.py`). A collection is many files, listed from stored tables
(`connectors/kind.py`, `Collection`).

## Decision to make

A KML with `NetworkLink` elements is a listing that is itself served, like a STAC catalogue: `units` can yield the
document and then each linked file, and `parse` can join them.

## What the links are (read on 2026-12-24)

| Level | Files | What they hold |
|---|---|---|
| 1 | 1 KML | 9 links, no site |
| 2 | 9 KML, one for each status of a site | 1,379 links in all (27 to 348 each), every one a different KMZ, no site |
| 3 | 1,379 KMZ, of which one was read | one site, no link |

Every link is on the host of the document. Some addresses hold a space, which has to be quoted.

A full read is 1,389 requests. The one KMZ was 2.4 KB and took 1.2 s; with the pause of 1 s that is about 50 minutes and
some 4 MB. That rests on one KMZ: others can be larger, or link further.

## Proposed, not approved

An option of `file` for `kml`, no new kind: `units` gives the document and then each linked file, as `stac` does with its
items, and `parse` joins the rows. The number of files is bounded by the option, and a link to another host is refused.
`Collection` does not fit, since its files are listed from tables that another source has stored.

*To decide:* a source that is read whole starts again when it is interrupted, 50 minutes in at worst. The change marker
would be the ten KML documents, so a KMZ that changes under its address is not noticed.

```python
def units(self, get: Get) -> Iterable[Unit]: ...   # the document, then a unit for each link of it
```
