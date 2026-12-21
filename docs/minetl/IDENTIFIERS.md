# minetl: identifiers and permalinks

**Status:** design, 2026-12-21 (D158). Part of [ARCHITECTURE.md](ARCHITECTURE.md). One scheme names
everything minetl publishes; a permalink, a Hub path and a store address are each derived from the
name by a rule, never minted separately.

## 1. The form

```
urn:minetl:<kind>:<id>[@<edition>]
```

- `<kind>` is a singular noun from the table below.
- `<id>` is hierarchical: lower-case segments of `[a-z0-9-]`, joined by `/`, most general first.
  A segment is never empty and never starts or ends with `-`. Ids are ASCII in every country: a
  segment taken from a publisher's text (a Czech or French name) is folded first (Unicode NFKD,
  combining marks removed, lower case), so `Důlní díla` gives `dulni-dila`. The original text is
  kept in the data, never in the id.
- **One exception to the grammar:** an edition id, `<yyyy-mm-dd>.<n>`, contains one `.`. It may
  appear as the id of an `edition`, as the last segment of a `run` id, and after `@`. Nowhere else
  is `.` allowed, and `:` never appears inside an id.
- `@<edition>` pins a version. Without it the name means "the current one". With it the thing named
  is immutable.

| Kind | Id | Example |
|---|---|---|
| `dataset` | the repository's noun; `registry` for the front door | `urn:minetl:dataset:registry`, `urn:minetl:dataset:sources` |
| `source` | `<country>/<scope>/<dataset>` | `urn:minetl:source:au/qld/minocc`, `urn:minetl:source:us/usgs/usmin`, `urn:minetl:source:cz/cgs/dulni-dila` |
| `table` | `<dataset>/<path to the table>` | `urn:minetl:table:registry/sites`, `urn:minetl:table:sources/au/qld/minocc/harmonised` |
| `edition` | `<date>.<n>`, n from 1 within the day | `urn:minetl:edition:2026-12-21.1` |
| `facet` | `<group>/<facet id>` | `urn:minetl:facet:workings/workings-from-documents` |
| `document` | `<source path>/<native id>[/<file id>]`, lowercased, runs of other characters become `-` | `urn:minetl:document:au/qld/gsq-reports/cr015690`, `urn:minetl:document:au/qld/gsq-reports/cr015690/geo-doc1-cr015690` |
| `request` | the hash of kind, targets, params, handler version and input edition | `urn:minetl:request:422486e4be849e1e9678538556f1caa5` |
| `vocabulary` | its id | `urn:minetl:vocabulary:site-status` |
| `term` | `<vocabulary>/<code>` | `urn:minetl:term:site-status/abandoned` |
| `run` | `<job>/<edition>` for the run that published that edition; otherwise `<job>/<yyyy-mm-dd>t<hhmmss>z`, the UTC start time | `urn:minetl:run:ingest/2026-12-21.1`, `urn:minetl:run:ingest/2026-12-21t181700z` |
| `job` | its verb | `urn:minetl:job:ingest` |
| `site` | the site's identifier, lower case, without its prefix | `urn:minetl:site:av7mt7wmsc` |
| `original` | `sha256/<hex>` | `urn:minetl:original:sha256/9f2c…` |
| `report` | its slug | `urn:minetl:report:irvinebank` |
| `check` | `<family>/<check>` | `urn:minetl:check:admission/row-drop` |

Against the provisional form the lead gave: ratified, with three additions (`site`, `original`,
`report`) and one spelling rule (hyphens, never underscores, inside a URN, so `site_status` is
written `site-status`).

## 2. Machine ids and the path form

Existing machine ids are kept. They stay the value in data columns, catalogue file names and Hub
folders, because they are already in every row and every mapping.

| Kind | Machine id | URN id | `to_urn` | `from_urn` |
|---|---|---|---|---|
| source | `au_qld_minocc_db` | `au/qld/minocc-db` | the first two `_` become `/`; any later `_` becomes `-` | **by rule**: the first two `/` become `_`, every `-` becomes `_` |
| vocabulary | `site_status` | `site-status` | `_` becomes `-` | **by rule** |
| facet | `workings_from_documents`, group `workings` | `workings/workings-from-documents` | group, then `_` becomes `-` | **by rule** |
| site | `AMA-AV7MT7WMSC` | `av7mt7wmsc` | the fixed prefix `AMA-` dropped, lower case | **by rule**: upper case, prefix restored. Site identifiers keep their `AMA-` form; they are not re-minted |
| term | `ABANDONED`, `MINE_GROUP` | `abandoned`, `mine-group` | lower case, `_` becomes `-` | **by lookup** in the vocabulary's table, not by rule: codes are not all upper case, so case cannot be restored from the URN |
| dataset, table, edition, run, job, report, original | the URN id is the id | | identity | identity |

`to_urn` is a rule for every kind. `from_urn` is a rule for every kind except `term`, which is a
lookup. Tests in `minetl/core`: every id in the catalogue survives the round trip; no two codes of
one vocabulary give the same URN.

**What the catalogue may contain**, checked when it loads:

- A source machine id has at least three parts separated by `_` (`<country>_<scope>_<dataset>`). An
  id with fewer is rejected. `<country>` is the publisher's ISO 3166-1 alpha-2 code, lower case
  (`xx` for a multinational publisher). `<scope>` is the ISO 3166-2 subdivision suffix for a
  subnational publisher (`au_qld_…`, `us_co_…`); for a national publisher it is the agency's short
  name (`us_usgs_…`, `cz_cgs_…`), because several national agencies of one country publish; the
  Australian national ids keep `nat`. A source's country is its publisher's, not its rows': each
  row carries its own `country` and `admin1` (USGS MRDS has rows in 167 countries).
