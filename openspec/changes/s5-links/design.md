# Design

> Re-based 2026-12-29: see `proposal.md`. Where this design differs from it, the proposal holds.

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
`site` and `site_member`, and writes one row per report and site: `method` (`tenement_name`, `name`, `tenement`), `confidence`, `evidence`,
`licence`.

- Evidence is `{method, field, span_start, span_end, as_written, statement_id}`. A span is into the publisher's
  title. Page, element and bbox arrive with the mentions.
- Every score is divided by how many sites the fact could mean (by its square root for `tenement`).
- A title name is ignored when an area word, a map scale or a company word follows it, or "Mount" precedes it, or when
  it is one word and a mine word after another capitalised word ("Andys Hill prospect" is not "Hill Prospect").

**The publisher's own links.** Two publishers already say which mine a report is about, and that is stronger than
anything inferred. Each gives a link with `method` = `stated`, `stated_score`, and evidence naming the field.

- **Mine records that name a report** (MINOCC `Company reports`, a statement with `v_ref_kind` = `document`): the
  reference's system names the report source (`reference_systems`: `qdex` is `au_qld_gsq_reports`), its number the
  report, and the record's `site_member` row the site. `Biblio` cites `minocc-br` documents, which no report source
  lists, so it gives no link until one does; the citations stay as statements.
- **`REPORT_IS_OF_SITE_MINE`** of `report_main` holds mine names, `;` between them, never a key. The publisher's file
  list (`document_files`) says which report a file is of. A name links to the one site of that name inside the stated
  extent.

**Unresolved.** A stated link whose mine is not found (no site holds the record, no site of the name in the extent,
several, or no extent) is a row with no `site_id` and no `confidence`, which says why in `unresolved` and keeps what the
publisher wrote in its evidence. So `site_id` is not a required relation of `site_document`.

**Wiring.** Two entries in `runner/derived/links.py`, one step each in partition `all`. `extent` reads the `documents`
tables of every report source (a source of the `documents` stream that may be redistributed). `resolve_mentions`, after
`site` (and `read_text` once group B adds mentions), reads those, their `document_files` and `report_main` tables, every
`statement` partition, `site`, `site_member`, and the hashes of `catalog/minetl/rebuild/site_document.yaml` and
`lexicon/name_stopwords.yaml`. Both read by part and by column. A row's licence is the report source's, with the site's.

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
| `stated_in` | the publisher's field, e.g. `GeoJSONextent` |
| `crs_as_stated` | the reference system the publisher named; null when it named none, and the shape is read as it stands |
| `origin` | `source` |

It is a search predicate and is returned with results. An envelope that only repeats a finer shape gets no row.
Text geocoding later adds its own rows with `origin` = `inferred`; it never changes a stated one.

**No link from an extent alone** (review of sprint 2, ruling 1). As first built, a site inside the extent was a
`site_document` row with `method` = `extent`: 251,831 of 357,038 rows, which said only that the site lies in the
report's area (petroleum reports on coal sites). That is a fact about `document_extent` and `site`, which a reader
joins when it is wanted, and not a report that concerns the site. The method, `extent_score` and `extent_max_sites`
are removed. The extent is still read by `resolve_mentions`: it decides which site of a name is meant
(`name_in_extent_score`) and where a stated name is looked for (`near_m`).

**`name`, measured.** 23 of 30 read by hand were plausible, 6 a town or district of the same name, 1 wrong
(`MEASUREMENTS.md`). The rows are published with their confidence and the card says the count. Telling a town from a
mine needs the place names of group B.

## Risks / Trade-offs

- **False coordinates** (numbers that look like eastings). Mitigation: require a keyword or a zone nearby,
  and reject values outside the source's bbox.
- **Scores are judgements**, not probabilities. They are documented on the card as such and are
  parameters, so they can be tuned against reviewed links later without a code change.
