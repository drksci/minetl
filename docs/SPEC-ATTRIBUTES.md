# Site attributes: depth, extent, production, resources, dates, operators, references (roadmap A1.8)

**Status:** design, proposed (2026-12-13). Nothing here is built. The DECISIONS entry is proposed in
section 6 and numbered by the lead. Every number was measured on the committed data at `3e5e59c`
(12 site sources, 136,563 gold sites) by [`scripts/source_attributes.py`](../scripts/source_attributes.py),
or read from the publishers' services on 2026-12-13 by plain requests (one survey per publisher).
The generated audit of every published field is [SOURCE-ATTRIBUTES.md](SOURCE-ATTRIBUTES.md).

**Why.** The live explorer says "No depth, tonnage or size in the sources yet." That is not true of
the sources: the committed bronze already holds 10,340 Queensland depths (parsed from `work_extent`),
2,785 Victorian depths, 3,991 Victorian production figures and 56,887 publisher detail links; and the
same publishers publish production, resources, operators and references in tables AMA does not
fetch. The owner asked for every attribute a source publishes to be captured, mapped consistently
with the ontology, and every service paged to the end.

**Builds on, does not replace:**

- [SPEC-ONTOLOGY.md](SPEC-ONTOLOGY.md) (A1.4): site kind, commodity, size class, era and working type
  are settled there (sections 3 to 6A) and are not redone. Its section 6A.3 is the depth map this design
  turns into columns; its J17 (record dates are not mining dates), J20 (NT dimensions) and J21 (depth
  and extent in A1.8) hold.