- A machine id of a kind mapped by rule (source, vocabulary, facet) contains no `-`. One that does is
  rejected, because the reverse rule could not tell it from `_`.
- Machine ids are otherwise unchanged: nothing is migrated.

## 3. From a name to a place

URNs are canonical. A page URL is a **flat slug**: one keyword segment after the product,
`drksci.com/dossier/minetl/<slug>` (owner, 2026-12-22, for every dossier: "URLs after the dossier
should be flat, SEO'd slugs, e.g. https://drksci.com/dossier/minetl/australia-qld-minocc"; D164).

| URN | Page | On the Hub |
|---|---|---|
| `urn:minetl:dataset:registry` | `/dossier/minetl/dataset-minetl` | `datasets/drksci/minetl` |
| `urn:minetl:dataset:sources` | `/dossier/minetl/dataset-minetl-sources` | `datasets/drksci/minetl-sources` |
| `urn:minetl:source:au/qld/minocc` | `/dossier/minetl/australia-qld-minocc` | rows where `source_id = 'au_qld_minocc'` |
| `urn:minetl:table:registry/sites` | `/dossier/minetl/table-registry-sites` | `hf://datasets/drksci/minetl/registry/sites/` |
| `urn:minetl:table:sources/au/qld/minocc/harmonised` | `/dossier/minetl/table-australia-qld-minocc-harmonised` | `hf://datasets/drksci/minetl-sources/harmonised/au_qld_minocc/` |
| `urn:minetl:vocabulary:site-status` | `/dossier/minetl/ontology-site-status` | the vocabulary table |
| `urn:minetl:term:site-status/abandoned` | `/dossier/minetl/ontology-site-status-abandoned` | a row of the vocabulary table |
| `urn:minetl:edition:2026-12-21.1` | `/dossier/minetl/edition-2026-12-21-1` | `editions/2026-12-21.1.json`; the tag of the same name |
| `urn:minetl:site:av7mt7wmsc` | `/dossier/minetl/site-av7mt7wmsc` | the row of `registry/sites` with that id |
| `urn:minetl:original:sha256/9f2c…` | no page; the resolver answers with the stored object's address | `buckets/drksci/minetl/originals/<product>/9f2c….<ext>` |

**The slug rule.**

1. **One function mints every slug** from a URN (`slug(urn)`), and the page, the cards, the sitemap
   and every link call it. No slug is written by hand or stored in a second place.
2. **Forms by kind.** A source is `<country>-<scope>-<dataset>`, with the country as its English
   short name and no kind word, because sources are what people search for. Every other kind leads
   with its kind word: `dataset-<repo>`, `table-<name>`, `ontology-<vocabulary>`,
   `ontology-<vocabulary>-<term>`, `edition-<id>`, `site-<id>`, `facet-<name>`, `check-<name>`.
   Lower case, `[a-z0-9-]`, `/`, `_` and `.` written as `-`.
3. **Unique across kinds.** The catalogue test builds every slug and fails on a collision, on a
   source slug that begins with a kind word, and on a slug equal to a reserved word of the page.
4. **Stable.** A slug changes only if its URN does, and a URN never changes meaning (section 5).
5. **The resolver** `/dossier/minetl/urn/<urn>` answers 301 to the slug. It stays because URNs are
   the canonical names that data, manifests and other products hold; it is the one path under the
   product that is not a flat slug, along with the data service's `/data/v1/…` (DELIVERY.md), which
   serves files and not pages.
6. **Living surfaces only** (owner, 2026-12-22: "do not maintain any old mappings / tech debt").
   The hierarchical paths this section described before (`/sources/au/qld/minocc`,
   `/tables/registry/sites`) are not served and not redirected. There is no table of former URLs.
7. **Editions.** A page shows the current edition and says which. A reference to a thing at an
   edition is the versioned URN (`…@2026-12-21.1`), resolved by `/urn/`; there are no versioned
   page URLs.

The Hub folder order stays `<layer>/<source_id>` (D113); the difference from the table URN's order
is the resolver's to hide.

The Store port takes URNs. There is no second scheme for locations: a location is what the rule
above gives for a `table` or `original` URN.

## 4. In the data

- Tables that list named things carry a `urn` column: `status/sources`, the table catalogue, facets,
  vocabularies and terms, editions, runs.
- Tables of entities do not: a site's URN is derivable from its id, and what is derivable from one
  field is not stored (D148's rule). Provenance columns keep `source_id`.
- Edition manifests and card data use URNs for every reference.
- Linked data: minetl's own JSON-LD in the manifest gives each dataset and table its URN as `@id`
  and its Hub URL as `sameAs`. The Croissant file the Hub generates is not ours to edit and is left
  as it is [U: its `@id` values were not read].

## 5. Minting, stability, deprecation

1. **Minting.** A URN exists when its thing first appears in a published edition. The catalogue is
   where ids are chosen; a test rejects an id outside the grammar or colliding after `to_urn`.
2. **Stability.** A URN is never reused and never changes meaning. A rename keeps the old URN in
   `ids/urn_aliases`, so `/urn/<old urn>` resolves to the thing's present page. No former page URL
   is kept or redirected.
3. **Deprecation.** A thing to be removed is marked deprecated on its card for at least one edition,
   with what replaces it. After removal its page is gone (404); its versioned URNs still
   resolve to the data, since editions are immutable.
4. **Editions** are `<date>.<n>` in UTC, assigned when the pointer moves. A `held` edition has an id
   and a page, and is never "current".

`urn:minetl` is a private namespace, not registered with IANA; the form follows RFC 8141's syntax
so that ordinary URN parsers accept it.
