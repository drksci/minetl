# Proposal

## Why

A document becomes useful to the rest of the data when what it says about places is tied to rows:
this report mentions these coordinates, this map sheet, this locality, therefore it concerns these sites.
The reading and the tying are separate on purpose: mentions are read once per chunk and kept; resolution
is a join that can be rerun for a new kind of row or a better gazetteer without touching a document.
Design: `docs/minetl/rebuild/PLAN.md` section 9.

**Step S5, links.** Agent time about 2 hours (9 tasks). Gating machine time: none beyond S4's facets;
the producers are regular expressions and joins and run in seconds on the pin.
**Implementer:** Sonnet. **Reviewer:** Opus, for the coordinate patterns and the confidence rule.

## What Changes

- Producers `coordinates_from_text`, `mapsheets_from_text`, `places_from_text`, `resolve_mentions`.
- Facets `mention_coordinate`, `mention_mapsheet`, `mention_place`; link facets `site_document`,
  `document_place`.
- Facet `document_extent`: the extents publishers already state for their records, so documents can be
  searched by place before any text is analysed.
- Reference inputs added to the pin as ordinary units: the 1:100k and 1:250k map-sheet index, and places
  from **OpenStreetMap** (a filtered regional extract through the existing `osm_pbf` connector). OSM is the
  one source for place names; no state gazetteer or Wikidata source is ported. The share of place mentions
  in the pinned reports that OSM does not hold is measured and reported; a specialist source (mining
  districts, goldfields, historic names) is added only if that miss rate shows the need.

**Files touched:** `src/minetl/producers/{coordinates,mapsheets,places,resolve}.py`,
`catalog/minetl/facets/documents/**`, `tests/pins/**` (reference units, expectations),
`tests/minetl/rebuild/**`, `docs/minetl/rebuild/**`.

**Success criteria** (iMac, native `uv`; no container, no parser):

| Command | Expected | Limit |
|---|---|---|
| `minetl run --pin tests/pins/au_qld_gsq_reports` after S4's run | five new facets match expectations; zero PDFs opened; every row has evidence | 60 s |
| add one site near a pinned coordinate, run again | only `resolve_mentions` runs; one new `site_document` link | 30 s |
| bump `coordinates_from_text` to version 2 | it and `resolve_mentions` run; nothing else; old rows `superseded` | 30 s |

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
