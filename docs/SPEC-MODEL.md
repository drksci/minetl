# The canonical model, made concrete

**Status:** design (layer L3a), 2026-12-13. Nothing here is built; L3b builds it from this document and the catalogue
files it names. It makes SPEC-INGEST sections 6 to 9 concrete and does not change their architecture. SPEC-UOD (the
value model), SPEC-IDS and SPEC-ONTOLOGY stand; where this document is more specific it governs the build.

Files that are part of this design:

| File | What it holds |
|---|---|
| `catalog/model/kinds.yaml` | entity and relation kinds: identity rules, core columns with types, Parquet paths |
| `catalog/model/attributes.yaml` | every attribute: storage form, value type, unit, cardinality, survivorship, facet, search, standard name |
| `catalog/model/rules.yaml` | new derivation and extraction rules and the checks, each with its version and measured coverage |
| `catalog/ontology/{working_presence,period_type,activity_type,ore_type,product_form,measure_category,reporting_code,party_role,party_kind,document_type,text_kind,tenure_type,location_method,exploration_status,place_kind,geometry_represents,remediation_status}.yaml` | 17 new vocabularies |
| `catalog/crosswalks/*.sssom.tsv` | 22 crosswalks for the Queensland code lists |
| `catalog/mappings/au_qld_minocc_db.yaml`, `au_qld_miningresources.yaml`, `au_qld_abandonedmines.yaml` | format-2 mappings for every table of the three Queensland products |
| `catalog/reference/au_qld.yaml` | the Queensland reference records, by key and case |

Why the registry is in `catalog/model/` and not `catalog/ontology/attributes.yaml`: the existing loader dumps that
file into `data/gold/attributes.json`, and `tests/test_uod_contract.py` compares the two, so any edit needs a
regenerated gold, which L3a may not touch; and `config.ontology()` reads every other file of `catalog/ontology/` as a
vocabulary, so a registry file there fails the vocabulary test. L3b folds `catalog/model/` into the one registry in
the same pull request that regenerates gold (section 10, step 1). Existing attribute ids and meanings are unchanged;
`existing: true` marks them.

## 1. Summary

- Nine entity kinds, fifteen relation kinds. Sites, workings and the gold tables keep their ids exactly; every other
  entity has a SPEC-IDS id built from its record or from a declared key (section 2).
- One statement table with seven typed value families, ranks, validity, the SPEC-UOD companions and an evidence pointer
  to the staged cell (section 3).
- Mapping format 2: five dispositions per column plus `part_of`; templates, joins, overlap between releases,
  multi-statement emission, text facets, checks and corrections. Format-1 files run unchanged (section 6).
- Queensland: 19 database tables (242 columns), 21 MiningResources layers (420 columns), 15 AbandonedMines layers
  (115 columns), every column with one disposition; 22 crosswalks covering every value profiled (section 7).
- Views: today's gold sites and features reproduced column for column through a compatibility silver compiled from
  statements; resolution reads exactly today's inputs; related views for activities, measures, documents, parties and
  workings (section 9).
- The two faults fixed in the model: `primary_commodity` chosen by one rule for every renderer; `depth_consistency_v1`
  deprecates the Albion depth (section 7.5).

## 2. Entity kinds, relation kinds, identity and layout

### 2.1 Kinds

| Kind | INSPIRE MR 3.0 / EarthResourceML | Identity | SPEC-IDS form | Queensland sources |
|---|---|---|---|---|
| `site` | MineralOccurrence, Mine | legacy: `site_uid = <namespace>:<native id>`; gold `ama_id` from the anchor, unchanged | `ama://site/<id>` (gold) | layer 12; coal layers; 2017 `Location` |
| `working` | MiningFeatureOccurrence | legacy: `feature_uid = <namespace>:<native id>` | `ama://feature/au-qld/<namespace>/<native id>` | layers 45, 62, 63, 65 to 110 |
| `activity` | MiningActivity, ExplorationActivity | row | `ama://activity/au-qld/<product>/<table>/<_row>` | `Production`, `MineHist`, `Explorer`, `Total_*_Prod` |
| `measure` | OreMeasure (Resource, Reserve, Endowment) | row | `ama://measure/au-qld/<product>/<table>/<_row>` | `Resources` |
| `party` | (none) | key: `name_key_v1(name)` | `ama://party/au-qld/<key>` | `Explorer`, `Tenure` |
| `tenure` | (INSPIRE area management, referenced) | key: `<system>/<prefix>-<number>` | `ama://tenement/au-qld/<system>/<prefix>-<number>` | `Tenure`, `Explorer`, old-tenure text |
| `document` | DocumentCitation | key: `<system>/<id>` | `ama://doc/au-qld/<system>/<id>` | `Biblio` (7,013 BR), `Company reports` (8,366 CR) |
| `place` | (none) | key: `<place_kind>/<code or name key>` | `ama://place/au-qld/<kind>/<key>` | mining fields, map sheets, program sites |
| `term` | SKOS Concept | key | `ama://term/<vocabulary>/<code>` | `catalog/ontology` |

SPEC-IDS changes L3b makes in `src/ama/ids.py`: `record` accepts 3 or 4 segments (3 = today's site record alias,
4 = `<jurisdiction>/<product>/<table>/<_row>`); new kinds `activity` (4 or 5 segments: a fifth is the emit key),
`measure` (4 or 5), `party` (2), `place` (3). `feature`, `tenement` and `doc` keep their forms. A table id in an id is
the staged table id lower-cased with every character outside `[a-z0-9._-]` replaced by `-` (`Company reports` →
`company-reports`).

**Row and key identity.** A row that is one entity (a production period, an estimate) is identified by its record id.
A thing that many rows describe (62,045 `Biblio` rows cite 7,013 BR documents; 7,027 `Explorer` rows name 881
companies) is identified by a declared key, so it exists once and its rows become relations. Keys are built by registered
rules (`name_key_v1`, `doc_ref_v1`, `tenure_ref_v1`), never by hand.

**New site namespaces are attach-only.** Every site namespace added by L3b enters resolution with `attach_only: true`
and a priority number above every existing anchor in its region (`au_qld_coal` 21, `au_qld_minocc_db` 22). The
existing attach pass (`gold.attach`) then guarantees that no existing anchor, and so no existing `ama_id`, changes:
a new row joins one existing site whose anchor outranks it, or stands alone. Workings never create sites.

### 2.2 Relations

Every relation is a row of `canonical/relations/<product>.parquet`: `relation_id` (string, sha256-16 of the other
key columns), `relation` (dictionary string), `from_id`, `to_id`, `role` (string or null), `valid_from`, `valid_to`
(date32), `t_precision`, `link_rule` (`ref` | `nearest` | `within` | `key` | `none`), `link_distance_m` (float64),
`provenance`, `confidence` (float32), `basis` (int32), `evidence` (string), `record_id`, `rank`. Kinds are listed in
`kinds.yaml`: site–working, site–activity, site–measure, site–party, site–tenure, tenure–party, activity–party,
activity–tenure, site–document, measure–document, working–document, document–party, site–place, working–place,
site–site (same_as, part_of, parent_of, duplicate_of), working–working (same_as, part_of, survey_of). A relation whose
target does not exist (a `Biblio` row for a site in neither release) is kept with `to_id` set from the key and the
ledger reason `no_subject`.

