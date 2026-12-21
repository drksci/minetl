# Ingestion and the canonical model

**Status:** design by the lead, 2026-12-13, at the owner's direction (DECISIONS D81 to D85). Nothing here
is built. It replaces the ingestion and schema parts of SPEC sections 3 to 7 and 9 when its milestones
land, and builds on SPEC-UOD (the value model), SPEC-IDS, SPEC-VERSIONING and SPEC-HF, which stand.

It was written after reading Quinten's code and specifications, this repository's specs and code, the
publishers' own products for every Australian jurisdiction and six datasets abroad, the domain
standards, and the current documentation of the tools it relies on. Section 16 lists what was verified
and what was not.

## 1. Why

Every source is a fragment of what its publisher offers, and the schema was shaped by those fragments.

| Finding (checked 2026-12-13) | Evidence |
|---|---|
| Queensland: 2 of 36 service layers, and none of the relational database | MINOCC database downloaded: 19 tables, 21,290 sites; `Workings` 21,251 rows (shafts recorded at 9,572 sites, adits at 1,971); `Text` 51,978 narrative rows; `Production` 7,408; `Resources` 1,467; `Biblio` 62,045; `Company reports` 29,956 |
| Geoscience Australia: 76 rows of a 193,651-row compiled occurrence layer | WFS `numberMatched` |
| New South Wales: a 13,811-row, 9-column view of a 30,898-row, 52-column table | WFS `numberMatched`, DescribeFeatureType |
| South Australia 1 of 46 feature types; Victoria 3 of 15 mining types; Tasmania 1 of about 80 layers; WA 1 of 41 layers and none of the nine-table extract | service listings |
| Polygons and lines are discarded at fetch; the Australian datum is hard-coded | `fetch.py:75,109,123,162` |
| Names outside A to Z and 0 to 9 vanish from matching; slugs are ASCII only | `gold.py:194`, `sitepages.py:41` |
| The ontology harmonisation decided in D76 was never wired in | no mapping has a `harmonise:` block; `schema.py` has no such columns |
| A site page can contradict itself | title and prose pick the primary commodity differently (2,902 sites); one typo depth of 2,015 m is published because nothing cross-checks it |

Abroad the shape is the same and the flat model fails on all of it: USGS MRDS is 35 related tables
(production, resources, workings, names, references, ownership, duplicates, land-survey coordinates);
British Columbia's MINFILE is numbered relational files with up to 16 names per occurrence and
inventory by zone, year and category; Quebec separates occurrence, mineralised body and mine, in
French, with grade units coded per record; the UK's BritPits carries a coordinate-system code on each
row and parent and child sites.

## 2. Principles

1. **Full product first, then map (D81).** Mappings select from what was landed; they never shape it.
2. **Evidence is immutable and addressed by its hash.** Everything downstream is a pure function of
   hashed inputs and a versioned definition, so nothing is fetched, computed, uploaded or rendered
   twice, and any edition can be rebuilt or rolled back.
3. **One model for every country.** A new publisher adds rows, vocabulary terms and mappings. It never
   adds columns or code paths.
4. **Every value says where it came from, how far to trust it, and what it replaced** (SPEC-UOD, with
   ranks added).
5. **Nothing is silently dropped.** Every table is landed or excluded with a reason; every column has
   a disposition; every unhandled value is counted.
6. **Rules first, models second, people last.** A model writes rules that run deterministically, as
   an automatic stage of the platform; it reads individual rows only for what no rule can express; a
   person reviews what the checks set aside, not every definition.
7. **Reuse before writing.** Maintained libraries and published standards are used wherever they fit
   (section 15).
8. **Readable by people and by agents.** Every entity has a page and a Markdown card compiled from the
   same record.

## 3. Shape

```
catalogue ──► ACQUIRE ──► EVIDENCE ──► STAGE + PROFILE ──► MAP ──► CANONICAL ──► RESOLVE ──► VIEWS
 products     adapters,    originals,   lossless tables,   rules    typed core +   entities     wide tables,
              access       hashed,      column profiles    (YAML)   statements     and links    cards, pages,
              ladder       pinned                                                               explorer, tiles
                                            ▲                 ▲
                                            └── mapping compiler (model proposes rules, offline) ──┘

Every arrow from EVIDENCE onward is a memoised CocoIndex component, except RESOLVE (one whole-dataset
DuckDB step). ACQUIRE is outside CocoIndex. An EDITION is a lockfile over all of it.
```

Storage: evidence in a private Hugging Face bucket; staged, canonical and view tables in Hugging Face
dataset repositories by licence; git holds code, catalogue, mappings, vocabularies, manifests, the
edition lock and fixtures (D82).

## 4. Acquire and evidence

### 4.1 Products

`catalog/products/<cc>.yaml` declares what a publisher offers as one thing, with the licence fields of
SPEC section 4 and a `family`:

| Family | Examples | Landed |
|---|---|---|
| `registry` | mines, occurrences, deposits, workings, production, resources, references, mine waste, processing plants | always, in full |
| `documents` | report and map indexes (QDEX, DIGS, WAMEX, GEMIS), then files | the index in full; files by interest tier under a budget (section 10) |
| `context` | tenements and historic leases, drilling, samples, geology, boundaries | registered and counted; landed when a view needs them |

This is the lead's reading of "full source data": everything about mines and their workings is taken
whole. Millions of drillholes and samples are listed in the catalogue with their counts so the matrix
shows them, and land on the owner's word (owner decision 2, section 17).

### 4.2 Adapters

