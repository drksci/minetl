# Proposal

## Why

The owner, 2026-12-29: "can you get the documetns updated to reflect the high level concepts around how backfill / lazy / sync / on demand
loading works, from the edge / api through the data layers, including optimisations / rules / smart deduplication dependencies etc,
preflight tracing of cost"; then "suggest includng some concerete examples / flow diagrams or whatever visually and verbally
explains it" and "and the use case / why i.e data polyfills".

The parts are described in Policies, Fetching, Publishing and Unify. No page follows one request through all of them, says why
loading is split in this way, or shows it by example.

**Approved** by the architect, 2026-12-29, under the owner's request above.

## What Changes

- A page **Loading** in the guide, in the Design section, before Policies.
- **Policies** describes a rule as it was approved on 2026-12-28 (`unify-layer`): scope, fields, mode and limit, with no `trigger`.
- Nothing is built and no behaviour changes.
