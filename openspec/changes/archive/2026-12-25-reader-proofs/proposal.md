# Proposal

**Approved by the architect, 2026-12-25,** under the owner's delegation of 2026-12-24. Part of milestone M8.

## Why

The architect's review that closes layer 1 read `docs/minetl/rebuild/PARITY.md` and found readers it calls "built,
unproven". They work on the real store, but no test of the rebuild runs them from landing to table:

- pinned copies of an ArcGIS layer (`options.staged`), which 5 sources are read from (S2);
- a SPARQL result, the answer of Wikidata's query service, 2 live sources (S8). One line of a frozen test covers its reader;
- the rule that a host is asked only from the machine it answers (R7): the shared client is tested, and the commands of the
  rebuild that build it are not;
- XML (S7), whose reader is tested, but which the adapter contract suite never ran.

**What the first of these tests found.** Decoding a pinned layer from the store needed the staging folder as well: the
store holds its rows, and not the layer's description, which gives the columns their types. A live layer's description
is stored beside its rows. "The rows are rebuilt from the stored originals" (PLAN.md) was not true of these 5 sources.

## What Changes

- The description of a pinned layer is stored beside its rows, as a live layer's is, and read from there. The special
  case in the decode goes.

- The contract suite runs the three readers, and one test holds the rule on machines. Two are rows of the table of cases the suite already reads; pinned copies need a
  test of their own, since they come from the staging store and not from a publisher.
- `PARITY.md` says so.

The live pipeline builds the same kind and gets the same bytes: its tests and entry hashes do not change. The 5 sources
are read once more, from the staging folder and with no request, so that the store holds the description.

## Impact

- `src/minetl/connectors/{arcgis,arcgis_staged,drive,kind}.py`, `tests/minetl/rebuild/{serving,test_landing}.py`, `docs/minetl/rebuild/PARITY.md`.