- [SPEC.md](SPEC.md) section 9 and DECISIONS D75 (A1.3, PR #42): the feature entity as a separate layer
  with its own contract. Attributes follow the same pattern: a separate layer, never inside the site
  schema that `tests/test_data_contract.py` fixes.
- [SPEC-INTEREST.md](SPEC-INTEREST.md) section 0 (D74): the `workings` scale reads depth and openings,
  `prospect` reads size, production and resources, `notable` reads production, era and references.
  This design delivers those inputs; scoring stays with A2.
- ROADMAP A1.8 (scale inputs) and the release cadence (fetch to the end; compare the service's count).

Proposed files, read by no code or test until a build step copies them into `catalog/`:

| File | What |
|---|---|
| [`attributes-proposed/ontology/attribute.yaml`](attributes-proposed/ontology/attribute.yaml) | new vocabulary `attribute` version 1: 21 terms, each with kind, canonical unit and the gold column it feeds |
| [`attributes-proposed/mappings/<source>.yaml`](attributes-proposed/mappings/) | the `attributes:` block for the 8 site sources with attributes in bronze |
| [`attributes-proposed/related.yaml`](attributes-proposed/related.yaml) | every related table and layer found (section 2), with endpoint, rows, key, licence, state, step |
| [`../scripts/source_attributes.py`](../scripts/source_attributes.py) | the audit, and the reference implementation of the rules (ops, `dimensions_v1`, units) |

## 0. Judgement calls for the lead to confirm

| # | Call | Rows affected |
|---|---|---|
| J1 | **Attributes are a separate long-form layer** (`data/silver_attributes/`, `data/gold/attributes/`), one row per fact with provenance, plus eleven headline columns appended to gold sites. Not wide silver columns: a site has many production periods, resources and references, and `tests/test_data_contract.py` fixes the silver schema | all |
| J2 | **Related tables are a new entity, `record`**: a catalogue entry with `entity: record` and `site_ref: {source, field}` whose rows become attribute facts keyed to the parent site's `site_uid`. They never create, move or retire a site (as D75 for features) | section 2 |
| J3 | **Existing silver columns are not refilled.** `has_production`, `has_resource`, `discovery_year` and `description` keep exactly their current sources (only SA sets the first three). New evidence goes to facts; gold `production_recorded` is the union of the old column and the new facts | 0 changed |
| J4 | **GA `startDate`/`endDate` are not opening and closure years.** 591 of 675 operating mines and every feasibility project carry a `startDate`; 754 of 1,069 values are 2010 or later; only 42 of 1,283 historic mines have one. Left in bronze until GA's definition is read | 1,069 / 181 |
| J5 | **Queensland `work_extent` numbers are metres when no unit is written** (5,554 of the depths have no unit; the rest say M). L, W and D abbreviate LONG, WIDE and DEEP. `>` gives a lower bound (`qualifier: at_least`), `~` an approximate value, `a-b` a range. Values above 2,500 m depth, 20 km length or 5 km width are dropped and counted | 10,340 depths |
| J6 | **Victorian `depth` and `minedleng` are metres** (converted feet such as 30.5, 61.0, 91.4; no publisher definition found). -999 and 0 are "not recorded" | 2,785 / 824 |
| J7 | **Victorian production comes from `prod`/`prod_units`/`prod_comm`** (parallel lists, ounces are troy). `gold_p_gms` is the same gold figure in grams (15 oz = 466 g) and is not mapped twice. `gold_ore_t` is ORE production of gold. `ore`/`ore_units` stay in bronze: units S and C are undefined | 3,991 sites |
| J8 | **NT `DEPTH`, `LENGTH`, `WIDTH` are orebody dimensions** (MODAT documentation, NTGS Record 1999-002 p. 11; 2023 column name `VerticalExtent`): terms OREBODY_DEPTH, OREBODY_LENGTH, OREBODY_WIDTH, which never feed `depth_m` | 752 / 1,503 / 1,436 |
| J9 | **Gold `depth_m` is the maximum** recorded working depth over a site's members (and, from A1.8i, its features linked by the source's own reference, not by `nearest`). Maximum because the question is "how deep do the workings go"; the fact that supplied it is marked | 13,125 sites at A1.8c |
| J10 | **Quantities are normalised to one unit per term** (m, t, g/t or %, year) and the raw value is always kept; troy ounces convert to tonnes. A unit not in the table stays raw and the fact gets no `value_num` | all numbers |
| J11 | **Personal names are not published.** Operator facts carry organisations; a row whose operator is recorded as an individual (WA `EntityType` Individual 950 of 8,541 owners) keeps the name in bronze only. Tenement layers with owner addresses are out of scope | WA 950 |
| J12 | **Free text is parsed by versioned rules first** (`dimensions_v1`, `contains_v1`, later `production_text_v1`); everything a rule does not read stays verbatim in the fact's `raw` or a `*_NOTE` fact, and is the input to a later filtered inference pass (D53), not to this design | section 3.8 |
| J13 | **SA's licence can move from inferred to confirmed**: the SARIG catalogue's licence field says CC-BY-4.0 for the layer (mesac743) and the web service (mesac194). Tasmania's Mineral_Occurrences service iteminfo says "Creative Commons Attribution 3.0 Australia Licence". Both are catalogue edits for the lead or Track A, not done here | D5; TAS entry |

## 1. Scope, and what must not change

Adds attribute facts (silver and gold), eleven gold headline columns, `data/gold/attributes.json`, and
record sources for related tables. Nothing else changes:

- Existing silver and gold columns, `ama_id`s, `site_members` and the resolver are untouched. Nothing
  here is read by matching, clustering or ids.
- Existing mapping lines are not edited. A mapping gains a new top-level `attributes:` block (like A1.4's
  `harmonise:`), with its own `mapping_version`.
- `tests/test_data_contract.py` is not edited, and the design needs no edit to it: it checks `fields` and
  `constants` targets (the `attributes:` block is neither), `config.sources()` (record sources are a
  different entity, as features are under D75) and the gold schema against `schema.GOLD_SITES` (updated
  in the same pull request as the data, as A1.4 B3 does). The attribute layer has its own parallel
  contract, `tests/test_attribute_contract.py` (section 3.10), as the feature layer has
  `tests/test_feature_contract.py`.
- Not in scope: interest scoring (A2), site kind and the other A1.4 vocabularies, the features layer's
  own columns (A1.3, A1.3b), any change in `site/` (Track B reads the new columns and `attributes.json`
  under the additive contract).

## 2. What is published and not fetched

Seven publisher surveys, one sub-agent each (Sonnet, medium effort), about 520 plain requests in all, no
challenge or login passed. Every row with its endpoint, row count, key, paging, licence and state is in
[`related.yaml`](attributes-proposed/related.yaml) and rendered at the end of SOURCE-ATTRIBUTES.md.
Conclusions by publisher:

| Publisher | Best table | Joins by | What it adds (sites) | Licence | State | Step |
|---|---|---|---|---|---|---|
| NSW | `mineral-occurrence:mineral_occurrence_deposit_class` on `public-gs.geoscience.nsw.gov.au` (MetIndEx derivative, 30,898 rows) | `occurrence_id` = MineView id: 13,802 of 13,811 | depth 2,765, length 2,908, width 2,780, workings text 4,031, size class 13,802, production text 3,627, resources text 609, operation 399, references 9,698 | CC BY (data.nsw.gov.au, confirmed) | reachable | A1.8e |
| WA | MINEDEX CSV extract (DASC file 3981, 20.5 MB, nine tables) | `SiteCode` = `site_code` (all 48,589) | production 11,998 sites (27,606 rows, 1851 to 2002); resources 5,034 sites (74,644 rows); owners through 4,862 projects; tenement dates; 115,335 notes (5,558 sites mention depth or a shaft) | CC BY 4.0 (catalogue and licence PDF in the zip) | reachable | A1.8f |
| GA | `ama:ReservesAndResources` 19,849; `ama:MineralDepositsSizes` 3,994; `er:MiningActivity` 520; `ama:MineralDepositTemporalControls` 989 | `ENO` (deposits) / URI last segment | resources 2,600 deposits; size and tonnage 1,796; production 331; endowment and citations 680 | CC BY 4.0 (service, confirmed) | reachable, one request each | A1.8g |
| SA | 10 `*_contained_resource` and 7 `*_contained_reserve` layers (355 rows); `south_australia_mining_projects` (110 rows) | `mineral_deposit_no` | resources 261 deposits, reserves 26; operator 107, mining start date | CC-BY-4.0 (SARIG catalogue field) | reachable | A1.8h |
| NT | MODAT full database (GEMIS DIP003, 14.6 MB, Access `.accdb`) | `Deposit_Id` = `MODAT_ID`: 3,377 | production 1,160 periods; resources 972; reserves 215; citations 6,071 on 2,389 deposits; open-cut length, width, depth about 670; workings text 534 | CC BY 4.0 | reachable; needs an Access reader (open question 1) | A1.8j |
| TAS | `MRT_AGSON` layer 1 (ERL commodity resources, 9,997); `Map_Indexes` layer 22 (12,959 report records) | `MINE_URI` end = `DEPOSIT_ID`; `REPORT_NO` = reference token | resources 790 and reserves 164 as text; titles for 2,051 of 3,412 reference ids | CC BY 3.0 AU (iteminfo) | reachable | A1.8j |
| QLD | MINOCC database zip (ds000004, 44.6 MB) | `site_no` (stated) | production and resources for the QMIN major-mine group (696 sites) | CC BY | **in progress**: web-application-firewall challenge (HTTP 202) from the cloud; next a runner, then the GSQ email (D65) | A1.8k |
| QLD | AbandonedMines openings (layer 45) and eight more feature layers | `minocc_id` = `site_no`: 8,038 openings | opening types and remediation for about 1,500 sites; no depth anywhere | CC BY 4.0 (service metadata, A1.3) | in progress for geometry (A1.3) | A1.3b |
| VIC | `former_mining_features_crown` (258,524 polygons) | `fdsetkeyv` = `siteid` for 10,225 rows | LiDAR feature type and depth on 224,185 unlinked rows; the MINSITE-copied depth is a constant 5 (unusable) | CC BY | reachable | A1.3b |

Looked for and not there: any depth field on QLD's AbandonedMines layers; production or resource
tables in either Queensland MapServer (no related tables, no relationships); tonnage in NSW's or GA's
`erl:CommodityResourceView` (commodity rank only); a Victorian production-by-goldfield dataset; a SA
production table (statistics are PDFs); a NSW Legacy Mines layer; opening or closure dates in any NSW,
Tasmanian or Victorian site layer; a key from WABMINES to MINEDEX (`SITE_CODE` sets are disjoint).

Paging. Every ingested service was re-counted on 2026-12-13 and its own count equals the committed
bronze rows (SA's 8,865 includes the 24 exact duplicates bronze keeps and silver collapses). Every new
table above pages with the service's own mechanism (ArcGIS `resultOffset`, WFS `startIndex`) or is one
download; the A1.3 completeness check (`fetched_rows` against `reported_rows`) applies to every record
source unchanged.

## 3. Design

### 3.1 Two kinds of input, one layer

1. **Attributes on the site row** (already in bronze): declared in the site source's mapping, under
   `attributes:`. The pipeline writes them for the same bucket as the site's silver, to
   `data/silver_attributes/<source>/bucket-NN.parquet`.
2. **Related tables** (not fetched today): a catalogue entry with `entity: record` and
   `site_ref: {source: <site source id>, field: <field holding that source's native id>, op: <optional, e.g. last_segment>}`.
   Fetched, bronzed and checked for completeness like any source; its mapping has only an `attributes:`
   block; its facts land in `data/silver_attributes/<record source>/` keyed to
   `site_uid = <site source>:<native id>`. `config.record_sources()` is added beside
   `feature_sources()` (D75); `all_sources()` covers it, `sources()` does not.

Both produce the same rows (section 3.4). Gold joins them to sites through `site_members.site_uid`:
an exact join, no spatial step.

### 3.2 The `attributes:` block

```yaml
attributes:
  mapping_version: 1              # its own version; bumping it rebuilds only this source's attribute buckets
  facts:                          # each line yields zero or more facts per bronze row
    - {attribute: DEPTH, from: depth, op: number, null_values: [-999, 0], min_valid: 0.1,
       unit: m, qualifier: SITE_DEEPEST, basis: FIELD, confidence: 0.8, pinned: false}
```

| Key | Meaning |
|---|---|
| `attribute` | a term of the `attribute` vocabulary (tested) |
| `from` | the bronze field (a list means first non-null, as in `fields`) |
| `op` | `number`, `flag`, `year`, `text`, `split`, `aligned`, `parse` (below) |
| `unit` | the unit of the source value; normalised to the term's canonical unit (3.3) |
| `factor` | explicit multiplier when `unit` cannot say it |
| `null_values`, `min_valid`, `max_valid` | values read as absent; values outside the bounds are dropped and counted |
| `qualifier`, `commodity` | constants for every fact of the line (`commodity` is a `commodity` term) |
| `unit_from`, `commodity_from`, `period_from_field`, `period_to_field`, `grade_from`, `grade_unit_from` | per-row values from other fields (record tables) |
| `basis` | FIELD (a typed field), PARSED (a rule over text), RELATED (a record source) |
| `rule` | for `op: parse`: a rule id with a version (`dimensions_v1`, `contains_v1`) |
| `confidence`, `pinned` | as for `fields` (SPEC 6.2): author's evidence, human approval |
| `step` | proposal only: the build step that copies the line; dropped when copied |

Ops (each gets a unit test; the reference is `scripts/source_attributes.py::apply_line`):

- `number`: float of the value times the unit factor; `null_values` and bounds as above.
- `flag`: one fact with `value_num = 1` when the value is in `true_values` (default `[Y]`).
- `year`: an integer year from a number, `iso_date` (`YYYY-MM-DD`) or `epoch_ms`; kept only in 1800 to
  2030.
- `text`: one fact with `value_text` trimmed.
- `split`: one fact per distinct non-empty item, `sep` given.
- `aligned`: parallel `sep`-lists in `from`, `unit_from`, `commodity_from` (Victorian production); a
  unit missing from `unit_map` gives no fact.
- `parse`: a named rule. `dimensions_v1` returns length, width, depth or height (`select`) with
  `value_min`/`value_max`/`qualifier` (J5). `contains_v1` emits `term` when `pattern` matches.

Record sources use the same ops; their extra per-row keys carry period, grade and commodity.

### 3.3 Units and normalisation

| Term kind | Canonical unit | Accepted source units and factor |
|---|---|---|
| length (DEPTH, LENGTH, WIDTH, OREBODY_*) | m | m 1; km 1,000; ft 0.3048 |
| mass (PRODUCTION, RESOURCE, RESERVE) | t | t 1; kt 1e3; Mt 1e6; kg 1e-3; g 1e-6; troy oz 3.11034768e-5; lb 4.5359237e-4 |
| volume | m3 | m3 1 (kept as m3, never converted to tonnes) |
| grade (`grade` beside a quantity) | g/t for precious metals and gems, % otherwise | g/t 1; ppm 1 (to g/t); % 1; kg/t 1,000 (to g/t); oz/t kept raw (troy per short or long ton is ambiguous) |
| year | year | integer |
| size class | class | 1 to 5, the A1.4 ladder |

Commodity names in record tables map through A1.4's `commodity` vocabulary (names and aliases), as
`harmonise.commodity` does; an unmapped name gives `commodity: null` and is reported, never forced.
`raw` always holds the source value verbatim, and `unit_raw` the source unit.

### 3.4 Silver: `schema.SILVER_ATTRIBUTES`

One row per fact, sorted by (`site_uid`, `attribute`, `fact_uid`):

| Column | Type | Meaning |
|---|---|---|
| `fact_uid` | string | 16 hex of sha256 over (`source_id`, `record_id` or `site_uid`, `attribute`, `field`, ordinal) |
| `site_uid` | string | `<site source>:<native id>` the fact describes |
| `source_id` | string | the source the fact came from (the site source, or a record source) |
| `record_id` | string | the record source's own row id; null for site-row facts |
| `attribute` | string | `attribute` term |
| `qualifier` | string | e.g. ORE, METAL, PRODUCT; MEASURED, INDICATED, INFERRED, TOTAL; OPERATOR, OWNER; at_least, range, approx |
| `commodity` | string | `commodity` term, or null |
| `value_num` | double | in the canonical unit |
| `value_min`, `value_max` | double | a range or a lower bound |
| `unit` | string | canonical unit |
| `grade`, `grade_unit` | double, string | beside a resource, reserve or production quantity |
| `value_text` | string | text-valued terms (operator, reference, URL, remediation term, notes) |
| `url` | string | a link the publisher gives or one built from a documented pattern |
| `period_from`, `period_to` | int32 | years the fact covers; null for an undated total |
| `basis` | string | FIELD, PARSED, RELATED |
| `raw`, `unit_raw` | string | the source value and unit, verbatim |
| `field` | string | bronze field(s) read |
| `rule` | string | parse rule id and version, or null |
| `mapping_version` | int32 | the `attributes.mapping_version` |
| `confidence` | double | from the mapping line |
| `licence` | string | from the catalogue (of the fact's own source) |
| `row_hash` | string | as for sites |

### 3.5 Survivorship at gold

`data/gold/attributes/<country>/<admin1>.parquet` (`schema.GOLD_ATTRIBUTES`): every silver attribute row
of every member of every gold site, plus `ama_id`, `is_anchor` (the fact's site row is the anchor), and
`headline` (the gold column this fact supplied, or null). Listed in `index.json["attributes"]` as
`{country, admin1, path, rows}`, as features are.

`schema.GOLD_SITES` gains eleven columns, appended after the A1.4 columns. Members are ordered by
(`priority`, `site_uid`) as for every gold column:

| Column | Type | Survivorship |
|---|---|---|
| `depth_m` | double | maximum `value_num` of DEPTH facts over all members (a lower bound counts as its value); from A1.8i also over features linked by `ref`; ties to member order |
| `depth_basis` | string | the supplying fact's basis (FIELD, PARSED, RELATED, FEATURE) |
| `length_m` | double | maximum LENGTH |
| `production_recorded` | bool | any PRODUCTION or PRODUCTION_RECORDED fact, or gold `has_production` true |
| `production_t` | double | from the first member with ORE production: the maximum undated total if it has one, else the sum of its dated ORE facts |
| `resource_recorded` | bool | any RESOURCE, RESERVE or RESOURCE_RECORDED fact, or gold `has_resource` true |
| `resource_t` | double | from the first member with RESOURCE facts: at its latest estimate year, per commodity the TOTAL (or the sum of MEASURED, INDICATED, INFERRED), then the maximum over commodities (tonnage repeats per commodity in WA and SA) |
| `year_opened` | int32 | minimum of YEAR_OPENED facts and of dated production `period_from` |
| `year_closed` | int32 | maximum of YEAR_CLOSED facts only (a last production year is not a closure) |
| `operator` | string | from the first member with OPERATOR facts: the latest period, OPERATOR before OWNER, then text order |
| `detail_url` | string | the anchor's DETAIL_URL, else the first member's |
| `reference_count` | int32 | distinct (`source_id`, `value_text`) REFERENCE facts over all members |

`size_class` (A1.4) keeps its rule; a later one-line change lets a SIZE_CLASS fact fill it only where
no member's silver `size_class` is set (A1.8e, with the lead's sign-off, since it changes B3's column for
NSW sites from null to a value).

### 3.6 Provenance and the licence gate

- Every fact carries `source_id`, `field`, `rule`, `mapping_version`, `confidence` and `licence`; gold
  keeps them and marks the headline fact, so the card can say "depth 45.7 m (Victoria MINSITE `depth`,
  mapping v1)".
- A record source has its own catalogue licence fields and passes the same gate as any source: no
  facts are committed for a source with `redistribute: false`, and gold attributes never include them.
- SA facts follow D5 while its evidence is `inferred` (and J13). If SA is ever set to
  `redistribute: false`, `data/silver_attributes/au_sa_mindep` and every SA record source go too.
- Personal names stay out of silver (J11), as A1.3 kept WA `ORIGINATOR` out.

### 3.7 `data/gold/attributes.json`

Written by `ama.gold`, listed in `index.json` as `"attributes_summary"`, deterministic (sorted keys, no
timestamps), under 100 KB:

```json
{"schema": 1,
 "attributes": {"DEPTH": {"label": "Depth of workings", "unit": "m", "gold_column": "depth_m", "sites": 13125,
                          "by_source": {"au_qld_minocc": {"sites": 10340, "facts": 10340, "fields": ["work_extent"]},
                                        "au_vic_minsite": {"sites": 2785, "facts": 2785, "fields": ["depth"]}},
                          "quantiles": {"p50": 7.0, "p90": 61.0, "max": 2015.0},
                          "bands": {"lt10": 6150, "10to30": 3553, "ge30": 3422}}},
 "sources": {"au_qld_minocc": {"mapping_version": 1, "rows": 21380, "facts": 29851, "dropped_out_of_bounds": 3}}}
```

(The depth bands in the example are measured: QLD 5,949 / 2,874 / 1,517 plus VIC 201 / 679 / 1,905. The quantiles and the `sources` figures are illustrative; the acceptance numbers are in section 4.) Track B builds the
explorer note and facets from it ("Depth recorded for 13,125 sites: Queensland 10,340, Victoria 2,785")
instead of a fixed sentence.

### 3.8 Free text: rules now, inference later

- Rules in this design: `dimensions_v1` (QLD `work_extent`), `contains_v1` (QLD backfill). Their counts are
  measured (section 4) and tested.
- Next rules, each a versioned function with its own acceptance counts: `production_text_v1` for NSW
  `production` and `resources` (":1.0023e+007t actual production for 40t Ag, 21.07t Au"), NT
  `PROD_COMME` and TAS `TOTALRESOURCES` ("9540000 t of ore, at 34.9 percent (%)"); a depth mention rule
  for WA `SiteNotes`, SA `site_comments`, TAS `DESCRIPTION` and QLD `work_extent_comments`.
- What no rule reads stays as `raw` or a `*_NOTE` fact. The later inference pass (D53, filtered first:
  only sites whose text names an underground working and has no parsed depth, about 1,400 TAS and 470
  SA rows by SPEC-ONTOLOGY 6A.3) is a separate design under A2 and never runs in the scheduled workflow
  (SPEC 13).

### 3.9 Code

- `src/ama/attributes.py`: the ops, `parse_dimensions`, the unit table, `attributes_table(source_id,
  records, mapping, source) -> pa.Table`, `survive(...)` helpers and `summary(...)` for `attributes.json`.
  Ported from `scripts/source_attributes.py`, which then imports it so one implementation remains.
- `schema.py`: `SILVER_ATTRIBUTES`, `GOLD_ATTRIBUTES`, eleven `GOLD_SITES` columns, the next free
  `SCHEMA_VERSION`.
- `pipeline.py`: for a site source with an `attributes:` block, a third `declare_file` to
  `silver_attributes`; for a record source, bronze and `silver_attributes` only. `PIPELINE_VERSION` next free.
- `config.py`: `record_sources()`; `silver_dir` knows the record layer.
- `gold.py`: `link_attributes` after sites and members are final (like `link_features`), then the
  headline survivorship and `attributes.json`.
- `checks.py` (DRIFT): a mapped field missing from the manifest schema; values dropped as out of bounds
  above 1% of a line's non-null values; a record source's keys that match no site row above its floor.

### 3.10 The parallel contract: `tests/test_attribute_contract.py`

- every attribute silver file has exactly `SILVER_ATTRIBUTES`; every gold attribute file `GOLD_ATTRIBUTES`;
- every `attribute` is a vocabulary term, every `unit` the term's canonical unit, every `commodity` a term
  or null, every `basis` and `qualifier` from its list;
- every `attributes:` line names a field in the source's manifest schema and a known op and rule;
- every site-row fact's `site_uid` exists in that source's silver; every record source matches at least
  its catalogue floor `min_site_ref_match` (for example 0.99 for NSW, which matches 13,802 of 13,811);
- facts recomputed from bronze with `attributes.apply` equal the committed silver (determinism);
- DEPTH within 0.1 to 2,500 m, LENGTH 0.1 to 20,000 m, years 1800 to 2030;
- gold headline columns equal the survivorship recomputed in DuckDB from gold attributes;
- `attributes.json` equals a fresh `summary` and `index.json` lists it;
- with the attribute layer removed, every site file's existing columns, `site_members.parquet`,
  `points/*.json` and `regions.json` are byte-identical (`test_attributes_change_no_site_file`, after
  D75's `test_features_change_no_site_file`).

## 4. Build plan

Each step is one Sonnet session at medium effort and one pull request, runs `uv run pytest -q` and
`uv run python -m ama.checks`, stages paths explicitly, re-fetches the sources it rebuilds (raw is not in
git; method in handoff `2026-12-13-a1-3-features.md`), and writes a handoff. **Acceptance numbers are
exact when the source's manifest is unchanged**; if upstream changed, each count must be within ±1% or
±20 rows of the table, whichever is larger, and `scripts/source_attributes.py` run on the new bronze
must agree exactly with the committed facts.

**Order** is by value to the owner's first use (Queensland explorable mines: depth and workings first),
then by file collisions. Steps that touch `schema.py`, `transform.py`, `pipeline.py` or `gold.py` are
serialised with A1.3 (#42), A1.4 B2 and B3, and A1.3b; steps that touch only mapping files, the catalogue
and their own data run in parallel.

| Lane | Queue (each waits for the one before it to merge) |
|---|---|
| Core files (`schema`, `pipeline`, `transform`, `gold`) | A1.3 (#42) → A1.4 B2 ∥ **A1.8b** → A1.4 B3 → **A1.8c** → **A1.8e** → A1.3b → **A1.8i** |
| Pure additions (new files only) | **A1.8a** (after A1.4 B1 merges) |
| Mappings and catalogue only (parallel after A1.8e; gold regenerated, merged one at a time) | **A1.8d**, **A1.8f**, **A1.8g**, **A1.8h**, **A1.8j** |
| Reach chore | **A1.8k** (any time; Haiku) |

"B2 ∥ A1.8b": they touch different parts of `schema.py` and `pipeline.py` (B2 edits `SILVER` and
`silver_table`; A1.8b appends `SILVER_ATTRIBUTES` and a third output), so they may be built at the same
time; the second to merge rebases and takes the next free `PIPELINE_VERSION` and `SCHEMA_VERSION`. If the
lead wants depth on the map before kind and commodity facets, A1.8b and A1.8c may go before B2 and B3
with no other change.

### A1.8a: vocabulary and the pure functions

- **Do:** copy `attribute.yaml` to `catalog/ontology/` (dropping the PROPOSED header); create
  `src/ama/attributes.py` with the ops, `parse_dimensions`, the unit table and `apply_line`, ported from
  `scripts/source_attributes.py`; make the script import them; `tests/test_attributes.py` (each op, the
  bounds, `dimensions_v1` on every template of the QLD survey: "12 LONG, 3 WIDE AND >5 DEEP", "9M LONG X
  2M WIDE X 4M DEEP", "~3 DEEP", "2-4 M DEEP", "20 FT DEEP", "BACKFILL", and nothing; units including troy
  ounces).
- **Do not:** touch schema, pipeline, mappings or data.
- **Accept:** `attribute` has 21 terms, each with kind and unit; `scripts/source_attributes.py` output
  unchanged byte for byte after the switch; pytest green; diff only `catalog/ontology/attribute.yaml`,
  `src/ama/attributes.py`, `scripts/source_attributes.py`, `tests/`.
- **Explorer:** unchanged.

### A1.8b: the attribute layer, Queensland and Victoria (silver)

- **Do:** `SILVER_ATTRIBUTES`; the pipeline's third output; copy the QLD and VIC `attributes:` blocks;
  `tests/test_attribute_contract.py` (silver parts); `checks.py` DRIFT lines; SPEC sections 2, 6 and 9
  gain the layer.
- **Accept** (silver, distinct sites / facts):

  | Source | Attribute | Sites | Facts | Median | p90 |
  |---|---|---:|---:|---:|---:|
  | `au_qld_minocc` | DEPTH | 10,340 | 10,340 | 6.0 m | 37.8 m |
  | `au_qld_minocc` | LENGTH | 10,115 | 10,115 | 50.0 m | 270 m |
  | `au_qld_minocc` | WIDTH | 9,377 | 9,377 | 5.0 m | 50 m |
  | `au_qld_minocc` | REMEDIATION (BACKFILLED) | 131 | 131 | | |
  | `au_vic_minsite` | DEPTH | 2,785 | 2,785 | 45.7 m | 152.4 m |
  | `au_vic_minsite` | LENGTH | 824 | 824 | 213.4 m | 1,400 m |
  | `au_vic_minsite` | PRODUCTION (PRODUCT 3,951 sites; ORE 2,986) | 3,991 | 6,946 | | |
  | `au_vic_minsite` | REFERENCE | 18,710 | 59,372 | | |

  QLD depth bands: under 10 m 5,949; 10 to 30 m 2,874; 30 m or more 1,517 (1,471 of them abandoned mines).
  Every silver site file and every gold file byte-identical to `main`; the schema change signed off.
- **Explorer:** unchanged (silver only). Not a release.

### A1.8c: gold attributes, headline columns, `attributes.json` (data release)

- **Do:** `GOLD_ATTRIBUTES`, `gold.link_attributes`, the eleven headline columns (section 3.5),
  `attributes.json` and its `index.json` entry; the gold half of the contract; regenerate gold and
  `docs/resolution-report.md`; SPEC section 7 survivorship lines.
- **Accept:** `depth_m` on 13,125 gold sites (QLD 10,340, VIC 2,785); `length_m` 10,939; `production_t`
  2,986 (VIC ore); `production_recorded` true on every site with `has_production` plus 3,991 VIC sites
  (union counted in the PR); `reference_count > 0` on 18,710; existing gold columns, ids,
  `site_members.parquet`, `points/*.json`, `regions.json` and `sources.json` identical to `main` (EXCEPT
  check as A1.4 B3); `attributes.json` under 100 KB.
- **Explorer (Track B, one small PR in `site/` and `explore.py` after this release):** a **Depth** facet
  (unknown, under 10 m, 10 to 30 m, 30 m or more) enabled because `attributes.json` reports coverage;
  "Has production" reads `production_recorded`; the drawer lists a site's facts with source and field;
  the fixed note becomes per-attribute coverage from `attributes.json` ("Depth recorded for 13,125 sites
  (Queensland, Victoria). Tonnage for 2,986 (Victoria). Size class for 40,446 (six sources)" once B3 is
  live). **Release.**

### A1.8d: the rest of the attributes already in bronze (data release)

- **Do:** copy the `attributes:` blocks of SA, TAS, WA, NT, GA deposits and GA MineView. Mapping files and
  regenerated `data/silver_attributes/<source>` and gold only. No code.
- **Accept** (silver sites): SA PRODUCTION_RECORDED 2,316, RESOURCE_RECORDED 958, REFERENCE 6,715;
  TAS DETAIL_URL 8,298, REFERENCE 4,317 (11,922 facts), RESOURCE_RECORDED 377; WA DETAIL_URL 48,589;
  NT OREBODY_DEPTH 752, OREBODY_LENGTH 1,503, OREBODY_WIDTH 1,436, PRODUCTION_NOTE 605; GA deposits
  OPERATOR 2,883 (3,788 facts); GA MineView OPERATOR 1,527. Gold: `detail_url` 56,887 sites,
  `reference_count > 0` 29,742, `operator` 3,193.
- **Explorer:** the drawer gains the publisher's own page link and the operator. **Release.**

### A1.8e: record sources, and NSW's MetIndEx table (data release)

- **Do:** `entity: record`, `site_ref`, `config.record_sources()`, record facts in the pipeline and gold;
  `min_site_ref_match`; the first record source `au_nsw_metindex` (`public-gs` WFS
  `mineral-occurrence:mineral_occurrence_deposit_class`, `site_ref: {source: au_nsw_mineview, field:
  occurrence_id}`, page 5,000) with DEPTH, LENGTH, WIDTH (metres after the SEED data-quality report is
  read; else confidence 0.6), WORKINGS_NOTE, SIZE_CLASS (the A1.4 ladder: VLG 5, LGE 4, MED 3, SML 2, OCC 1),
  OPERATOR, REFERENCE, PRODUCTION_NOTE (text; parsed in A1.8j); the SIZE_CLASS fallback for gold
  `size_class` with the lead's sign-off.
- **Accept:** service count equals fetched rows (30,898); 13,802 of 13,811 MineView ids matched; NSW
  DEPTH 2,765 sites, LENGTH 2,908, WIDTH 2,780, SIZE_CLASS 13,802, REFERENCE 9,698; gold `depth_m` rises
  by the NSW sites not already covered (about 2,765, counted in the PR).
- **Explorer:** depth facet gains NSW; size facet gains NSW. **Release.**

### A1.8f: WA MINEDEX production, resources and owners (data release)

- **Do:** record sources from the DASC CSV zip, one catalogue entry per table (`csv_zip`, `member:
  SiteProduction.csv` and so on, no coordinates): production (PRODUCTION with `period_from`/`period_to`,
  ORE or PRODUCT, cumulative rows as undated totals, sales rows excluded), resources (RESOURCE and
  RESERVE with category and grade), owners through `Projects` and `ProjectsOwners` (OPERATOR, OWNER;
  organisations only, J11). If the `csv_zip` fetcher needs a no-geometry option, that is the only code.
- **Accept:** 11,944 bronze sites with production, 5,032 with resources (survey figures, exact on the day);
  `production_t` and `resource_t` counted per source in the PR.
- **Explorer:** a **Tonnage** facet (production or resource, log bands) becomes meaningful. **Release.**

### A1.8g: Geoscience Australia resources, sizes and production

- **Do:** record sources `ama:ReservesAndResources` (latest estimate per deposit, zone and commodity),
  `ama:MineralDepositsSizes` (SIZE_CLASS, RESOURCE), `er:MiningActivity` (a flattening of its nested
  JSON is the only code; begin 1900-01-01 marks an undated total).
- **Accept:** 2,600 deposits with RESOURCE, 1,796 with SIZE_CLASS, 331 with PRODUCTION. **Release.**

### A1.8h: South Australia resources, reserves and projects

- **Do:** the 17 non-empty contained resource and reserve layers (one record source with a list of type
  names if the fetcher gains `type_names`, otherwise one entry each) and the three mining-project layers
  (OPERATOR, YEAR_OPENED from `mining_start_date`). DETAIL_URL once the PID pattern
  (`pid.sarig.sa.gov.au/mindep/<no>`) is read.
- **Accept:** 261 deposits with RESOURCE, 26 with RESERVE, 107 with OPERATOR. **Release.**

### A1.8i: features into site depth and openings

After A1.3b (depth ranges on features; Queensland openings linked by `minocc_id`).

- **Do:** `depth_m` also reads features linked by `ref` (VIC shafts by `siteid_ms`, QLD openings by
  `minocc_id`, never `nearest`); a new gold column `openings_count` (features of realm UNDERGROUND linked by
  `ref`), the count input of the `workings` scale.
- **Accept:** counted in the PR against A1.3b's handoff.
- **Explorer:** "openings" in the drawer and an openings facet. **Release.**

### A1.8j: second-wave rules and the Tasmanian and NT tables

- `production_text_v1` on NSW, NT and TAS text; TAS `MRT_AGSON` layer 1 resources and the `Map_Indexes`
  report titles (as `url` and `value_text` on existing REFERENCE facts); NT MODAT full database once an
  Access reader is approved (open question 1): production 1,160 periods, resources 972, reserves 215,
  citations 6,071, open-cut dimensions about 670 (DEPTH, LENGTH, WIDTH of workings).

### A1.8k: Queensland MINOCC database (in progress, D65)

One plain request for the ds000004 zip from a GitHub Actions runner (through `ama.reach`); if refused,
the owner sends the drafted GSQ email (`docs/outreach/gsq-report-files.md` gains a paragraph asking for
this file). If reachable: a record source like A1.8f for the 696 QMIN sites.

### Coverage after each step (gold sites with a value)

| Attribute | now | A1.8c | A1.8d | A1.8e | A1.8f to h | Sources |
|---|---:|---:|---:|---:|---:|---|
| depth of workings | 0 | 13,125 | 13,125 | about 15,900 | same | QLD text, VIC, NSW; NT open-cut and features later |
| length of workings | 0 | 10,939 | 10,939 | about 13,800 | same | QLD, VIC, NSW |
| production quantity | 0 | 3,991 | 3,991 | 3,991 | + about 12,300 | VIC; WA 11,944, GA 331 |
| production recorded | SA flag only | + VIC | + SA facts | + NSW text 3,627 | + WA, GA | |
| resource quantity | 0 | 0 | 0 | 0 | about 7,900 | WA 5,032, GA 2,600, SA 261 |
| operator | 0 | 0 | 3,193 | + 399 | + WA owners, SA 107 | GA, NSW, WA, SA |
| references | 0 | 18,710 | 29,742 | + 9,698 | | VIC, SA, TAS, NSW |
| publisher page | 0 | 0 | 56,887 | | + SA | WA, TAS |
| size class | 0 (B3 adds 40,446) | | | + NSW 13,802 | + GA 1,796 | A1.4 sources, NSW, GA |
| opening year | 0 | 0 | 0 | 0 | WA first production year, SA 3 | sparse everywhere |

## 5. Open questions

1. **An Access reader for NT MODAT.** The full NT database is an `.accdb`. Options: `mdbtools` installed
   in the workflow (a system package), a pure-Python reader as a new dependency, or asking NTGS for a CSV
   export. The lead decides; A1.8j waits for it.
2. **Units of NSW `depth`, `length`, `width`.** Not stated in what was read; the SEED data-quality report
   (`datasets.seed.nsw.gov.au/dataset/nsw-mineral-occurrences`) may say. A1.8e reads it first.
3. **GA `startDate` and `endDate`** (J4): if GA's definition says mine start and end, two lines are added
   to the GA MineView block (1,069 and 181 values).
4. **SA and TAS licence evidence** (J13): catalogue edits, with the owner's view for SA (D5).
5. **Queensland AbandonedMines licence**: A1.3 read CC BY 4.0 on the service metadata page; this survey
   found only a copyright line on the layer JSON. A1.3b re-reads it before ingesting.
6. **WA SiteNotes** (115,335 notes) are the largest untapped text: a rule for depth mentions comes first
   (A1.8j); anything beyond is the inference pass.

## 6. Proposed DECISIONS entry (unnumbered; the lead numbers it)

| # | Decision | Options considered | Why | Evidence | To reverse |
|---|---|---|---|---|---|
| D? | **Site attributes are a separate fact layer, built beside sites and never into them** (A1.8). Every attribute a source publishes beyond name, place, status and commodity (depth and extent of workings, production, resources and reserves with grade, size class from related tables, years opened and closed, operator, references, the publisher's page, remediation) is captured as facts: one row per fact in `data/silver_attributes/<source>/` (`SILVER_ATTRIBUTES`) with the attribute term (new vocabulary `attribute`), a value normalised to one unit per term, the raw value, and provenance (source, field, rule, mapping version, confidence, licence). Site-row attributes are declared in a mapping's new `attributes:` block; related tables are a new entity `record` keyed to the parent site's `site_uid` by `site_ref`, fetched to the end and count-checked like any source. Free text is read by versioned rules first and kept verbatim; inference comes later and filtered (D53). Gold keeps every fact per site (`data/gold/attributes/`) and adds eleven headline columns by stated survivorship (deepest working, first member's ore production and latest resource, earliest opening, anchor's publisher page), with `attributes.json` publishing coverage per attribute and source. Existing columns, ids and members do not change, and `tests/test_attribute_contract.py` is the layer's contract | Wide silver columns; refill existing columns (`has_production`, `discovery_year`); parse text with a model; join related tables spatially | Sites have many production periods, resources and references; the site contract is fixed; a fact layer keeps provenance per value and lets a related table arrive without touching ids. Measured: 13,125 sites gain a depth from data already committed | docs/SPEC-ATTRIBUTES.md; docs/SOURCE-ATTRIBUTES.md; handoff 2026-12-13-source-attributes.md | Drop the attribute layer and the eleven columns (schema version bump); the vocabulary stays, unused |
