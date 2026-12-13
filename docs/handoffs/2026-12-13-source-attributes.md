# Handoff: Track A, site attributes audit and design (A1.8)

Written 2026-12-13 at the end of a short design session (DECISIONS D72), started by the lead on the
owner's request: the explorer says "No depth, tonnage or size in the sources yet"; ingest every
attribute each source publishes, consistently with the ontology, and page every service to the end.
Docs, a script and its test only: nothing under `src/ama/`, `catalog/`, `data/` or `site/` changed, and no
existing test was edited.

## What was done
- **`scripts/source_attributes.py`** (standard library plus duckdb, yaml and `ama.config`): for every
  catalogued source it lists every field from the service's own description (ArcGIS layer JSON, WFS
  DescribeFeatureType, or one GeoJSON feature where an EarthResourceML schema is imported; the CSV
  header of a download) and from the committed bronze (type, coverage, distinct count, numeric range,
  -999 and 0 counts), and marks each field mapped / proposed / bronze only / not fetched. It applies the
  proposed attribute rules to bronze and reports coverage per attribute and source. Offline by default;
  `--refresh` re-reads the services (one request at a time, 1 s apart, honest User-Agent, TLS through
  `config.tls_context`, refusals recorded as in progress); `--check` reports staleness.
- **`docs/SOURCE-ATTRIBUTES.md`** and **`docs/source-attributes.json`** (generated): 12 sources, 329
  fields: 88 mapped, 25 proposed, 216 bronze only, 0 not fetched. Every service's own count equals the
  committed bronze rows (SA 8,865 includes the 24 exact duplicates silver collapses).
- **`docs/SPEC-ATTRIBUTES.md`**: what is published and not fetched (section 2, from seven
  per-publisher surveys by Sonnet sub-agents at medium effort, about 520 plain requests, nothing past a
  challenge), the design (section 3), the build plan with acceptance numbers (section 4), open
  questions and the proposed DECISIONS row (sections 5 and 6).
- **`docs/attributes-proposed/`**: the `attribute` vocabulary (21 terms), the `attributes:` block for 8
  site sources, and `related.yaml` (every related table found, with endpoint, rows, key, paging, licence,
  state and step).
- **`tests/test_source_attributes.py`**: 19 tests (parser templates, ops, every proposed line names a
  vocabulary term and a manifest field, the offline audit covers every source and bronze field).
- **ROADMAP**: the A1.8 row is extended and an A1.8 step table with coverage per step is added.

## Numbers that matter to the owner
- Data already committed gives a depth for **13,125 gold sites**: Queensland 10,340 (parsed from
  `work_extent`; 1,517 at 30 m or more, 1,471 of them abandoned mines) and Victoria 2,785. Length 10,939;
  Victorian production 3,991 sites; references 29,742; publisher page links 56,887 (WA, TAS).
- Not fetched today, all reachable with plain requests: NSW MetIndEx derivative (depth 2,765, size class
  13,802, production text 3,627, joined on the MineView id, 13,802 of 13,811); WA MINEDEX CSV extract
  (production on 11,998 sites, resources on 5,034, owners); GA resources (2,600 deposits) and production
  (331); SA resources (261) and project operators (107); TAS resource strings (790) and report titles;
  NT full MODAT (production, resources, citations, open-cut dimensions; needs an Access reader).
- In progress (D65): the Queensland MINOCC database zip (a firewall challenge from the cloud; next a
  runner, then the GSQ email); SA's MINDEP detail page parameter; GSV reference titles (the page's API
  carries an embedded credential, which was not used).

## Decisions and judgement calls (for the lead; SPEC-ATTRIBUTES section 0)
- A separate long-form fact layer plus eleven gold headline columns, with its own contract, after D75.
- Related tables as a new entity `record` keyed by `site_ref` to the parent site's `site_uid`.
- Existing silver columns are not refilled (`has_production`, `discovery_year`, `description`).
- GA MineView `startDate`/`endDate` are not opening or closure years (the dates are recent and sit on
  feasibility projects); left in bronze.
- NT `DEPTH`/`LENGTH`/`WIDTH` are orebody dimensions (MODAT documentation), mapped to OREBODY_* terms.
- Licence leads, not acted on: SA's SARIG catalogue licence field says CC-BY-4.0 for the layer and the
  service (D5 could move to confirmed); Tasmania's service iteminfo says CC BY 3.0 AU.

## Open items
1. An Access reader for NT MODAT (mdbtools, a Python dependency, or a CSV from NTGS).
2. Units of NSW depth/length/width (SEED data-quality report), read at the start of A1.8e.
3. Queensland AbandonedMines licence: A1.3 read CC BY 4.0 on the service metadata page; this survey saw
   only a copyright line on the layer JSON. A1.3b re-reads it.
4. WABMINES `SITE_CODE` does not match MINEDEX `site_code` (disjoint sets), so SOURCES.md's "keyed to
   SITE_CODE" is wrong; A1.3 already links by position. SOURCES.md is Track A's to correct.
5. A QLD bronze field (`contact`) holds one constant address on every row; it is a published service
   contact, not a person's, but flagged here.

## Next step
A1.8a can start now (new files only) once A1.4 B1 has merged. A1.8b starts after A1.3 (#42) merges and
may run beside A1.4 B2 (section 4 explains the collision rule). Read first: this file, SPEC-ATTRIBUTES
sections 3 and 4, SOURCE-ATTRIBUTES for the source being built, `docs/handoffs/2026-12-13-a1-3-features.md`
(the D75 layer pattern to copy), and SPEC-ONTOLOGY section 10 (the tolerance rule reused here).
