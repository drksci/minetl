# Design

## Context

`file` is one address and one body (`connectors/file.py`). A collection is many files, listed from stored tables
(`connectors/kind.py`, `Collection`).

## The question

A KML with `NetworkLink` elements is a listing that is itself served, like a STAC catalogue.

## What the links are (read on 2026-12-24)

| Level | Files | What they hold |
|---|---|---|
| 1 | 1 KML | 9 links, no site |
| 2 | 9 KML, one for each status of a site | 1,379 links in all (27 to 348 each), every one a different KMZ, no site |
| 3 | 1,379 KMZ, of which one was read | one site, no link |

Every link is on the host of the document. Some addresses hold a space, which has to be quoted.

A full read is 1,389 requests. The one KMZ was 2.4 KB and took 1.2 s; with the pause of 1 s that is about 50 minutes and
some 4 MB. That rests on one KMZ: others can be larger, or link further.

## Decision

Two entries, as `cog_grid` and `cog_grid_files` are: `kml_links` lists, and `kml_link_files` is a `Collection` over the
stored listing. The collection gives what is asked for without a change to it: a unit a file, a fetch that goes on after
a kill or a cap, and a file that fails alone. The documents of the tree are stored as served. A `Collection` that lists
from the publisher itself would need changes wherever a collection is ordered, waited for or listed offline.

| Case | What happens |
|---|---|
| a link to another host, too many links, documents deeper than `levels` | the listing fails as `changed_shape` |
| a file is gone, not whole or a web page | nothing of it is stored; it is counted in the run's row and asked for again |
| a file with no placemark, or that links further | a row says so in `file_error` |
| a document holds placemarks itself | it is listed as a file too |

**A refetch.** The listing gives no marker of a file, so a file is held for the cadence. It is then asked for with the
ETag kept in its record, and a 304 stands for the stored body. A file that comes back unchanged gives no table part, since
its rows are in an earlier one.

**The cadence** is semi-annual: in December 2026 the entry's document was last changed in April.
