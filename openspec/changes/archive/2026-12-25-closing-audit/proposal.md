# Proposal

**Approved by the architect, 2026-12-25,** under the owner's delegation of 2026-12-24. Part of milestone M8.

## Why

Two auditors who built none of it read what was merged since the audit at `79796e50`, before layer 1 is closed. The
first, on fetching and storing, found three faults that block closing; the second is `closing-run`. None has touched a stored table: the two
sources that a cut answer could reach hold all their 108 and 757 features, fetched without a retry, and the collection
of KMZ files has not been read yet.

1. A WFS entry with `is_paged: false` whose request timed out was asked again at half the size, and the answer was
   compared with the full size. One cut at the half was stored as the whole table.
2. A linked KMZ that is damaged, locked with a password or in an encoding the parser cannot read failed the whole
   collection, on every run, though the requirement says that a broken file costs itself only.
3. "A short answer of an ArcGIS server is asked for in halves" is not true of a layer read by lists of object ids (a study
   area, or a server that cannot page). Such a fetch fails and says so; it does not halve.

## What Changes

- The one answer of a WFS is compared with the number of features asked for in that request.
- Every way a KMZ or KML can be unreadable is that file's own failure.
- The requirement on halves says which reads it covers. No halving is added for lists of ids: the three sources read so
  have not come short, and one that does fails with the rows named.
- The requirement on the publisher's count says what it cannot see: a row sent twice beside a row left out, where the
  publisher gives its records no id.
- Decoding is no longer given the staging folder. Since `reader-proofs` it needs the store alone.
- A `//` in the path of a KML address no longer turns into another host.
- Two behaviours that no test held have one: paging on when a server never says "more", and sending the last ETag after
  a 304 that does not repeat it.

Accepted as it is: the message of a short fetch can name more rows than were left out, when a server that never says "more"
gives a short page at the smallest size. The fetch fails either way, and the first row named is the right one.

## Impact

`src/minetl/connectors/{wfs,kml_links,file_tables}.py`, `src/minetl/runner/{run,cycle,fill}.py`, their tests under
`tests/minetl/rebuild/`, `openspec/specs/landing`. The frozen pipeline shares the connectors: the requests it sends do not
change, and it too now refuses the cut answer.