### 2.3 Parquet layout

```
canonical/
  sites/<product>.parquet              one row per site record (site_uid), core columns of kinds.yaml
  workings/<product>.parquet
  activities/<product>.parquet
  measures/<product>.parquet
  parties/<jurisdiction>.parquet       keyed entities are written per jurisdiction, merged across products
  tenures/<jurisdiction>.parquet
  documents/<jurisdiction>.parquet
  places/<jurisdiction>.parquet
  statements/<product>/<table>.parquet one file per mapped table (the CocoIndex component unit)
  relations/<product>.parquet
  records/<product>/<table>.parquet    record_id, _row, subject_id, kind, ledger stage reached and reason
  terms.parquet                        compiled from catalog/ontology
```

Every file sorted by its primary key, zstd, statistics on; rows hold no timestamps or run ids (D37). A statements
file larger than 256 MB (none in Queensland: the largest, `Text` and `OreObs`, are under 100 k rows) splits into
`<table>-<nn>.parquet` by `subject_id` hash modulo a declared count. Storage repositories follow SPEC-INGEST 12.

### 2.4 What the model relies on from staging

L2's staged tables (`src/ama/stage/`) are the input. Per table: the publisher's column names and order; `_row`, the
stable row key (the publisher's key, a declared composite, or a content hash); `_geometry`, `_crs`, `_lon`, `_lat`
for spatial tables; and `_ord` (int64), the publisher's row order within the original file for tables extracted from
files (Access, CSV, xlsx, ogr), null for service tables. `_ord` is not built by L2 as merged (#66); L3b step 0 adds
it. It is relied on in exactly three places: `text_join_v1` (the `Text` table's chunks are joined in `_ord` order
within a site and kind; there is no sequence column and `_row` is a content hash, so without `_ord` the order is
lost); the collapse of repeated keys (`Workings`' 22 repeated `SITE_NO`, the coal site in two layers: the first by
`_ord`, then by layer id, supplies single-valued compat columns, as `source_rows` does today); and the tie-break of
section 3.2 for statements from one table (`record_id` order follows `_row`, `_ord` breaks nothing else). Table ids:
service layers are their layer ids; Access tables are `<file>/<table>`, matched by their last segment.

## 3. The statement table

### 3.1 Columns

| Column | Arrow type | Meaning |
|---|---|---|
| `statement_id` | string | first 16 hex of sha256 over (`record_id`, `attribute`, `emit_key`, `of_term`, canonical value); stable across rebuilds |
| `subject_id` | string | `site_uid`, `feature_uid`, or the entity id of section 2.1 |
| `subject_kind` | dictionary string | entity kind |
| `attribute` | dictionary string | registry id (`catalog/model/attributes.yaml`) |
| `of_term` | string | `<vocabulary>:<code>` the statement is about (a count of SHAFT, an amount of AU), else null |
| `emit_key` | string | distinguishes several statements of one attribute from one record (item index, column name, `1`/`2`/`3`), else null |
| `rank` | dictionary string | `preferred` \| `normal` \| `deprecated` |
| `reason` | string | why a statement is deprecated or preferred: `check:<id>`, `superseded:<product>/<table>`, `correction:<id>`; else null |
| `value_type` | dictionary string | `quantity` \| `count` \| `time` \| `name` \| `geometry` \| `place_path` \| `term` \| `text` \| `flag` \| `ref` |
| **quantity, count** | | |
| `q_value` | float64 | the number as stated (a single value) |
| `q_min`, `q_max` | float64 | the bounds as stated (a range; `<5` gives `q_max` 5) |
| `q_unit` | string | UCUM code of the stated unit (`kg`, `t`, `m3`, `[AUD]`, `g/t`, `%`, `deg`, `1`) |
| `q_qualifier` | dictionary string | `eq` \| `lt` \| `le` \| `gt` \| `ge` \| `approx` \| `range` |
| `q_si`, `q_si_min`, `q_si_max` | float64 | in the attribute's registry unit (pint with UCUM codes); null when the dimension differs (m3 of ore against a registry unit of t: no density is assumed) |
| **time** | | |
| `t_from`, `t_to` | date32 | an instant has `t_to` null |
| `t_precision` | dictionary string | `day` \| `month` \| `year` \| `decade` \| `century` \| `geological` \| `unknown` |
| `t_label` | string | a named time as written (`LATE CARBONIFEROUS`, `pre-1900`) |
| **name** | | |
| `n_text` | string | the name as written |
| `n_kind` | dictionary string | `preferred` \| `former` \| `alias` \| `local` \| `official` |
| `n_lang` | string | BCP 47 (`en`) |
| `n_script` | string | ISO 15924 (`Latn`) |
| `n_folded` | string | `name_fold_v1` |
| **geometry** | | |
| `g_wkb` | binary | WKB in the source reference system, whole (no generalisation) |
| `g_crs` | string | `EPSG:4283` |
| `g_wkb_wgs84` | binary | WKB in EPSG:4326 (pyproj; the GDA94 to WGS84 difference is below 2 m and is applied, not ignored) |
| `g_accuracy_m` | float64 | stated accuracy |
| `g_represents` | dictionary string | `geometry_represents` term |
| **place path** | | |
| `p_path` | list\<string\> | place ids from the top of the hierarchy down |
| **term** | | |
| `term_vocab` | string | our vocabulary, or `<product>.<list>` for a source-coded list |
| `term_code` | string | our code, or the publisher's code upper-cased for a source-coded list |
| `term_source_code` | string | the publisher's value before the crosswalk, trimmed (case kept) |
| `term_match` | dictionary string | `exact` \| `close` \| `broad` \| `narrow` \| `related` \| `none` (sssom:NoTermFound) \| `unmapped` (no crosswalk row: a drift) \| `source` (source-coded) |
| **text** | | |
| `x_text` | string | the text (joined by `text_join_v1` where split) |
| `x_kind` | dictionary string | `text_kind` term |
| `x_lang` | string | BCP 47 |
| **flag, ref** | | |
| `b_value` | bool | |
| `r_id` | string | an entity id |
| **common** | | |
| `original` | string | the publisher's verbatim value (or the substring a rule read) |
| `note` | string | a qualifier the publisher attached (QLD `QUALIFIER`, `ORE`) or the rule's note (`bound=at_least`) |
| `valid_from`, `valid_to` | date32 | when the statement was true, if the source says (a status as at a date); else null |
| `provenance` | dictionary string | `source` \| `derived` \| `inferred` (never `unknown` or `not_applicable` in the table: those exist only in views) |
| `confidence` | float32 | SPEC-UOD 4.3 |
| `basis` | int32 | key into `basis.json` (SPEC-UOD 4.4): mapping line, rule and version, or model and prompt |
| `record_id` | string | the record the statement rests on |
| `evidence` | string | `<product>/<table>/<_row>/<column>[+<column>...][#c=<start>-<end>]`; the span is set for values a rule read out of text |
| `checks_failed` | list\<string\> | check ids that failed (the check also sets rank and reason) |

Exactly one value family is filled per row, as `value_type` says; the others are null. One attribute has one value
type everywhere (the registry is the authority).

### 3.2 Ranks, precedence and validity

Rank: `preferred` only from a correction (section 6.10); `deprecated` from a failed check, from being superseded by
a newer release of the same publisher (section 7.2), or from a correction. A deprecated statement is never deleted and
never competes.

Among competing statements for one (subject, attribute, of_term), the compiled value is the first by: rank
(`preferred`, `normal`); provenance (`source`, `derived`); product precedence (the mapping's `release.precedence`,
lower first); confidence (higher first); `record_id`; `emit_key`. For `cardinality: many` attributes every competing
value survives; duplicates by value collapse to the first in that order.

`valid_from`/`valid_to` say when a fact was true (a 2017 status as at 2017-04-01 is written with
`valid_from = 2017-04-01` only when the publisher dates it; the release date alone is product metadata, not validity).

### 3.3 Units

The mapping states a unit (`unit: t`), reads one from a column (`unit_from: Au units` with the file's `units:` table),
or a rule returns one. UCUM codes; `pint` converts to `q_si` in the registry unit. A unit with no conversion (`[AUD]`,
a gemstone count) keeps `q_si` null. Ore in m3 is never converted to t (no density is assumed).

### 3.4 Absence at view compile

For every (subject, attribute) a view lists: if a competing statement exists, its value and companions; else if the
attribute's `applies_when` is false for the subject, `not_applicable` (provenance `not_applicable`, value the
vocabulary's `NOT_APPLICABLE` term or null, confidence of the inputs, basis the registry's `applies_when`); else
`unknown` (provenance `unknown`, confidence 0, value `UNKNOWN` term or null, basis `values.UNKNOWN_BASIS`). Nothing is
stored for absence; D77 holds for every published table because views are compiled from the registry's list.

## 4. Attributes

`catalog/model/attributes.yaml` lists every attribute with `storage` (`core`, `statement`, `relation`, `view`,
`record`), `value_type`, `unit`, `cardinality`, `survivorship`, `facet`, `search`, `vocabulary`, and the INSPIRE MR
3.0 name in `standard` (document D2.8.III.21_v3.0.0, licensed CC BY 4.0; its code lists are referenced, not copied).
Summary of the decisions it encodes:

- **Core** for what every record has and every query filters on: identity, preferred name, status, `site_kind`,
  `primary_commodity`, primary geometry and its accuracy, country and region. Everything else is a statement.
- **Every existing site and feature attribute** keeps its id and meaning; its storage is declared (`status` core,
  `depth_m` statement, `alt_names` a view over name statements, `*_raw` record columns read from `original`).
- **New site attributes** (42): `primary_commodity`, `commodity` (the crosswalked term beside `commodity_codes`),
  `commodity_size_class` (per commodity), `main_commodity_size`, `exploration_status`, `exposure_type`, `site_group`,
  `working_presence` and `working_count` (per working type), `first_worked_year`, `last_worked_year`,
  `production_total` (view), `locality`, `location_method`, `field_checked`, `record_updated`, `record_created`,
  `in_current_release`, `host_unit`, `host_age`, `host_lithology`, `deposit_model`, `deposit_model_detail`,
  `mineralisation_age`, `ore_mineral`, `ore_observation`, `deposit_form`, `deposit_expression`, `alteration`,
  `orientation`, `narrative`, `web_link`, `document_count`, and the SPEC-ONTOLOGY attributes with their storage.
- **Activities, measures, workings, parties, tenures, documents, places**: the attributes their mappings emit, named
  after INSPIRE MR where it has a term (`activityType`, `activityDuration`, `oreProcessed`, `category`,
  `classificationMethodUsed`, `commodityAmount`, `grade`).
- Geological lists without a vocabulary of ours (host rock, detailed deposit model, minerals, observations) are
  **source-coded**: `term_vocab = <product>.<list>`, `term_match = source`. They facet and search as they are; a
  crosswalk can be added later without remapping.

## 5. Vocabularies and crosswalks

### 5.1 New vocabularies

| Vocabulary | Terms | Notes |
|---|---|---|
| `working_presence` | PRESENT, ABSENT, UNKNOWN | "the site has shafts" without a count or position |
| `period_type` | INTERVAL, CALENDAR_YEAR, FINANCIAL_YEAR, UNDATED, CUMULATIVE, SUMMARY_TOTAL, AS_AT, UNKNOWN | each term has `summable`; only summable periods are ever added |
| `activity_type` | PRODUCTION, MINING_PERIOD, EXPLORATION, PROCESSING, REHABILITATION, OTHER, UNKNOWN | MiningActivityTypeValue is the spine where it has a term |
| `ore_type` | HARD_ROCK, OXIDE, SULPHIDE, ALLUVIAL, SOIL_REGOLITH, SANDS, TAILINGS, DUMP, WATER, OIL, UNSPECIFIED, UNKNOWN | |
| `product_form` | 23 forms (BULLION, FINE, METAL, MATTE, CONCENTRATE ...) | forms of one commodity are never summed together |
| `measure_category` | CRIRSCO categories (MEASURED/INDICATED/INFERRED resource, PROVED/PROBABLE reserve), the combined categories as stated (with `combines`), HISTORICAL_ESTIMATE, ENDOWMENT, UNCLASSIFIED, UNKNOWN | combined categories are kept, never split |
| `reporting_code` | JORC editions, NI_43_101, SAMREC, PERC, SK_1300, PRE_CODE, NOT_STATED, UNKNOWN | |
| `party_role` | OWNER, OPERATOR, EXPLORER, TENURE_HOLDER, AUTHOR, PUBLISHER, OTHER, UNKNOWN | |
| `party_kind` | ORGANISATION, GOVERNMENT, PERSON, UNKNOWN | PERSON and UNKNOWN carry `withheld_publicly` |
| `document_type` | COMPANY_REPORT, SURVEY_PUBLICATION, GOVERNMENT_REPORT, JOURNAL_ARTICLE, BOOK, THESIS, MAP, PLAN, WEB_PAGE, DATASET, OTHER, UNKNOWN | |
| `text_kind` | 17 kinds (REMARKS, SUMMARY, HISTORY, WORKINGS, WORK_EXTENT, LOCATION_NOTE, LOCALITY, TENURE_HISTORY, OWNERSHIP, PLACE_NAME, SITE_CONDITIONS, FIELD_RECORD, DEVELOPMENT, SIGNIFICANCE, WEB_LINK, COMMENT, OTHER) | |
| `tenure_type` | MINING_LEASE, MINING_LEASE_APPLICATION, MINING_CLAIM, EXPLORATION_PERMIT, MINERAL_DEVELOPMENT_LICENCE, HISTORIC_LEASE, PROSPECTING_TITLE, OTHER, UNKNOWN | |
| `location_method` | 13 methods | |
| `exploration_status` | ACTIVE, INACTIVE, ABANDONED, UNKNOWN | a status list that mixes stage and state maps to two attributes (SPEC-INGEST 6.5) |
| `place_kind` | COUNTRY, ADMIN1, ADMIN2, MINING_FIELD, MINING_DISTRICT, MAP_SHEET, DRAINAGE, PROGRAM_SITE, OTHER | |
| `geometry_represents` | COLLAR, PORTAL, WORKINGS_CENTRE, SITE_CENTRE, OUTLINE, TENURE_CENTRE, PLANT, UNSPECIFIED | |
| `remediation_status` | REMEDIATED, PARTLY_REMEDIATED, IN_PROGRESS, NOT_REMEDIATED, NOT_APPLICABLE, UNKNOWN | each term's `compat` is its value in today's features table |

### 5.2 Crosswalk format

One SSSOM TSV per source vocabulary, `catalog/crosswalks/<product or namespace>.<list>.sssom.tsv`. A YAML header in
`#` lines (curie_map, mapping_set_id, mapping_set_version, license, subject_source, object_source, comment), then the
columns `subject_id`, `subject_label`, `predicate_id`, `object_id`, `object_label`, `mapping_justification`,
`confidence`, `author_id`, `comment`.

- The engine matches the publisher's value, trimmed, against `subject_label` exactly (case kept). `subject_id` is a
  slug for readers.
- `object_id` is `amaterm:<vocabulary>/<code lower case>`; `amaterm:` expands to `ama://term/` (SPEC-IDS term ids).
  `sssom:NoTermFound` means the value names no term (a stated non-value, such as exposure `OUTCROP` for working type):
  no statement, `term_match = none`, counted, not a drift.
- `predicate_id` reads "the publisher's term P our term": `skos:exactMatch`; `skos:closeMatch` (the same meaning for
  our purpose, not identical: CASSITERITE → SN); `skos:broadMatch` (our term is broader: SHORELINE PLACER → PLACER, the
  coal rank codes → COAL, GML → HISTORIC_LEASE); `skos:narrowMatch` (our term is narrower; unused in Queensland);
  `skos:relatedMatch` (a hint, not an equivalence: the statement's confidence is multiplied by the row's `confidence`).
- A value with no row is `unmapped`: statement kept with `term_match = unmapped`, rank normal, listed as drift.
- `comment` carries `rows=<n>` from the profile, so the file is the exhaustiveness record.
- Validation (L3b test): every `object_id` is a term of its vocabulary (checked now: 0 failures); every value in the
  staged column has a row, or is drift.

The crosswalks written (values, rows covered): MINOCC commodity codes 145 (31,770 tokens), mine status 4 (21,378),
exploration status 3, deposit size 6, commodity size 7, exposure type 42, location method 20; coal commodity codes 9
and site type 3; 2017 working columns 13, text kinds 34, ore type 12, product form 23 (8,390 items), production
commodity names 125 (10,627 items), grade codes 61, resource categories 9, general deposit model 18, tenure type 4,
tenure prefixes 20; abandoned-mines feature type 5, remediation 9, feature subtype 25.

## 6. The mapping language, format 2

### 6.1 File

```yaml
format: 2                        # absent = format 1 (today's fields/maps/constants/xref files): still run, unchanged
product: <product id>            # catalog/products/<cc>.yaml (L1)
mapping_version: <int>           # bump when the output changes; part of every basis
jurisdiction: au-qld
release: {as_at: <date> | fetch, precedence: <int>}   # lower precedence wins when two products of one publisher overlap
namespaces: {<ns>: {kind, legacy_source_id | new_source_id, native_id, priority?, attach_only?, legacy_mapping?}}
subject_rule: <text>             # optional: how a row finds its site when several namespaces apply
crosswalks: {<local name>: <crosswalk file stem>}
defaults: {lang, confidence, crs, null_values, zero_is_null: [cols]}
units: {<publisher unit word>: <UCUM>}
joins: [<join>]                  # 6.6
overlap: [<overlap>]             # 7.2
templates: {<name>: <table spec>}
tables: {<staged table id>: <table spec>}
```

### 6.2 Table spec

```yaml
disposition: map | staged_only | exclude   # staged_only/exclude need `reason`; then no `columns`
reason: <text>
use: <template>                  # start from a template; `columns` here override per column; other keys override
namespace: <ns>                  # for row kinds site and working
row:                             # what one staged row is
  kind: site | working | activity | measure | place | link | statements
  key: [<cols>]                  # native key of the entity (site, working, place)
  subject: {kind, namespace?, key: <col>, join?: <join id>}   # for statements, link, activity, measure rows
  relation: <relation kind>      # how an activity/measure/working/link row attaches to its subject
  activity_type / period_type / summary_of / ore_type / place_kind / role: <constant core values>
  group_by: [<cols>]             # several rows make one value (Text); with order_by and join_rule
  order_by: [_ord]               # _ord = the publisher's row order, kept by staging
  join_rule: <rule id>
constants: {<attribute or meta>: <value>}
entity: {kind, key, core}        # a keyed entity the row also declares (Tenure)
columns: {<staged column>: <line>}
text_facets: {<publisher text kind>: [<facet>]}   # Text only
checks: [<check id>]
profile: {...}                   # documentation: value counts at mapping time
```

### 6.3 Lines: exactly one disposition per column

In a mapping, `shape` names the staged `_geometry` column (with `_crs`, `_lon`, `_lat`); it is not a publisher column.

| Disposition | Form | Meaning |
|---|---|---|
| `key` | `key: native_id \| subject \| part \| group` | the entity's native id; the subject's key; part of a composite key; a grouping column |
| `map` | `map: <attribute>`, or a list of attributes one rule fills, or `{route_by, routes, default}` | emits statements |
| `part_of` | `part_of: <column or list>` (+ `as: accuracy_m \| label \| note \| route \| of_term \| compat_lat ...`) | consumed by another column's line; counted as mapped |
| `relate` | `relate: {kind, key or key_rule, relation, role?, namespace?, system?, document_type?, party_kind_rule?, link_rule?}` | creates or finds a keyed entity and a relation |
| `text` | `text: {attribute?, kind \| kind_from, facets: [...], confidence?}` | a text statement (default attribute `narrative`) with extraction facets |
| `exclude` | `exclude: {reason, of?, note?}` | not mapped, with a reason from the closed list below |

`exclude` reasons: `system_id` (a service row id), `projection_of` (another coordinate form of the same point),
`repeated_from` (a copy of a parent table's column; `repeated_column_v1` measures agreement), `code_of` (a code form of
another column), `duplicate_of` (the same value as another column of the row), `constant` (one value on every row),
`empty` (0 filled), `geometry_metric` (a length or area the service computed), `not_published` (owner's decision).
Every exclusion is counted in the ledger by column.

### 6.4 Options of a `map` line

| Option | Meaning |
|---|---|
| `op` + parameters | today's ops (`map`, `lookup`, `codes`, `split`, `join`, `yn`, `int`, `float`, `upper`, `parse`) plus `epoch_ms_date` |
| `crosswalk: <local name>` | value to term through the SSSOM file |
| `term: {source_coded: true}` / `{by_name: <vocabulary>}` | a source-coded term; or a term found by the vocabulary's names and aliases |
| `rule: <rule id>` (+ rule parameters) | a registered extraction rule fills the listed attributes (`dimensions_v1`, `production_items_v1` ...) |
| `unit` / `unit_from` | quantity unit stated by the mapping, or read from a column through `units:` |
| `period: {from, to, precision, type, from_label, to_label, from_ma, to_ma, unit}` | a time value or an activity period |
| `name: {kind, lang, script}` | a name statement |
| `of_term: {crosswalk, value} \| {commodity: <code>} \| {from: <col>, crosswalk} \| {source_coded, from}` | what the statement is about |
| `emit_key` | `<constant>` or `item` (one per rule item) |
| `to: document \| site \| <emit id>` | the statement's subject is the related entity, not the row subject (Biblio `TITLE` describes the document) |
| `dedupe: true` | identical statements from several rows about one keyed entity are one statement (evidence lists all rows) |
| `overlap_as: former` | when superseded by a newer release, keep as a `former` name instead of deprecating |
| `derive: <rule id>` | a derivation also runs on this value (`biblio_type_v1`, `reporting_code_from_year_v1`) |
| `confidence`, `qualifiers`, `null_values`, `when`, `rank` | as format 1; `when: {<col>: [values]}` limits emission; `rank` only in corrections |
| `geometry: true`, `represents`, `accuracy_m`, `crs` | a geometry statement from the staged geometry column |

### 6.5 Multi-statement emission

One row emits several statements or entities in four ways, all deterministic:

1. **A list of attributes** filled by one rule: `PRODUCTION: {map: [commodity_amount, product_form, recovered_grade],
   rule: production_items_v1, emit_key: item}` gives, for a memo of three items, nine statements on the row's activity
   with `emit_key` 1, 2, 3 and `of_term` the item's commodity.
2. **One line per column with an `emit_key`**: `Total_Ores_Prod` `AU`, `AG`, `CU` ... each a `commodity_amount` with
   its own `of_term` and `unit_from`; the unit columns are `part_of`.
3. **A route**: `VALUE: {map: {route_by: Observation Type, routes: {MINERALS: ore_mineral, ...}, default: ore_observation}}`
   sends each row to the attribute its type names.
4. **Row kinds** that create an entity and a relation (`row.kind: activity`), or a keyed entity (`relate`, `entity`).

### 6.6 Joins

```yaml
- {id, from: {table, cols}, to: {product?, table, cols}, normalise?: int | upper | ..., cardinality, null_values?, measured: {...}, note?}
```

A join is used by `subject: {join: ...}` and by `overlap`. It is executed and measured at every sync; a match rate
below `measured` is drift (SPEC-INGEST 5). L2's relationship discovery proposes joins; a mapping accepts them by
copying them here with the measured figures.

### 6.7 Text and extraction facets

A facet is `{mode: rule | infer | display, rule?, attributes?, publish?, note?}`. `rule` runs a registered rule and
writes `derived` statements with an evidence span; `infer` declares what a calibrated prompt may later read (SPEC-UOD
7; nothing runs until a prompt version and budget exist); `display` keeps the text as a `narrative` statement shown and
searched. `publish: false` keeps the text out of public views pending the owner's word. `facets_by_kind` lets one
column carry different facets per text kind (`Text`).

### 6.8 Checks

`checks: [<id>]` on a table binds checks from `rules.yaml`. A failing statement keeps its row: `rank` and
`confidence` change as the check's `on_fail` says, `reason` and `checks_failed` record it, and the completeness
report lists it. A check never deletes and never changes another statement.

### 6.9 Compatibility with format 1

A format-1 file (`fields`, `maps`, `constants`, `xref`) keeps running through `transform.silver_table` as now. A
format-2 namespace with `legacy_mapping:` names the format-1 file that is its compatibility oracle (section 9.1).

### 6.10 Corrections

`catalog/pins/corrections.yaml`:

```yaml
- id: c0001
  subject: au_qld_minocc:578045          # or a record_id
  attribute: depth_m
  value: {q_value: null}                 # or the corrected value in the attribute's value family
  reason: "..."                          # required, with the evidence read
  author: ama:<who>
  date: 2026-12-13
```

Applied at mapping time as a `preferred` statement with provenance `derived`, basis `correction:<id>`; the publisher's
competing statements become `deprecated` with `reason: correction:<id>`. No correction is needed for Queensland now:
the Albion depth is handled by a check, which generalises.

### 6.11 Worked examples

The three Queensland files are the worked examples; the shapes worth reading are `Location` (a site table with
overlap), `Workings` (13 columns, one working type each), `Production` (a memo of items), `Total_Ores_Prod`
(per-metal columns with unit columns), `Text` (grouped rows with facets per kind), `Biblio` (a link table whose
columns describe the document), `Tenure` (a keyed entity plus two relations), `AbandonedMines/44` (statements on
another layer's workings through a join) and the `minocc_site` template (one spec for eleven layers).

## 7. Queensland

### 7.1 Products and tables

| Product | Tables | Disposition |
|---|---|---|
| `au_qld_minocc_db` (April 2017 database, 19 tables) | all 19 | `map`; 242 columns, every one with a disposition |
| `au_qld_miningresources` | 12 | `map` (today's `au_qld_minocc`) |
| | 2, 101, 102, 103, 104, 105 (coal) | `map` to sites in namespace `au_qld_coal` (407 rows, 406 sites, attach-only) |
| | 14, 15, 16, 17 | `staged_only`: subsets of 12 by status (747 + 105 + 15,317 + 5,209 = 21,378 = layer 12 less 2 with no status; `subset_union_v1`) |
| | 19 petroleum | `staged_only`: out of scope (456; 0 shared site numbers) |
| | 6 to 10, 202 to 205 (KRA) | `staged_only`: extractive-resource planning lines and polygons, not sites |
| `au_qld_abandonedmines` | 45 | `map` (today's `au_qld_mineopenings`) |
| | 62, 63, 65, 70, 75, 85, 90, 95, 105, 110 | `map` to workings (275 + 8,345 + 3,090 new) |
| | 44, 60 | `map` to statements on layer-45 workings (vent construction 1,019 of 1,026 matched; remediation outlines 328 of 333) |
| | 14, 25 | `map` to places (99 program sites, 2 urban remediation areas) |

### 7.2 The 2017 database and the live layer

- **Join** on site number (`Location.SITE_NO` = layer 12 `site_no`, as integers): 21,281 matched; 9 only in 2017;
  99 only live.
- **Subjects.** Matched rows describe `au_qld_minocc:<n>`. The 9 sites only in 2017 become `au_qld_minocc_db:<n>`
  (attach-only, priority 22, `in_current_release = false`, alias `same_as au_qld_minocc:<n>`). Child rows of sites in
  neither (Biblio 2,756 rows, Company reports 818, Workings 1) keep their relations, unresolved (`no_subject`).
- **Who wins.** For the attributes both carry (name, status, exploration status, size, position, commodities, main
  commodity, work extent and its dimensions, comments, locality, record date), the live layer (precedence 1) wins.
  A 2017 statement equal to the live one stays `normal` (corroboration; same publisher, so counted once, SPEC-UOD
  4.3); a different one is `deprecated` with `superseded:au_qld_miningresources/12`, except names, which become
  `former` names (102 sites). Measured agreement: names 21,179, status 21,214, size 21,265, accuracy 21,230,
  position within 10 m 21,216, exploration status 20,990, work extent 21,280, comments 21,277, main commodity 21,270
  of 21,281.
- **Only in 2017** (17 tables of statements, activities, measures, documents, parties, tenures): `normal`, no
  competitor.
- **Nothing double counted.** (a) One value per attribute per site in every view (3.2). (b) `Total_Ores_Prod` and
  `Total_Alluvial_Prod` are `SUMMARY_TOTAL` activities, never summed (`period_type.summable = false`); they equal the
  sums of `Production` (gold 2,428 of 2,428, ore 3,367 of 3,379, copper 738 of 739; `totals_reconcile_v1`). (c)
  `Workings` counts are stated presence; positioned openings are workings; the workings view shows both and never adds
  one to the other. (d) A BR document cited by many sites is one document. (e) Layers 14 to 17 are not mapped. (f) A
  site in two coal layers is one site record. (g) Product forms of one commodity (gold bullion and gold fine) are never
  added together (`production_total_v1`).

### 7.3 Code lists

Every code list mapped is exhaustive against the profile; the crosswalk files carry the counts (section 5.2), and
the mapping files carry the value counts of every coded column in comments or `profile:` blocks.

### 7.4 Text

Every free-text column is a `text` line with facets. The `Text` table (51,978 rows, 35,794 texts after
`text_join_v1`):

| Publisher kind | Rows | Can yield | Mode now |
|---|---:|---|---|
| MINERAL OCCURRENCE REMARKS | 27,113 | depth (758 rows have a phrase), workings present and counts, discovery and working years (228 rows name a discovery year), minerals, form | rule `depth_phrase_v1`; infer the rest; display |
| OLD MINING TENURE INFORMATION | 7,308 | historic titles (14,057 references in 7,048 rows, 96.4 %) | rule `old_tenure_v1`; display |
| LOCATION ACCURACY (MINOCC) | 5,150 | location method and accuracy (3,789), not field checked (461) | rule `location_note_v1`; display |
| SUMMARY COMMENTS | 2,743 | operator, production and resource notes, exploration results | infer; display |
| OTHER REMARKS | 1,733 | depth (40), hazards, workings | rule `depth_phrase_v1`; infer; display |
| HISTORIC MINING FIELD | 1,318 | mining field (163 names) | rule `mining_field_v1` |
| MINE WORKINGS COMMENTS | 1,316 | depth (170), workings, condition | rule `depth_phrase_v1`; infer; display |
| WEB PAGE ADDRESS | 1,182 | web link (1,082 URLs) | rule `url_v1` |
| HISTORICAL INFORMATION ABOUT SITE | 984 | depth (29), discovery year (56), working years, operator | rule `depth_phrase_v1`; infer; display |
| ABSTRACT/SUMMARY OF SITE | 945 | minerals, host rock | infer; display |
| GENERAL SITE COMMENTS | 667 | field checked, hazards | infer; display |
| VEGETATION AT SITE | 361 | | display |
| TOPOGRAPHY AT SITE | 358 | | display |
| SKETCH MADE AT SITE | 212 | | display |
| PERSONAL NOTES | 130 | | display, `publish: false` |
| DEPOSIT OWNERSHIP DETAILS/OWNERSHIP HISTORY | 112 | owner | infer; display |
| SITE PHOTOGRAPH DETAILS | 110 | | display |
| OTHER COMMENTS | 67 | | display |
| GEOLOGICALLY SIGNIFICANT SITE | 61 | | display |
| FAUNA | 31 | | display |
| STREAM NAME | 19 | drainage place | rule (`mining_field_v1`, place kind DRAINAGE) |
| GPS PARAMETERS | 13 | | display |
| BIOLOGICAL FEATURES AT SITE | 11 | | display |
| GRID REFERENCE (6 FIGURE OR YARD) | 8 | | display |
| SUMMARY OF AREA | 7 | | display |
| PRE-REGMAP NOTEBOOK REFERENCE | 6 | | display |
| PROJECT NAME | 3 | | display |
| DRAINAGE SYSTEM NAME | 2 | drainage place | rule |
| MAP DETAILS | 2 | | display |
| PROPOSED EXPANSION | 2 | | display |
| ABORIGINAL SIGNIFICANT SITE | 1 | | display, `publish: false` |
| AUGER HOLE LOG | 1 | | display |
| DEVELOPMENT POTENTIAL | 1 | | display |
| REGMAP SITE CROSS-REFERENCE | 1 | | display |

Other free-text columns: `WORK_EXTENT` (rule `dimensions_v1`, as today), `WORK_EXTENT_COMMENTS` and layer 12
`work_extent_comments` (rule `depth_phrase_v1`; infer workings), `LOCALITY`/`site_locality` (display), every
`COMMENTS` column (display; `MineHist` comments also `depth_phrase_v1`), `Ore Mineralogy` (infer minerals; 358
distinct mineral words: the first candidate for the M4 compiler), `Biblio` fields (document statements).

Rules added, each with its version and measured coverage in `rules.yaml`: `production_items_v1` (6,922 of 6,924
non-blank memos, 8,396 items), `ore_amount_v1`, `production_date_v1` (1,006 placeholder starts and 571 placeholder
ends nulled: Access dates before 1900-01-01), `resource_ore_v1` (category on 1,467 of 1,467), `resource_items_v1`,
`commodity_list_v1`, `size_band_v1`, `location_note_v1`, `old_tenure_v1`, `mining_field_v1`, `url_v1`,
`depth_phrase_v1` (156 sites gain a depth), `text_join_v1`, `working_flag_v1` (37,467 cells, 0 unhandled),
`host_rock_split_v1` (0 malformed), `doc_ref_v1`, `tenure_ref_v1`, `biblio_type_v1` (81 % of 7,013 documents typed),
`party_kind_v1`, `name_key_v1`, `name_fold_v1`, `reporting_code_from_year_v1`, and the view derivations
`primary_commodity_v1`, `working_types_v1`, `worked_years_v1`, `production_total_v1`,
`has_production_from_activities_v1`.

### 7.5 The two known faults

**Primary commodity.** Today a site page's title takes the publisher's primary commodity when it is among the site's
commodities, and its prose takes the alphabetically first by name; they differ on 2,902 sites (2,516 in Queensland),
all with a publisher primary. In the model `primary_commodity` is one core column computed once by
`primary_commodity_v1` (the title's rule), and every renderer reads it; the other commodities follow in (name, code)
order. `primary_commodity_code` (gold) is unchanged. Effect: the prose of the 2,902 pages names the same commodity
as their titles; no title changes.

**Depth.** `depth_consistency_v1` fails a depth of 1,500 m or more, or one of 500 m or more that is over ten times
the largest other stated dimension when that dimension is at least 10 m, unless another record or a linked working
corroborates it within 25 %. On all silver (13,125 depths) it fails exactly one: Albion (`au_qld_minocc:578045`,
115 m long, 15 m wide, 2,015 m deep). The statement is deprecated, so gold `depth_m` for `AMA-A64E6TW247` becomes
unknown (length and width stay). A size-class trigger was measured and rejected: it also catches six Charters Towers
shafts of 600 to 809 m whose depths are plausible.

## 8. Reference records

### 8.1 Rule

For each product: every value of every coded column mapped (one record each); every working type; one record per
value shape each extraction rule handles and one it does not; one per check outcome; the known faults; one per oddity
(a site in one release only, a name changed between releases, a repeated key, a placeholder date, a geometry the
server withholds). The smallest key showing the case is chosen, so the selection is deterministic. A record whose
case disappears upstream is reported as upstream change and replaced by the next smallest key.

### 8.2 Queensland

`catalog/reference/au_qld.yaml` lists 163 records by product, table and key, with the case and rule each covers
(102 from the database, 38 from MiningResources, 23 from AbandonedMines), including Albion in both releases. The file
holds keys only; L3b writes, per record, the staged input and the expected statements, relations and view values at
the current rule versions (Queensland data is CC BY 4.0, so inputs are stored as text).

## 9. Views

### 9.1 Gold sites and features, column for column

Gold is produced by today's `gold.py` from a **compatibility silver** compiled from statements. For a namespace with
a `legacy_mapping`, a test asserts that the compiled compatibility silver equals what `transform.silver_table` gives
from the same staged rows under the format-1 file (stage A). Sources not yet re-expressed pass their format-1 silver
through unchanged.

| Gold sites column | From |
|---|---|
| `ama_id` | `gold.ama_id(anchor_site_uid)`, unchanged |
| `name` | silver `name`: the subject's `name` statement with `n_kind = preferred` that competes first (3.2); gold first known by (priority, site_uid) |
| `alt_names` | silver `alt_names`: names with `n_kind` alias, former or local, sorted; gold union |
| `status` | silver `status`: the `status` term, `UNKNOWN` when none; gold first non-UNKNOWN |
| `is_legacy` | status in `schema.LEGACY_STATUS` |
| `working_type` | silver `working_type`: as each format-1 mapping gives it (QLD: none); gold first known |
| `commodity_codes` | silver: sorted distinct `term_source_code` (upper) of `commodity_codes` statements; gold union |
| `primary_commodity_code` | silver: `primary_commodity_code` statement (upper); gold first known |
| `lon`, `lat`, `coord_accuracy_m` | anchor's compat lon and lat (layer 12 `longitude`, `latitude` fields as today) and its `g_accuracy_m` |
| `discovery_year` | silver `discovery_year` (year of `t_from`); gold min |
| `has_production` | silver: `has_production` statement, source or derived; gold max |
| `depth_m`, `length_m`, `width_m` | silver: the competing (non-deprecated) statement's `q_si`; gold max |
| `description` | silver: the `description` text statement; gold first known |
| `country`, `admin1` | catalogue, anchor (as today) |
| `anchor_site_uid`, `member_count`, `sources`, `licences` | resolution members (as today) |
| companions | `attributes.site_companions` reading each statement's provenance, confidence and basis (as today from silver) |

| Gold features column | From |
|---|---|
| `feature_uid`, `source_id`, `native_id` | the working's identity (legacy for layer 45; namespace and native id for new layers) |
| `ama_id`, `link_rule`, `link_distance_m` | `gold.link_features` unchanged; `site_native_ref` from the working's `site_working` relation with `link_rule: ref` |
| `feature_type` | layer 45: the format-1 map (unchanged); new layers: the `working_type` term's compat value: SHAFT, INCLINE, WINZE, RAISE → SHAFT; ADIT, PORTAL, TUNNEL → ADIT; DECLINE → DECLINE; PIT → PIT; OPEN_CUT, OPEN_PIT → OPEN_CUT; DUMP, MULLOCK, STOCKPILE → DUMP; TAILINGS → TAILINGS; COSTEAN, TRENCH → COSTEAN; SUBSIDENCE → SUBSIDENCE; everything else OTHER |
| `feature_type_raw`, `condition_raw`, `hazard_raw` | `original` of the working_type and remediation statements |
| `remediation_status` | the term's `compat` |
| `depth_m`, `depth_min_m`, `depth_max_m` | `q_si`, `q_si_min`, `q_si_max` of the depth statement |
| `lon`, `lat`, `coord_crs_src`, `country`, `admin1`, `licence` | core geometry point (centroid for an outline), catalogue |

**Resolution input is frozen.** `gold.resolve` reads a *matching* silver that is the stage-A compatibility silver
(today's inputs exactly; section 10); `gold.survive` reads the *full* compatibility silver (stage A plus enrichment).
New inputs to matching (former names, coal sites, the 2017-only sites) wait for a measured resolution diff (M4), except
through attach-only namespaces.

### 9.2 New site columns

Appended to gold sites after today's columns (a SCHEMA_VERSION bump, additive): `primary_commodity`, `site_kind`,
`commodity_symbols`, `commodity_groups`, `working_types`, `working_realms`, `size_class`, `size_basis`, `era`
(SPEC-ONTOLOGY 7, unchanged design), `exploration_status`, `first_worked_year`, `last_worked_year`, `has_resource`,
`document_count`, `host_lithology` (list), `deposit_model` (list), each with SPEC-UOD companions.

### 9.3 Related views

All keyed by `ama_id` and partitioned like gold sites (country/admin1), sorted by (`ama_id`, id):

| View | Columns |
|---|---|
| `activities` | ama_id, activity_id, activity_type, period_type, t_from, t_to, t_precision, ore_type, ore_amount_t, ore_amount_m3, commodity, product_form, amount, unit, amount_si, recovered_grade, grade_unit, summary_of, rank, provenance, confidence, source_id, record_id |
| `measures` | ama_id, measure_id, category, reporting_code, as_at_year, deposit_part, ore_tonnage_t, commodity, amount, unit, amount_si, grade, grade_unit, document_id, provenance, confidence, source_id, record_id |
| `documents` | ama_id, document_id, system, native_ref, document_type, title, year, authors, citation_source, url, role, licence |
| `parties` | ama_id, party_id, name (null when withheld), party_kind, role, valid_from, valid_to, via (`tenure` or `activity`), tenure_id |
| `workings_summary` | ama_id, working_type, realm, stated_presence (PRESENT/ABSENT/UNKNOWN), stated_count, positioned_count (linked workings by ref), positioned_count_nearest, min_depth_m, max_depth_m, remediated_count |

Commodity rows in `activities` and `measures` are one row per (activity or measure, emit key): no amount is
flattened or summed at ingestion. Site figures (production totals, greatest depth, counts) are derivations over these.

### 9.4 Acceptance test

1. **Stage A (reproduction).** With only layer 12 and layer 45 re-expressed, the compatibility silver equals today's
   silver for `au_qld_minocc` and `au_qld_mineopenings` byte for byte, and gold sites, members and features equal the
   committed files except the listed corrections: Albion `depth_m` (and its companions) becomes unknown.
2. **Stage B (enrichment).** With all three products mapped, for every existing gold site and every existing column:
   the value is unchanged; or it was unknown (null, empty list, UNKNOWN) and is now filled (counted per column, by
   source, and listed in the pull request); or it is in the correction list. Existing `ama_id`, members of existing
   sites and `feature_uid` values are unchanged. New sites and features are reported separately.
3. Contracts 6, 7, 8 and 11 of SPEC-INGEST 13 pass; the record ledger balances for every Queensland table.

Expected stage-B fills on Queensland sites: `has_production` 0 → 5,136 sites true; `depth_m` +156 (from text, derived,
confidence 0.6 times the line's); `alt_names` 102 sites gain a former name.

## 10. Resolution inputs

What `gold.py` reads today, and where it comes from in the model:

| Today | Used by | New source |
|---|---|---|
| silver `site_uid`, `source_id`, `lon`, `lat` (rows with coordinates) | candidate pairs, clustering, attach | stage-A compat silver: site core (site_uid, namespace as source_id, compat lon/lat) |
| silver `name`, `alt_names` | `normalised_names` (today's normalisation, unchanged) | stage-A compat silver: preferred name; alt names as the format-1 mapping gives them (none for QLD) |
| silver `commodity_codes` | the shared-commodity condition of `NAME_GEO_RULES` | stage-A compat silver |
| silver `admin1` | the cross-region guard | catalogue (unchanged) |
| catalogue `priority`, `admin1` (regional or national), `attach_only` | anchors, guards, attach pass | `catalog/sources/au.yaml` plus the new entries `au_qld_coal` (21, attach-only) and `au_qld_minocc_db` (22, attach-only), and new feature sources |
| mapping `xref:` fields over bronze | `xref` edges | unchanged for format-1 sources; a format-2 `relate` with relation `site_site` role `same_as` to another namespace becomes an xref edge (none in QLD) |
| `catalog/pins/merges.yaml` | pins | unchanged |
| silver columns read by `survive` (every value column of gold attributes, companions, `admin1_reported`) | survivorship | full compat silver |
| gold sites and members, catalogue `site_ref_source` | `link_features` | unchanged; `site_native_ref` from `site_working` relations with `link_rule: ref` |

## 11. Decisions

| # | Decision | Alternatives | Why |
|---|---|---|---|
| M1 | Registry in `catalog/model/`, folded into the one registry by L3b | edit `attributes.yaml` now | an edit now breaks the committed `attributes.json` contract and the vocabulary loader; L3a may not touch gold |
| M2 | Keyed entities for documents, parties, tenures, places; row entities for activities and measures | one entity per row everywhere | 62,045 Biblio rows are 7,013 documents; parties and titles recur |
| M3 | Live layer wins over the 2017 release on overlap; equal 2017 values corroborate (once), different ones are deprecated, old names become former names | union; newest replaces and drops | keeps what the publisher said in 2017 and shows change without double counting |
| M4 | New site namespaces attach-only; the 9 2017-only sites get their own source id | ordinary members; drop them | no existing `ama_id` can change; nothing dropped |
| M5 | Publisher totals kept as `SUMMARY_TOTAL` activities, never summed | exclude; replace the rows | they are publisher evidence and a check (2,428 of 2,428 agree) |
| M6 | `Workings` columns are site statements (presence, count per type), not workings | workings without positions | a count is not a located feature (SPEC-INGEST 14) |
| M7 | Resources keep their stated CRIRSCO category; code NOT_STATED, PRE_CODE before 1989 | `unclassified` (SPEC-INGEST 14 said no category was given) | the data states the category on 1,467 of 1,467 rows |
| M8 | Compatibility silver from statements, checked against the format-1 run | build gold from statements directly | reproduces gold through unchanged code; the format-1 run is the oracle |
| M9 | Matching inputs frozen at stage A; survivorship reads enrichment | widen matching now | new names would move merges and ids before a reviewed diff |
| M10 | Depth check by absolute and dimension-ratio triggers with corroboration | size-class trigger; a correction pin | measured: one failure (Albion) and no plausible deep shaft caught |
| M11 | One `primary_commodity` column, title's rule | prose's rule (alphabetical) | the publisher's main commodity is evidence; alphabetical order is not |
| M12 | Source-coded terms for geology lists | invent vocabularies now; copy CGI lists | CGI licences unconfirmed; source-coded terms facet now and crosswalk later |
| M13 | Persons withheld from public views by `party_kind_v1` | publish all names; drop persons | 959 tenure-holder rows read as surnames; WA precedent (SPEC-INGEST 14) |
| M14 | PERSONAL NOTES and ABORIGINAL SIGNIFICANT SITE texts `publish: false` | publish | field staff notes and cultural information; **for the owner** |
| M15 | Layers 14 to 17 `staged_only` with a union check | map them | they are filtered views of layer 12 |
| M16 | Petroleum and KRA layers `staged_only` | map as sites or places | outside the atlas's scope; KRA areas may become a place layer later |
| M17 | `_ord` (publisher row order) required from staging (section 2.4) | sort by content | order carries meaning for split texts; no sequence column exists. L2 as merged (#66) keeps none: L3b step 0 adds it |

**Decided by the lead (2026-12-13):** M14 stands: both text kinds are withheld, and cultural information is never
published (D31). The 9 sites only in the 2017 release and the coal sites appear in public views as designed
(attach-only, marked).

## 12. Coverage forecast (Queensland, computed from the data)

Sites are the 21,380 gold sites with a Queensland MINOCC member. "Today" is committed gold; "after" counts what the
views will hold once L3b is built, from the profile (method: the queries of this session over the staged tables and the
bronze, matching `SITE_NO` to layer 12).

| Measure | Today | After |
|---|---:|---:|
| Sites with a depth | 10,340 | 10,495 (+156 from text, −1 Albion) |
| Sites with any working type stated | 0 (site level) | 15,552 |
| with shafts / adits / open cuts / underground / pits / trenches | 0 | 9,398 / 1,688 / 3,215 / 4,271 / 9,335 / 4,453 |
| with stopes / declines / inclines / dredging / surface workings | 0 | 409 / 221 / 166 / 1,580 / 1,778 |
| Sites with linked positioned workings (any rule) | 1,613 | 1,613 + up to 422 by reference from the new layers (1,647 by reference in total, before nearest links) |
| Sites with production records | 0 (has_production null) | 5,238; 5,136 with an amount (`has_production` true) |
| Sites with mining periods | 0 | 4,199 |
| Sites with resource or reserve estimates | 0 | 817 (1,466 estimates) |
| Sites with references | 0 | 18,569 (BR citations 15,740; company reports 10,756) |
| Report links (company report numbers) | 0 | 8,305 distinct CRs over 10,756 sites |
| Sites with host rock | 0 | 19,946 |
| Sites with a deposit model (general / detailed) | 0 | 17,496 / 15,366 |
| Sites with a mineralisation age | 0 | 11,647 |
| Sites with explorer companies / tenure holders | 0 | 4,206 / 2,623 |
| Sites with narrative text | 0 (description only) | 18,804 |
| New sites | | 406 coal (attach-only); 9 from the 2017 release only |
| New workings | | 11,710 (8,345 underground points, 275 outlines, 3,090 abandoned-mine features) |

## 13. What is verified and what is not

Verified in this session: the zip's hash and the 19 table counts; every column profile and code list above; the
joins and match rates; the rule coverages in `rules.yaml`; every crosswalk object term against its vocabulary; every
mapping column against the staged column list (database by mdbtools, services by `?f=json`); the 2,902-site commodity
fault through `sitepages.Atlas`; `pytest tests/test_ontology.py tests/test_uod_contract.py`.

Not verified: the order of `Text` chunks in 715 groups that are not contiguous in the export; the meaning of ERMS
references, `MF`, `ME`, `MFS`, `CPA`, `NTR` tenure prefixes, `MSD` and `CM` units, `INSITU`, `MINE_LIFE`; whether
AbandonedMines layer 63 (8,345 rows) is the geometry of the 8,345 layer-45 openings the server cannot return; layer
62's `ftr_rehab` code 0; the GSQ report URL pattern for CR numbers (resolved by DS1); the `vl` size suffix; that mdbtools' `-T` datetime
format is what L2 uses (with `-D` the Access DateTime columns print two-digit years).
