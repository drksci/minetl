# Design

## Context

S4 publishes `chunk` with text, an optional `page_id` and a character span. S5 reads only facets. Evidence is
page-level where the chunk has a page and document-level where it does not; it is never invented.

## Goals / Non-Goals

**Goals:**
- Three kinds of mention, each extracted once, each with evidence.
- Links from documents to sites and places, with a stated confidence.

**Non-Goals:**
- Lease and tenure numbers, mine names as free text (the same pattern, later). Any model call.

## Decisions

### First slice: `site_document` from publisher fields

Built ahead of the mentions, because it needs no text (`producers/resolve.py`,
`catalog/minetl/rebuild/site_document.yaml`). It reads the report source's `documents` table with `statement`,
`site` and `site_member`, and writes one row per report and site: `method` (`tenement_name`, `name`, `tenement`,
`extent`), `confidence`, `evidence`, `licence`.

- Evidence is `{method, field, span_start, span_end, as_written, statement_id}`. A span is into the publisher's
  title. Page, element and bbox arrive with the mentions.
- Every score is divided by how many sites the fact could mean (by its square root for `tenement` and `extent`).
- A title name is ignored when an area word, a map scale or a company word follows it, or "Mount" precedes it.
- The values are in `catalog/minetl/rebuild/`, not `catalog/minetl/facets/`: the frozen facet runner loads every
  file under the latter.

### Mentions

| Producer | Recognises | Row |
|---|---|---|
| `coordinates_from_text` | decimal degrees; degrees, minutes, seconds; AMG and MGA easting and northing with zone | `lon`, `lat` (only when the datum is stated or implied by the grid name), `as_written`, `crs_as_written`, `datum_stated` |
| `mapsheets_from_text` | sheet names and numbers at 1:100k and 1:250k, matched against the pinned index | `sheet_id`, `scale`, `as_written` |
| `places_from_text` | OSM place names from the pinned extract, exact and normalised (case, punctuation, "Mt"/"Mount") | `place_id`, `as_written` |

Every row: `id`, `chunk_id` (relation, required), `document_id` (relation, required), `evidence`
(`{page, element, bbox, span}`; page, element and bbox null when the chunk has no page), and the common columns. A mention's id is
`<chunk_id>/<kind><ordinal>`.

Patterns are data-driven tests: one line per known format in `tests/minetl/rebuild/coordinates.tsv`
(input text, expected value). A new format is a new line and, if needed, a pattern.

### Resolution

`resolve_mentions` is one DuckDB query per link facet:

- `site_document`: a site within 500 m of a coordinate mention scores 0.9; within the mentioned map sheet
  and named in the same document scores 0.7; within the sheet only is not a link. An unstated datum
  multiplies by 0.8. The best score per (document, site) is kept, with the evidence of every contributing
  mention.
- `document_place`: a place mention is a link at 0.8; 0.95 if a coordinate mention in the same document
  falls within 5 km of the place.

Distances and scores are catalogue values on the facet, not constants in code. Splink is used only if
exact and normalised matching misses names the pin shows it should catch.

```yaml
# catalog/minetl/facets/documents/site_document.yaml
id: site_document
summary: A document that concerns a site, with how sure we are and where in the document it says so.
producer: resolve_mentions
properties:
  - {name: document_id, type: relation, to: document, required: true}
  - {name: site_id,     type: relation, to: site,     required: true}
  - {name: confidence,  type: double}
  - {name: evidence,    type: "list<struct>"}
params: {near_m: 500, sheet_score: 0.7, unstated_datum: 0.8}
```

### Stated extents

Some publishers geocode their records. In 27,300 GSQ report records (the first 270 pages fetched, so not a
random sample; 2026-12-23) 25,777 carry `GeoJSONextent` (points, lines, polygons and their multi forms; EPSG:7844
in 25,575, none named in 201) and 25,776 carry `spatial`, which has the same bounding box as `GeoJSONextent` in
25,762 of the 25,765 compared. So `GeoJSONextent` is the shape and `spatial` mostly its envelope.

`document_extent` has one row per document and stated extent:

| Property | Holds |
|---|---|
| `document_id` | relation to `document` |
| `geometry` | WKB, WGS84 |
| `bbox` | of `geometry` |
| `h3` | cells covering it, coarser for a larger extent so a row stays small |
| `stated_in` | the publisher's field, e.g. `GeoJSONextent` |
| `origin` | `source` |

It is a search predicate and is returned with results. An envelope that only repeats a finer shape gets no row.
Text geocoding later adds its own rows with `origin` = `inferred`; it never changes a stated one.

**Link to sites.** The `site_document` relation with `method` = `extent`, not a second link facet. A site links when it lies inside the extent
(within `near_m` of a point or line). A large extent says little, so the score falls with the number of sites it
covers, n: `extent_score` / sqrt(n), and no link above `extent_max_sites`. Starting values 0.6 and 25, below
`sheet_score` because nothing names the site; both are catalogue values, tuned on reviewed links.

## Risks / Trade-offs

- **False coordinates** (numbers that look like eastings). Mitigation: require a keyword or a zone nearby,
  and reject values outside the source's bbox.
- **Scores are judgements**, not probabilities. They are documented on the card as such and are
  parameters, so they can be tuned against reviewed links later without a code change.
