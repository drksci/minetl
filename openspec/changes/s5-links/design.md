# Design

## Context

S4 publishes `document` and `chunk` (text, a character span into the document's text, the Word file's own page number;
no `page_id` until S6). S5 reads published files only and joins `run` through S4's list (`runner/derived/`). Evidence
is a span in the document, with page, element and bbox null until S6 supplies them; it is never invented.

Parameters live under `catalog/minetl/rebuild/`, not `catalog/minetl/facets/`: the frozen facet runner loads every
file under the latter. Tests use small fixtures; there is no report pin.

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

**The publisher's own links** (group A, not yet built). Two publishers already say which mine a report is about, and
that is stronger than anything inferred: `REPORT_IS_OF_SITE_MINE` in the collection's `report_main` table, and
MINOCC's report references (`Company reports`, `Biblio`), which are statements. Each gives a link with `method` =
`stated`, the highest score in the catalogue file, and evidence naming the field. Unconfirmed: what
`REPORT_IS_OF_SITE_MINE` holds (a MINOCC site number, a name, or a list); task A.2 reads it with counts first, and
if it is not a key that a `site_member` row carries, it is matched as a name inside the stated extent.

**Wiring.** One entry in `runner/derived/links.py`, `after` = `site` (and `read_text` once group B adds mentions),
one step in partition `all`. Its inputs are the `documents` and `report_main` tables of every report source, every
`statement` partition, `site`, `site_member`, and the hashes of `catalog/minetl/rebuild/site_document.yaml` and
`lexicon/name_stopwords.yaml`. A row's licence is the report source's.

### Mentions

Group B. One entry each in `runner/derived/`, `after` = `chunk_text`, a step a part of `chunk`.

| Producer | Recognises | Row |
|---|---|---|
| `coordinates_from_text` | decimal degrees; degrees, minutes, seconds; AMG and MGA easting and northing with zone | `lon`, `lat` (only when the datum is stated or implied by the grid name), `as_written`, `crs_as_written`, `datum_stated` |
| `mapsheets_from_text` | sheet names and numbers at 1:100k and 1:250k, matched against the stored index | `sheet_id`, `scale`, `as_written` |
| `places_from_text` | OSM place names from the stored extract, exact and normalised (case, punctuation, "Mt"/"Mount") | `place_id`, `as_written` |

Every row: `id`, `chunk_id` (relation, required), `document_id` (relation, required), `evidence`
(`{page, element, bbox, span}`; page, element and bbox null when the chunk has no page), and the common columns. A mention's id is
`<chunk_id>/<kind><ordinal>`.

Patterns are data-driven tests: one line per known format in `tests/minetl/rebuild/coordinates.tsv`
(input text, expected value). A new format is a new line and, if needed, a pattern.

**Required relations** (from S4). A property of type `relation` declares `to` and `required`. At compaction a row
whose required relation is null or points to no published row is left out of the current files and counted; a run
fails only if more than a declared share of a facet's rows is left out (default 5%). `status` shows the count.

### Resolution

`resolve_mentions` is one DuckDB query per link facet:

- `site_document`: a site within 500 m of a coordinate mention scores 0.9; within the mentioned map sheet
  and named in the same document scores 0.7; within the sheet only is not a link. An unstated datum
  multiplies by 0.8. The best score per (document, site) is kept, with the evidence of every contributing
  mention.
- `document_place`: a place mention is a link at 0.8; 0.95 if a coordinate mention in the same document
  falls within 5 km of the place.

Distances and scores are catalogue values on the facet, not constants in code. Splink is used only if
exact and normalised matching misses names the measured sample shows it should catch.

```yaml
# catalog/minetl/rebuild/site_document.yaml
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
