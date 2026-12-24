# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

A document becomes useful to the rest of the data when what it says about places is tied to rows:
this report mentions these coordinates, this map sheet, this locality, therefore it concerns these sites.
The reading and the tying are separate on purpose: mentions are read once per chunk and kept; resolution
is a join that can be rerun for a new kind of row or a better gazetteer without touching a document.
Design: `docs/minetl/rebuild/PLAN.md` section 9.

**Step S5, links. Sprints 2 and 3** (`docs/minetl/rebuild/SPRINTS.md`): group A, links from what the publisher
states, is task 2.2; group B, mentions read from text, is tasks 3.1 to 3.4.
**Demonstrates:** a report is tied to the sites it concerns, with the publisher's field or the words it rests on, and
adding a site reruns only the join.
**Time target:** agent time about 2 hours for group A and 5.5 hours for group B across three implementers. Gating
machine time: none; the producers are regular expressions and joins.
**Implementer:** Sonnet. **Reviewer:** Opus, for the coordinate patterns and the confidence rule. Architect: Fable.

Revised on 2026-12-23 after S7 and #246: every producer here joins `run` through the list of S4
(`runner/derived/`), reads published files only, and is tested on fixtures; there is no report pin.

## What Changes

- **Group A, no text needed:** `site_document` from the report's title, tenements and stated extent (built in
  #246), and from the publisher's own report-to-mine links (`REPORT_IS_OF_SITE_MINE` in `report_main`, and MINOCC's
  report references, which are already statements).
- **Group B, from `chunk`:** the mentions and their resolution, below.
- Required relations are checked at compaction (moved here from S4: a link's `site_id` is the first relation that
  can dangle).
- Producers `coordinates_from_text`, `mapsheets_from_text`, `places_from_text`, `resolve_mentions`.
- Facets `mention_coordinate`, `mention_mapsheet`, `mention_place`; link facets `site_document`,
  `document_place`.
- Facet `document_extent`: the extents publishers already state for their records, so documents can be
  searched by place before any text is analysed.
- Reference inputs as ordinary sources in the catalogue: the 1:100k and 1:250k map-sheet index, and places
  from **OpenStreetMap** (a filtered regional extract through the existing `osm_pbf` connector). OSM is the
  one source for place names; no state gazetteer or Wikidata source is ported. The share of place mentions
  in a hand-listed sample of stored reports that OSM does not hold is measured and reported; a specialist source (mining
  districts, goldfields, historic names) is added only if that miss rate shows the need.

**Files touched:** `src/minetl/producers/{resolve,extent,coordinates,mapsheets,places}.py`,
`src/minetl/runner/derived/{links,coordinates,mapsheets,places}.py` and one line each in its list,
`src/minetl/runner/compact.py` (required relations), `catalog/minetl/rebuild/**`, `catalog/sources/*.yaml` (the two
reference sources), `tests/minetl/rebuild/**`, `docs/minetl/rebuild/**`, this change. Nothing in `runner/run.py`,
`runner/cycle.py` or `engine/`.

**Success criteria** (fast tier, fixtures, folder publisher; no container, no parser, no model):

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_resolve.py` (group A) | `document_extent` and `site_document` match expectations; every link names its method and the publisher's field | 10 s |
| `pytest tests/minetl/rebuild/test_mentions.py` (group B) | the three mention facets and `document_place` match expectations; the text at every span equals `as_written` | 10 s |
| the same, with one site added near a fixture coordinate | only the join runs; one new `site_document` link | 10 s |
| the same, with `coordinates_from_text` at version 2 | it and the join run; nothing else | 10 s |
| `python -m minetl.runner run --offline` twice on the iMac's real store, at each sprint's close | the facets are built; the second run has `calls=0` | 30 min |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `documents`: adds mentions with evidence and their resolution to links.

## Impact

- New dependency only if names need it: `splink` (MIT), in the `doc` group.
- The link facets are the first published relations with confidence; their meaning is documented on their cards.
- **Licence.** OSM is ODbL. `place` and `mention_place` rows that carry OSM names, and `document_place`
  links (ids, confidence and evidence only), are written to their own files stamped `ODbL-1.0`, so the
  licence does not reach other facets. Whether a link facet holding only ids and distances is a derived
  database under ODbL is a legal question flagged for the owner; it is not decided here.