An adapter does two things: **discover** every table a product exposes (id, name, the publisher's row
count, declared schema, modified date) and **fetch** a table unmodified. Discovery is recorded, so a
table that appears, disappears or changes is drift, not an omission.

| Kind | Built on | Notes from the tools' own documentation |
|---|---|---|
| `arcgis_service` | `esridump` | pages by object id; dumps every layer; `--include-tables`; ask for full, ungeneralised geometry in the layer's own reference system |
| `wfs_service` | OWSLib for capabilities; our paging | always sort on a unique key; start index differs between servers |
| `package` (URL, CKAN record, DSpace handle) | `ckanapi`, `httpx` with `hishel` caching, `tenacity`, a rate limiter | original bytes kept; then extractors |
| `pinned` | the evidence store | section 4.4 |

Extractors run at stage time on the original file: `zip`; `csv`; `xlsx`; `access` (mdbtools, run as a
separate program; it read the 267 MB Queensland database and listed its 19 tables; table names contain
spaces, which broke Quinten's parser, so names are read one per line); `ogr` (file geodatabase,
GeoPackage, shapefile, MapInfo, through `pyogrio` or DuckDB spatial, both tested to carry those
drivers).

### 4.3 The access ladder (D83, amending D65)

Tried in order, per host, each attempt recorded in the manifest with what the host answered:

1. a plain request with an honest User-Agent;
2. another official distribution of the same product (a catalogue API, a storage link the portal issues);
3. a real headless browser with an ordinary browser User-Agent, letting the site's own check run.
   This fetched the Queensland zip (44,594,759 bytes, equal to the publisher's listed size) and opens
   USGS MRDS, Mineral Resources Tasmania and SARIG's deposit pages;
4. a stealth-capable browser tool (crawl4ai, Obscura), named per host in the catalogue;
5. a copy supplied by the owner and pinned.

Limits that stay: one request at a time per host with pauses; no CAPTCHA solving; no logins or
credentials taken from a site's code; TLS verification only relaxed for the one host of D70. A source
is never called blocked: the manifest says which step it is at.

### 4.4 Pins

Any product may be pinned: the catalogue records the sha256, size and the publisher's modified date.
Each sync verifies the stored object, re-reads the publisher's metadata (readable even where the file
is not) and opens one "re-pin" issue when it changes. A scheduled sync therefore never depends on step
3 or 4 succeeding that day.

### 4.5 Evidence store and manifest

> **Proposed successor (2026-12-21, not built):** the store becomes the layer **originals**, under `originals/` in the
> public bucket `drksci/minetl`, unredacted (D113; [SPEC-PIPELINE.md](SPEC-PIPELINE.md) sections 2.1 and 6.1). Its content addressing and manifest below stand.


Evidence is content-addressed: `raw/<product>/<sha256>.<ext>` for originals,
`raw/<product>/<table>/<sha256>.ndjson.zst` for service dumps (canonical JSON, sorted by the
publisher's key, hashed over **all** pages; Quinten hashed only the first). It lives in a private
Hugging Face storage bucket and never in git. Its address is its `ama://artifact/sha256/…` id.

`data/manifests/<product>.json` in git is the pin and the audit: per table, object hashes, rows
landed, the publisher's count, schema, access step used, fetch time, previous schema and count. It
follows the Frictionless Data Package shape so others can read a product without our code.

Completeness: rows landed must equal the publisher's count, or the table carries a written reason.
Budgets (requests, bytes, minutes) are per product; a product that reaches its budget is `partial`
with what is missing, and the rest of the sync continues.

## 5. Stage and profile

**Stage** converts every table to Parquet without loss: the publisher's column names, order and
types; geometry whole (GeoParquet, WKB) with its own reference system; `_row`, the stable row key
(publisher's primary key, else a declared composite, else a hash of the canonical row). One CocoIndex
component per evidence object.

**Profile** runs with it and writes, per column: type, fill, distinct count, value-shape patterns with
frequencies (`99 LONG, 9 WIDE`, `>99`, `AAA 9999`), top values, length distribution, and candidate
keys and joins between tables. Quinten built this (column statistics from Polars); it is the input to
section 7 and to the completeness matrix.

**Probe: one model reading per table, of the profile, not the rows (D86).** Computation says what a
column looks like; it cannot say what it means. After profiling, each new or changed table gets one
probe: the model is given the table's name, the publisher's description and data dictionary where
one exists, and the compact profile (types, fill, value shapes, small code lists, candidate keys),
and answers in a fixed schema:

- what the table is (which entity kind or relation, or a lookup, or a view of another table) and
  which product family it belongs to;
- for each column: what it means, the attribute it most likely feeds, its unit and whether the unit
  is fixed or per row, whether it is a key, a code, a quantity, a date, a name or narrative text, and
  the language;
- which code lists look like which of our vocabularies;
- likely joins the measured pass could not see (the third relationship pass below);
- anything that looks personal or sensitive, to be withheld.

The probe never sees bulk rows, so its cost is a few thousand tokens per table whatever the table's
size. It is cached by the profile's hash and re-run only when the profile changes; the cheapest
adequate model answers first and a stronger one is asked only where the first reports low confidence
or the measured checks contradict it. Its answers are proposals: each is tested by computation (a
claimed key must be unique, a claimed join must match, a claimed unit must give plausible values)
before the mapping compiler (section 7.2) builds on it, and they seed the compiler so it starts from
a draft instead of from nothing.

The same reading is used at discovery: given a publisher's catalogue records and service listings,
the probe sorts tables into families, flags a summary layer that has a fuller product behind it, and
finds data dictionaries. That is how "one layer of 21" is noticed by the platform and not by a person.

**Relationships are discovered, not assumed.** Profiling proposes every key and join it can find, in
three passes, and each proposal is measured before it is accepted:

1. *Declared*: keys and relationships the product states (ArcGIS relationship classes, Access
   relationships, data dictionaries).
2. *Measured*: for every pair of columns across a product's tables, and against the keys of products
   already landed, the share of values that match and whether the match is one-to-one, one-to-many or
   many-to-many. Tried directly and under a small set of normalisations (case, padding, the last
   segment of a URI, a number embedded in a string).
3. *Inferred*: where no direct match exists, the mapping compiler (section 7.2) is asked for indirect
   routes: through a join table (Queensland `Company reports` between sites and QDEX), through a
   composite key (MINFILE's occurrence, zone, year and category), through a code table, or through a
   key that changed form between two products of one publisher (WABMINES site codes against MINEDEX).
   A route it proposes is executed and measured like any other.

Accepted relationships are written into the mapping as `relate` lines with their measured match rate;
a later sync whose rate falls below the recorded figure is drift. Unmatched keys on either side are
counted and listed, never dropped.

Schema drift follows three modes, set per product (the dlt contract idea): `evolve` (land and stage
the new column, mark it undecided), `freeze` (send the sync down the existing drift path for review),
`set_aside` (stage it, exclude it from mapping until reviewed). Default `evolve` for evidence and
stage, `freeze` for anything that would change a published view.

## 6. The canonical model

### 6.1 Entity kinds

Named after EarthResourceML (as profiled by INSPIRE Mineral Resources 3.0) where it has a term, so
that sources already published in it map directly.

| Kind | What it is | Standard term | Examples of source tables |
|---|---|---|---|
| `site` | a mine, occurrence, deposit or prospect: the page-bearing thing | Mine, MineralOccurrence | QLD `Location`; MRDS `deposits`; MINFILE occurrence |
| `working` | a physical feature: shaft, adit, pit, dump, stope, tailings | MiningFeatureOccurrence | WABMINES; QLD openings and `Workings`; MRDS `workings`; USGS topographic features |
| `activity` | production over a period | MiningActivity | QLD `Production`, `MineHist`; WA `SiteProduction`; MINFILE production |
| `measure` | a resource, reserve or endowment estimate | OreMeasure, CommodityMeasure | QLD `Resources`; WA `ResourceEstimates`; GA reserves; MINFILE inventory |
| `party` | a company, operator, owner or explorer and its role over time | (none; our term) | QLD `Explorer`; MRDS `ownership`; WA `ProjectsOwners` |
| `tenure` | a lease, claim or licence | (INSPIRE area management) | QLD `Tenure`; state tenement layers; US claims |
| `document` | a report, map, plan, reference | DocumentCitation | QLD `Biblio`, `Company reports`; QDEX, DIGS, WAMEX |
| `place` | a node in the geography: country, state, county, district, field | (none) | boundaries, mining districts, MRDS `districts` |
| `term` | a member of a vocabulary | SKOS concept | section 6.5 |

Relations are rows too: `site–working`, `site–activity`, `site–measure`, `site–party(role, from, to)`,
`site–document`, `site–tenure`, `site–site` (parent of, part of, same as, duplicate of: BritPits
parents, MRDS `dups`, Quebec's occurrence and body), `site–place`.

### 6.2 Typed core plus statements

Two physical forms, chosen per attribute in the registry (`catalog/ontology/attributes.yaml`):

- **Core columns** on the kind's table for what nearly every record has and every query filters on:
  identity, kind, preferred name, primary geometry, status, primary commodity. Typed, columnar, fast.
- **Statements** for everything open-ended, multi-valued, time-varying or contested: one row per fact.

```
statement(subject_id, attribute, rank,
          value_term | value_num | value_text | value_date | value_geom | value_ref,
          unit, value_min, value_max, qualifier,          -- quantities and ranges
          original, lang,                                 -- what the publisher wrote, and its language
          valid_from, valid_to, time_precision,           -- when it was true
          provenance, confidence, basis_id, evidence)     -- SPEC-UOD; evidence = product/table/_row/column
```

Why both: a pure fact-per-row store is documented as several times slower for attribute queries and
hard to use (Overture replaced free-form tags with a typed schema for that reason); a wide table per
country is what broke. Health-data models (OMOP, FHIR) and Darwin Core settle on the same hybrid:
typed value columns, routed by domain, with a wide core. Readers never query statements directly
unless they want to; they read the views of section 9.

**Ranks** (from Wikidata): `preferred`, `normal`, `deprecated`. A corrected or superseded value is
kept and marked, never deleted; the 2,015 m depth becomes a deprecated statement with the reason.

**Absence** stays a value: `unknown` and `not_applicable` are written per SPEC-UOD when a view is
compiled, so D77 ("every record carries every field") holds for every published table.

### 6.3 Value types, each defined once

| Type | Carries | Handles |
|---|---|---|
| quantity | number or range, unit (UCUM code), the original string, qualifier (`>`, `~`), normalised SI value | feet, short tons, troy ounces, "units fixed by convention" (the mapping states the unit) and "units per row" (MRDS, Quebec) alike; `pint` converts |
| time | instant or period with precision (year, decade, "pre-1900") | production periods, mine life, cumulative totals marked as such |
| name | text, language, script, kind (preferred, former, alias), a folded form for matching | non-Latin names; MINFILE's 16 names; folding by Unicode rules, not `[^A-Z0-9]` |
| geometry | any type, source reference system kept, WGS84 computed, accuracy in metres, what the point represents (shaft collar, claim centre, centroid) | per-row reference systems (BritPits), old datums (NAD27, AGD66 through `pyproj` with grids fetched from the PROJ CDN), publishers' accuracy codes |
| place path | ordered place ids from versioned open boundary sets (geoBoundaries or Overture divisions; GADM is not usable in published data) | counties, districts, mining divisions; no column per level |
| term | vocabulary and code | section 6.5 |
| text | text, language, text kind | narrative fields (section 7.3) |

### 6.4 Identity

Unchanged for what exists: `site_uid = source_id:native_id`, `ama_id` from the anchor. Extended, not
replaced: every record is `ama://record/<jurisdiction>/<product>/<table>/<_row>`; related entities
are keyed by their record id and linked to the site through `site_members`. The alias table of
SPEC-IDS (specified, unbuilt) is built here, because landing fuller products will move anchors.

### 6.5 Vocabularies and crosswalks

Vocabularies stay in `catalog/ontology/` (Quinten's, D36). Two additions:

- **Crosswalks in SSSOM**, one file per source vocabulary: each local term mapped to ours as exact,
  broader, narrower or related (SKOS), with who asserted it and how sure. A publisher's status list
  that mixes exploration stage with operating state (MINFILE, MRDS, OMI) maps to two of our
  attributes instead of being forced into one.
- **Published spines where they exist**: CGI commodity and mine-status lists for alignment; the
  CRIRSCO–UNFC bridging document for resource categories, so JORC, CIM/NI 43-101, SAMREC and PERC meet
  at CRIRSCO categories and a pre-code estimate is "historical", not forced into Measured or Inferred.

Labels carry languages; identifiers are language-neutral.

## 7. Mapping

### 7.1 Dispositions

A mapping file lists every staged column of every table it reads, with exactly one disposition:
`map` (to a core column or a statement attribute), `key`, `relate` (a link to another entity), `text`
(section 7.3), or `exclude` with a reason. Mappings are YAML, run deterministically inside CocoIndex,
and carry versions. The existing ops (`map`, `lookup`, `codes`, `split`, `parse`, …) stay. Confidence
is computed from the mapping's declared match quality and the record's qualifiers (SPEC-UOD 4.3),
which settles the contradiction with SPEC 6.2.

### 7.2 The mapping compiler

Hand-mapping hundreds of tables is the bottleneck, and Quinten's answer (a model drafting mappings)
never executed one. This closes the loop:

1. **Profile** (section 5).
2. **Cluster** the values no rule yet handles, by shape.
3. **Propose**: a model sees the column's profile and samples of the largest unhandled cluster, and
   writes a rule (a lookup, a pattern, a unit, an extraction into several attributes, a crosswalk
   entry), or a disposition with a reason.
4. **Execute** the rule over every row; measure what it covered and what it got wrong on a held-out
   sample.
5. **Repeat** on the residual until nothing is unclassified or the residual is below a stated floor.
6. **Residual** rows go to per-row extraction (7.3).

The model writes rules, not values: cost scales with the number of distinct patterns, not rows.

**It is part of the platform, not a development step (D86).** The compiler is a pipeline stage that
runs by itself in the workflow whenever profiling finds something no rule covers: a new product, a
new table or column, a new value shape. It uses the `ANTHROPIC_API_KEY` Actions secret, the Batch
API and prompt caching, under a token budget per run and per month that stops it, not the sync.

- **Determinism is kept by pinning the output, not by avoiding the model.** A compiled rule is an
  artefact with an identity: the hash of the profile cluster it was written for, the prompt version
  and the model. It is stored with the mappings and named in the edition lock. A rebuild reads the
  pinned rule and never calls the model again; the same inputs give the same bytes.
- **A rule is accepted automatically only if it proves itself**: it must cover what it claims on the
  full column, agree with a held-out sample the model did not see, leave every reference record's
  output unchanged (or change only records in the cluster it targets), and keep the ledger balanced.
  A rule that passes goes live in that sync and is listed in the run's report; one that fails, or
  that touches a published view's meaning (a status map, a unit, a key), is set aside and opened as a
  pull request for a person.
- **Nothing waits on it.** Values no accepted rule covers stay as text with an `infer` or `display`
  facet and are counted in the ledger, so a sync always completes.
- Profiling, relationship discovery and the ledger are plain computation and run every sync with no
  model at all.

Per-record enrichment (reading individual rows or documents) remains a separate, opt-in pass under
SPEC-UOD section 7.

### 7.3 Text

Every free-text column is `text` with one or more **extraction facets** (Quinten's term): the
attributes it can yield and how.

| Mode | Meaning | Result |
|---|---|---|
| `rule` | a registered deterministic rule, with its version (`dimensions_v1` today) | `derived` statements |
| `infer` | a model reads the row; requires a calibrated prompt version and a budget | `inferred` statements with citations to the text, opt-in for readers (SPEC-UOD 7) |
| `display` | shown and searched, nothing extracted | a text statement |

A column usually has `rule` then `infer` for what the rule leaves. The Queensland `Text` table (34
kinds of narrative, 255 characters each) is the first target. No public benchmark exists for model
extraction from mining reports, so each prompt version is published only after its own labelled
sample.

### 7.4 Checks at mapping time

Cross-attribute rules run as registered checks and demote, never delete: depth against the other
dimensions and against linked workings; production period against mine life; a commodity absent from
the vocabulary. A failed check lowers rank and confidence and is listed in the completeness report.

### 7.5 Corrections

An overlay in `catalog/pins/` with a reason, applied at mapping time as a `preferred` statement
beside the publisher's (now `deprecated`) one. Evidence is never edited.

## 8. Resolve

Cross-source resolution stays one deterministic DuckDB step with today's rules, guards and anchors
(SPEC 7, D73), reading names, positions, commodities, cross-references and priority from the
canonical tables instead of silver. It gains what the fuller data offers: publishers' own
cross-reference tables (MRDS `other_dbs` and `dups`, MINFILE's national inventory number, NRCan's
jurisdiction id) as explicit `same as` edges; folded multilingual names; and one-to-many site
relations so a parent and its satellites are linked, not merged. Splink is worth a measured trial
against the hand rules; it is adopted only if ids stay stable and results are reproducible.

Survivorship per attribute (first known, union, min, max, anchor) is unchanged and now reads ranks:
only `preferred` and `normal` statements compete.

## 9. Views and the knowledge layer

Views are compiled, disposable, and the only thing most readers touch.

- **Wide tables**: today's gold sites and features, column for column, plus related tables
  (`activities`, `measures`, `documents`, `parties`, `workings`) keyed by `ama_id`. Site-level figures
  (total production, greatest depth, counts of workings by type) are registered derivations over the
  kept rows, never flattened at ingestion.
- **Explorer file, points, index and site pages**: as now, generated from the wide tables.
- **Cards**: one per entity, compiled once and rendered twice, as the HTML page and as Markdown, so
  they cannot disagree. A card has front matter (id, kind, edition, hash), facts with provenance,
  relations as links by stable id with backlinks, the publisher's text quoted as evidence, and a
  "not known" list. Three sizes: a one-line stub, a card of a few hundred tokens, a full dossier.
  Places, commodities, districts, sources and terms are hub cards, so the graph is walkable without a
  query language.
- **Where cards live**: rows in Parquet on the Hub (a repository folder holds at most 10,000 entries),
  and `.md` twins beside the HTML pages on the site. An `llms.txt` index is added because it is
  cheap, not relied on (measured use by agents is low).
- **Tools for agents**, read-only, over the static files: `search` (text, and precomputed embeddings
  in Parquet), `get(id, size)`, `neighbours(id, relation)`, `query` (SQL over the views, capped by
  rows and characters), `evidence(id, attribute)`. Served as a stateless tool server on the existing
  Worker behind the invited sign-in (D78); the static files themselves keep D61.
- **Enrichment**: agents propose, never edit. A proposal is an `inferred` statement with model, prompt
  version and required citations, held in a review queue (the OpenStreetMap and Wikidata rules for
  automated edits: a documented plan per pass, a separate identity, small first batches, everything
  revertible). The "not known" lists are the work queue, highest interest tier first, under a spend
  cap. Free-form research notes are a separate layer and never mix with publisher values.

No graph-RAG index is built: published costs are high, results are inconsistent, and the data's own
links already are the graph.

## 10. Documents

The report systems are a product family of their own and the richest evidence for old mines. They
arrive in two steps: the **index** (every report, map and plan with its identifier, title, year,
authors, and its link to sites), landed in full like any registry table; then **files**, acquired by
interest tier through the queue of SPEC-RESOURCES section 5 under a budget, with company reports kept
private until the publishers' position is known (D55).

What the systems hold and how each can be read (surveyed 2026-12-13; counts are the systems' own):

| System | Records | Enumerated by | Link to sites | Files | Licence as stated |
|---|---|---|---|---|---|
| Queensland GSQ portal (successor to QDEX) | 107,679 reports; 10,958 map collections | CKAN API (answers plain requests) | by key: the database's `Company reports` (29,956 rows) and `Biblio` (62,045); also a footprint polygon and permit number | PDF, TIFF, OCR text | CC BY on every record |
| WA WAMEX | 119,296 reports | ArcGIS layer | A-numbers on the historical exploration layers; none on MINEDEX; footprint polygon | short-lived signed links from a page behind a browser check; a full copy is offered on a hard drive | CC BY 4.0 on the index; files not stated |
| Victoria GSV | 160,932 records, 13,510 historic mining plans | the search page only (its API carries an embedded credential, which is not used) | a site-id field, and tenement | PDF and TIFF, plain requests | not found |
| NSW DIGS | over 140,000 reports, about 3.5 million pages | its search returned nothing on the day; not enumerated | report-number text in the occurrence table (`reference` on 23,572 rows) | untested | not found; confidential while a title is active |
| NT GEMIS | 30,943 mineral exploration reports | DSpace REST API | mine or prospect name and tenure text | PDF, plain requests | no licence field |
| Tasmania MRT | 12,959 indexed | ArcGIS layer | tenement, map sheet, a deposits field | detail pages open in a browser; no file link seen | not found |
| SA SARIG | not found | catalogue refused both a plain request and a browser | not found | untested | not found |

Three things follow. The index lands in full and cheaply everywhere it is enumerable. Linking is by
key in Queensland and Victoria, by number-in-text in NSW, and by name, tenure and footprint
elsewhere, so the relationship discovery of section 5 and a spatial footprint join are both needed.
And only Queensland states a licence for the reports themselves: files from the other systems stay
private until each publisher's position is read or asked (D55), while their index rows, which the
publishers do license, are published.

## 11. Processing

| Step | Runs in | Memo key |
|---|---|---|
| discover, fetch | plain Python, outside CocoIndex (a fetch is not a pure function and must never cause outputs to be deleted) | manifest comparison; conditional requests |
| stage, profile | CocoIndex component per evidence object | object hash, stage version |
| map, text rules, checks | CocoIndex component per staged bucket | bucket hash, mapping and registry fingerprints |
| inference, embeddings (later) | CocoIndex component per text or card | content hash, component `analysis_id` |
| resolve | one DuckDB step | inputs' hashes |
| views, cards, pages | CocoIndex components per partition or entity | inputs' hashes, template version |

Outputs go through a custom CocoIndex target for Parquet on the Hub (the documented target-handler
mechanism: it reconciles desired against previous state, so only changed files are written and stale
ones removed). CocoIndex's local state stays a disposable cache. Component versions come from the
registry of SPEC-VERSIONING, starting with the new components; the single `PIPELINE_VERSION` retires
as each old component is replaced.

`sync.yml` remains the one scheduled workflow: discover, fetch what changed, update, resolve, views,
checks, publish. Anyone can run one product locally against a folder with
`uv run python -m ama.sync --product <id>`; no token is needed.

## 12. Storage and editions

> **Proposed successor (2026-12-21, not built):** repositories, layout, editions and the scheduled run are in
> [SPEC-PIPELINE.md](SPEC-PIPELINE.md) sections 6 to 8; documents and their text in its section 11. The rest of
> this document, including the canonical model and the access ladder, stands.

| What | Where | Why |
|---|---|---|
| evidence | private Hugging Face storage bucket (mutable, unversioned, deduplicated; a documented product) | immutable objects need no history |
| staged and canonical tables | `drksci/ama-sources`, or `drksci/ama-restricted` by the licence gate | SPEC-HF |
| views, cards | `drksci/ama` | SPEC-HF |
| code, catalogue, mappings, vocabularies, manifests, lock, fixtures | git | reviewable |

Plain Parquet with our own manifest. Iceberg needs a catalogue service to write, Delta cannot read
geometry columns, DuckLake allows one writer and is untested over Hub paths.

An **edition** is `editions/<id>.lock.json`: every evidence hash, every definition version, every
repository commit. Publishing is one commit per repository, tagged, written last-manifest-wins
(SPEC-HF 5). Hub guidance shapes the layout: few, larger files; under 100 files per commit; history
squashed when it passes a few thousand commits. Rebuilding from a lock gives the same bytes; rolling
back is repointing the site at the previous tag; the diff of two locks is the changelog and the list
of pages to regenerate (D80).

**Licences.** Any licence is acceptable for a tool (the project distributes data, not software;
D85). For data, the gate decides per product and, in views, per value: only `redistribute: true` with
`licence_evidence: confirmed` reaches a public repository; non-commercial, share-alike or
fee-licensed inputs stay on the restricted side unless the owner decides otherwise.

## 13. Contracts and the completeness matrix

Generated from the catalogue, manifests and mappings, so a new table is covered without a new test:

1. every discovered table is landed or excluded with a reason;
2. rows landed = the publisher's count = rows staged, per table;
3. staged columns = the publisher's declared columns;
4. every staged column has a disposition; every rule is registered at its current version;
5. `_row` is unique per table and stable across rebuilds;
6. the views reproduce the registry: every attribute present with its companions, absence explicit;
7. existing `site_uid` and `ama_id` values are unchanged, or aliased;
8. the licence gate routes every product and value; removing it fails a test;
9. no evidence or data file is tracked by git outside the fixtures;
10. the record ledger balances at every stage for every table (13.1);
11. every reference record gives its expected output at the current rule versions (13.2).

### 13.1 The record ledger

Counts per table are not enough: a row can be landed and still never reach a page. Every sync writes
a ledger that follows records, by `_row`, through every stage and accounts for each one:

```
discovered (publisher's count) → fetched → persisted in evidence → staged
   → mapped (rows that produced at least one statement) → resolved (attached to an entity)
   → in a view → on a card or page
and, per extraction facet: eligible rows → handled by a rule → queued for inference → inferred → left as text
```

At each arrow the ledger gives the number carried forward and the number that stopped there, with the
reason drawn from a closed list (excluded table, duplicate of another row, no key, failed a check,
outside every catalogued country, withheld by licence, no rule yet, budget reached). The numbers must
balance: in equals out plus stopped, at every stage, for every table, or the sync fails. The ledger is
published with the edition and is what the completeness matrix is generated from, so "600 gold rows
with no country are missing from the explorer" is a line in a report instead of a discovery.

### 13.2 Reference records

Each product carries a small, stable set of reference records chosen to cover its cases: every
status value, every working type, each shape of every text field that an extraction rule handles, the
known oddities (a typo depth, a name in another script, a row with no geometry). For each, the
repository holds the input as the publisher gave it and the expected output at every stage (staged
row, statements, entity links, the facts on the card), stamped with the versions of the rules that
produced it.

They are used three ways:

- **Each sync, against the live source**: the reference records are looked up in what was just
  fetched. If the publisher changed one, that is reported as upstream change; if the input is the
  same and our output differs, the machinery changed without a version bump, and the sync fails.
- **In CI, offline**: the stored inputs run through the pipeline and must give the stored outputs,
  per rule version. A rule cannot change behaviour silently.
- **When a rule's version is bumped**: the expected outputs are regenerated and the diff is the thing
  a reviewer reads.

The mapping compiler proposes the set (one record per value-shape cluster it wrote a rule for), a
person approves it, and it grows whenever a fault is found: the Albion record becomes a reference
record the day its fault is fixed. Records whose licence does not allow redistribution are stored as
hashes of input and output, not as text.

`docs/SOURCE-COMPLETENESS.md` is the same information as a table: one row per table of every product;
columns raw landed, staged, mapped, harmonised, in gold, in the explorer and pages, text tagged,
tests, notes; cells `done`, `partial (what is missing)` or `not started`. From milestone M2 it is
generated by `python -m ama.completeness` and CI fails on a stale copy.

## 14. Paper mappings

The model was tried on paper against six real products before any code.

| Source table | Lands as | What it exercised |
|---|---|---|
| QLD `Location` (21,290 × 22) | `site` core; names; point with accuracy in metres; status and exploration status as two attributes; size; `WORK_EXTENT` as text with `dimensions_v1` | the 2017 snapshot and the live layer are two products about the same sites: joined on `SITE_NO`, newest `preferred` |
| QLD `Workings` (21,251 × 28) | statements on the site: counts or flags per working type (shafts, adits, declines, stopes, pits, trenches, dredging); not `working` entities, because no positions are given | "the site has shafts" is a different fact from "this shaft is here"; both forms needed |
| QLD `Production`, `MineHist`, `Total_Ores_Prod` | `activity` rows with period, ore type, amount; totals as `activity` with period "cumulative"; a unit column beside each metal | units per value; totals kept apart from periods so nothing is double counted |
| QLD `Resources` | `measure` with tonnage, grade, reference and year | no reporting code given: category `unclassified`, not guessed |
| QLD `Biblio`, `Company reports` | `document` rows and `site–document` links; CR numbers key into QDEX | the index arrives before any file |
| QLD `Text` (51,978) | text statements by kind, with extraction facets | the mapping compiler's first target |
| QLD `Host_Rock`, `Gen_Model`, `Det_Model`, `OreObs`, `Orebody*`, `Oremin_Age` | geology statements with vocabulary terms | open-ended attributes with no core column |
| QLD `Explorer`, `Tenure` | `party` with role and period; `tenure` | parties are entities, not strings |
| WA MINEDEX extract | `site`; `activity` from `SiteProduction` (27,606, cumulative, quarterly or annual); `measure` from `ResourceEstimates` (74,644); `party` from owners; text from `SiteNotes` (115,335) | period types; 950 individual owners are personal data and are withheld from public views by rule |
| USGS MRDS (35 tables) | `deposits`→`site`; `names`; `coords` and `plss_coordinates`→ geometry and a land-survey place path; `production(_detail)`→`activity`; `resources(_detail)`→`measure`; `workings`→ statements; `ownership`, `holdings`→`party`; `reference`→`document`; `dups`, `other_dbs`→ `site–site` and `same as`; `comments`→ text | a non-metric, non-ISO place system; publisher-supplied duplicate links; a record-quality grade A to E feeding confidence |
| BC MINFILE | occurrence→`site`; up to 16 names; two mining divisions→ place path; status→ stage and operating state; production→`activity` (grams, kilograms, tonnes by convention); inventory by zone, year, category→`measure` keyed by zone; capsule geology→ text | units fixed by convention are stated in the mapping; its own reserve classes cross-walked; licence "Access Only" routes it to restricted |
| Quebec SIGEOM | indice, gîte, mine→ three `site` records linked `part of`; French names and text with `lang: fr`; grade units coded per record; NI 43-101 and "historical" tonnage columns→`measure` with category | language; three concepts where others have one; historical estimates |
| UK BritPits | `site` with parent links; a reference-system code per row; non-extraction facilities (wharves, rail depots)→ a site kind that default views exclude; operator→`party` | per-row coordinate systems; the full set is fee-licensed, the index is open: two products, two gate outcomes |

What the exercise changed in the design: counts-per-site and positioned workings both had to be
expressible; totals needed a period type; site-to-site relations had to be first-class; a status
could not be one attribute; licence had to attach to a product, not a publisher.

## 15. Decisions, prior art and reuse

### Decisions with alternatives

| # | Decision | Alternatives | Why |
|---|---|---|---|
| I1 | Catalogue by product, with discovery | lists of layers by hand | hand lists are how every source came to be a fragment |
| I2 | Typed core plus typed statements, views compiled | wide tables per entity (today); pure fact-per-row | wide tables broke on the first relational product and would again per country; pure fact rows are slow and unfriendly (documented); the hybrid is what comparable models converged on |
| I3 | Evidence immutable, hashed, pinned by a manifest in git | a rebuildable cache (SPEC 3 today) | audit, re-pin, rollback and reproducible editions all need it |
| I4 | Fetch outside CocoIndex; every per-item step inside; resolution outside | everything in; nothing in | purity and output ownership decide it; CocoIndex documents no general join |
| I5 | Related tables are entities; site figures are derivations | flatten at ingestion | flattening loses the series and the provenance and is redone for every question |
| I6 | A model compiles rules; rules run | hand mapping only; a model mapping rows (Quinten's intent) | hand mapping does not scale to hundreds of tables; row-by-row inference is costly, unrepeatable and was never made to work |
| I7 | Ranks keep superseded values | overwrite; delete | evidence of what a publisher said, and of what we changed |
| I8 | Plain Parquet and a lockfile on the Hub | Iceberg, Delta, DuckLake; git as the store | each alternative needs a service or lacks geometry; git already holds 88 MB in 520 files |
| I9 | Cards as a compiled view, rendered twice | a separate wiki or knowledge base | one record, two renderings, no drift |
| I10 | Access ladder with pins behind it | refuse on first refusal (D65); rely on browsers | the data is public; a pin means no sync depends on a firewall's mood |
| I11 | Reuse libraries for acquisition, formats, units, crosswalks, validation | our own | less code to own; table below |

### From Quinten

| Taken | Not taken |
|---|---|
| base feature with typed kinds and any geometry; linked non-spatial entities; facets and extraction facets; per-attribute provenance; the raw asset tree (source → extracted → tables) with manifests; column profiling; model-drafted mappings as proposals; its vocabularies (already here); mdbtools for Access | model-derived ontologies and the reconciliation loop (in its code they are copies of one pipeline and never produced harmonised rows); OWL at run time; Postgres as the store; hashing only the first page; an Australian country constant |

### Libraries and standards

| Need | Use | Licence |
|---|---|---|
| ArcGIS services | `esridump` | MIT |
| WFS, CKAN | OWSLib, `ckanapi` | BSD, MIT |
| HTTP, cache, retry, rate | `httpx` + `hishel`, `tenacity`, `PyrateLimiter` | BSD, Apache, MIT |
| Browser steps | Playwright; crawl4ai or Obscura where a host needs it | Apache; per tool |
| Access | mdbtools (separate program); UCanAccess as the fallback | GPL/LGPL; Apache |
| Vector formats | `pyogrio`, DuckDB spatial, GeoParquet | MIT |
| Datums | `pyproj` with PROJ CDN grids | MIT |
| Units, dates | `pint` (UCUM codes), `dateparser`; our dimension parser stays | BSD |
| Crosswalks | SSSOM (`sssom-py`), SKOS relations | MIT |
| Validation | `pandera` | MIT |
| Matching | `rapidfuzz`; Splink on trial | MIT |
| Extraction | `instructor` with the Batch API and prompt caching | MIT |
| Boundaries | geoBoundaries or Overture divisions | CC BY 4.0 / ODbL |
| Publishing | `huggingface_hub`, `mlcroissant` | Apache |
| Search, tiles | Pagefind, PMTiles | MIT, BSD |
| Entity and attribute names | EarthResourceML via INSPIRE MR 3.0; CGI vocabularies; CRIRSCO–UNFC bridge | CC BY 4.0 (INSPIRE); others referenced, not copied, until their licences are confirmed |

## 16. What was verified, and what was not

Verified by the lead: the Queensland zip's size and contents; the 19 tables and their counts; the GA
and NSW row counts; the two Queensland services' layer lists; MRDS's table list from its own page;
the access ladder's third step on five hosts. Read from documentation by research sessions, not
re-checked: Hugging Face limits and buckets; CocoIndex's target mechanism; library release dates and
licences (from PyPI and a dependency index, since GitHub itself was not reachable for other
repositories). Not verified: the current MRDS field list and units; MINFILE's present structure (the
coding manual read is from 2007); whether the US S-K 1300 code is in the UNFC bridge; whether
CocoIndex state can be shared between CI runs; mdbtools on newer `.accdb` files (the NT database);
the licences of the EarthResourceML schemas and CGI vocabularies.

## 17. Changes to existing rules, and decisions for the owner

Changed by this design, each in the pull request that builds it: SPEC 1 rule 1 ("git is the
database"), SPEC 3 to 7 and 9 (layers, catalogue entry, silver schema, mappings, features), D7, D46
(raw responses now kept), D65 and AGENTS rule 6 (the access ladder), D76 (built on this model).

Kept: ids and permalinks, the licence gate, D31, D39, D61, D73, D75, D77, D79, D80, deterministic
byte-identical rebuilds. Changed by D86: SPEC 13's "no model in scheduled jobs" now reads "no model
output reaches data except through a pinned, tested rule or the inferred columns".

For the owner:

1. **`tests/test_data_contract.py`** is protected by AGENTS rule 4. It asserts files on local disk,
   the silver schema, and that every committed source is redistributable, none of which survive the
   move to the Hub. Proposed: freeze it as the contract of the last git-held edition and add the
   edition contract of section 13 beside it; retire the old test at M5 with the owner's sign-off.
2. **Scope of "full"**: the `context` family (tenements, drilling, samples) registered and counted
   now, landed on request. Say otherwise and it lands with the rest.
3. **Non-commercial or share-alike data** stays restricted by default.
4. **Hugging Face plan**: the private viewer needs PRO; nothing here requires it.

## 18. Milestones

One build session at a time. Each ends with something usable and the matrix updated.

| | What | Who | Accepted when |
|---|---|---|---|
| M1 | this document; D81 to D85; the first matrix | lead | the owner has read it |
| M2 | acquire, evidence, stage, profile with relationship discovery, on the Hub; the record ledger; the generated contract (1 to 5, 9, 10) and matrix; the 15 current sources re-expressed as products | Sonnet medium; lead reviews | every table of the Queensland, NSW and GA products is landed and staged with counts equal to the publishers'; a second run fetches nothing; no data byte added to git |
| M3 | the canonical model, registry, crosswalk format, mapping engine and views; Queensland end to end, including its database | Opus high designs the registry and Queensland mappings; Sonnet medium builds | today's gold sites reproduced value for value from the new model; Queensland workings, production, resources and references in views; the Albion faults gone and held by reference records; contracts 6 to 8 and 11 green |
| M4 | the mapping compiler; every other Australian product landed and mapped | Sonnet medium builds the compiler; Opus high reviews its output per publisher | every table `done` or `partial` with a reason; per-state coverage (depth, tonnage, production, workings, commodities) reported before and after |
| M5 | the switch to the Hub as the only store; editions by lockfile; explorer and site pages rebuilt | Sonnet medium | a scheduled sync publishes a tagged edition unattended; production rebuilt from it |
| M6 | cards, Markdown twins, the tool server; document indexes | Opus high designs the card; Sonnet medium builds | every entity has a card; an agent can go from a site to its reports and back using the tools alone |
| M7 | a first non-Australian product (MINFILE or MRDS) | Sonnet medium | landed, mapped and published with catalogue, mapping and vocabulary changes only: no schema or code change. This is the test of principle 3 |
| later | text inference with calibration; enrichment queue; document files by tier | | per SPEC-UOD 7 |
