# Harmonising sites to the ontology (roadmap A1.4)

> **Removed paths.** References to `src/ama`, `data/`, `tests/test_*.py` and `docs/SPEC*.md` name AMA files removed in D166; read them at tag `ama-final`.

**Status:** design, proposed (2026-12-13). Nothing here is built. The DECISIONS entry is proposed in
section 12 and numbered by the lead. Every number below was measured on the committed data at
`4a27aa0` (12 sources, 148,106 silver rows, 136,563 gold sites) by
[`ontology-proposed/reference.py`](ontology-proposed/reference.py). That script reads only the
proposed files and the committed Parquet, so anyone can re-run it.

**Follows from [SPEC-UOD.md](SPEC-UOD.md)** (D77, the universe of discourse and the value model).
The rules, tables and counts below stand. What SPEC-UOD changes in how they are built: every column
here is an attribute in `catalog/ontology/attributes.yaml`; each `harmonise` rule is `source` when it
reads a field whose meaning is the attribute (class, commodity and size maps) and `derived` when it
reaches the value through other evidence (the quarry rule, name-token rules, era from a year), and
derived rules are registered in `catalog/ontology/derivations.yaml`; an `UNKNOWN` output is the
`unknown` state with confidence 0; build steps B2 and B3 write the provenance, confidence, basis and
member companions from the start (SPEC-UOD section 12, step U2, after U1); section 7's survivorship is
SPEC-UOD section 5.3; `ontology.json` (section 8) is produced together with `coverage.json`.

**Extended the same day** at the lead's request, following D74 (several interest scales, among them
`workings`, which ranks sites by explorable underground workings). Section 6A adds a `working_type`
harmonisation that separates underground from surface workings, and reports which sources carry depth
or extent. Scoring stays with A2.

**Builds on, does not replace:**

- SPEC section 6.3, the universe of discourse in `catalog/ontology/`. `site_kind`, `size_class`,
  `mining_era` and `commodity` already exist there. This design adds terms to them, never renames
  or repurposes one, and adds one vocabulary, `commodity_group`.
- DELEGATION task O1 (the `commodity_symbols` column, per-source commodity maps, kind maps,
  "every map produces only ontology terms"). A1.4 is O1, specified exactly.
- SPEC-INTEREST section 2 lists `site_kind`, `size_class`, `size_class_raw` and `size_basis` among the
  interest inputs. A1.4 delivers those four. `production_raw`, `depth_m` and `extent_raw` stay with
  A1.8. The kind list there (`mine | deposit | prospect | occurrence | infrastructure | other`) is
  superseded by `site_kind` version 2 (section 3).

Proposed files, not read by any code or test until a build step copies them into `catalog/`:

| File | What |
|---|---|
| [`ontology-proposed/ontology/site_kind.yaml`](ontology-proposed/ontology/site_kind.yaml) | version 2: adds QUARRY, WORKINGS, AREA and a `worked` flag |
| [`ontology-proposed/ontology/commodity.yaml`](ontology-proposed/ontology/commodity.yaml) | version 2: `group` and `aliases` on every term, 8 new terms, `compound_aliases` |
| [`ontology-proposed/ontology/commodity_group.yaml`](ontology-proposed/ontology/commodity_group.yaml) | new: 10 groups |
| [`ontology-proposed/ontology/mining_era.yaml`](ontology-proposed/ontology/mining_era.yaml) | version 2: year bounds |
| [`ontology-proposed/ontology/size_class.yaml`](ontology-proposed/ontology/size_class.yaml) | unchanged apart from `version: 1` |
| [`ontology-proposed/ontology/working_type.yaml`](ontology-proposed/ontology/working_type.yaml) | version 2: a `realm` on every term, 5 new terms |
| [`ontology-proposed/ontology/working_realm.yaml`](ontology-proposed/ontology/working_realm.yaml) | new: UNDERGROUND, SURFACE, INFRASTRUCTURE, EXPLORATION, OTHER |
| [`ontology-proposed/mappings/<source>.yaml`](ontology-proposed/mappings/) | one per source: the `harmonise:` block, plus the `size_class_raw` field line for the six sources that have a size field |
| [`ontology-proposed/commodity-tokens.md`](ontology-proposed/commodity-tokens.md) | every commodity token of every source, with its count and term |
| [`ontology-proposed/reference.py`](ontology-proposed/reference.py) | the algorithm in plain Python, and the script that prints the acceptance tables |

## 0. Judgement calls for the lead to confirm

Each call is a reviewed judgement, not a fact. Where a call moves a lot of rows, the count is given.

| # | Call | Rows affected |
|---|---|---|
| J1 | `site_kind` gains **QUARRY, WORKINGS, AREA**. Processing plants become TREATMENT, not INFRASTRUCTURE | 10,803 / 2,942 / 1,115 gold sites |
| J2 | **Quarry rule:** a row whose rule gives MINE and whose only commodity group is CONSTRUCTION becomes QUARRY | 7,940 silver rows (2,863 more are QUARRY directly from the source) |
| J3 | **Worked status beats a geological class.** SA's `mindep_class_code` and TAS's "Mineral Occurrence" describe geology, so a row the source marks as worked (operation type, or a status such as Abandoned or Ceased) is MINE, QUARRY or WORKINGS. SA's "Not worked" and "Exploration" always keep the class | SA: 4,765 of 7,302 OCCURRENCE rows are worked; TAS: 32 |
| J4 | GA occurrences `project` → PROSPECT | 349 |
| J5 | NSW: `never worked` → PROSPECT; `pending approval` → DEPOSIT; a blank status → UNKNOWN, not MINE (the layer also holds prospects) | 336 / 81 / 3,123 |
| J6 | NT `Historical workings` → MINE, not WORKINGS (NT does not grade minor workings) | 593 |
| J7 | QLD: the mine status (`mine_status`) beats the exposure type, except for quarries, minor workings, dumps, dams, tailings and processing plants. An occurrence with an exploration exposure (prospect, pit, costean, trench) is a PROSPECT | QLD table in Appendix A |
| J8 | TAS "Mine or Prospect" with status Unknown or blank → UNKNOWN; "Area of alluvial workings" → WORKINGS whatever its status | 418 / 745 |
| J9 | **Gold `site_kind` survivorship** is the first non-UNKNOWN value in priority order, the same as `status`. The alternative, a "most worked" ladder, differs on 608 sites (section 7) | 608 |
| J10 | **10 commodity groups** instead of the 7 Quinten categories that SPEC-UX section 4 cites: PRECIOUS, BASE, FERROUS, TECH, MINERAL_SANDS, ENERGY, GEMSTONES, INDUSTRIAL, CONSTRUCTION, OTHER | all |
| J11 | **Normalisation principle:** an ore, mineral or oxide maps to the element or product it is mined for (hematite, magnetite and iron ore → FE; monazite and xenotime → REE; leucoxene → TI; beryl → BE; U3O8 → U). The exception is where the vocabulary already has a mineral term (ilmenite, rutile, zircon, bauxite, kaolin, barite and others) | all |
| J12 | **A new commodity term needs more than 50 token occurrences across all sources and no existing term that fits.** That gives 8 new terms: PGE, HMS, DIMSTONE, STONE, GARNET, JADE, OCHRE, RB. Everything rarer goes to OTHER (peat 45, wollastonite 39, cesium 41) | 491 tokens to OTHER in all |
| J13 | Group placement: limestone, dolomite and clay go in CONSTRUCTION; bauxite and aluminium in BASE; V, W and Mo in FERROUS; Sb, Bi, As and Hg in BASE; Ti and zircon in MINERAL_SANDS | see section 4.4 |
| J14 | WA records non-mineral products (power, water, ammonia, urea, timber and others) on infrastructure rows. These are ignored, not counted as OTHER | 454 tokens |
| J15 | **Codes with no published code list** are resolved from each source's own context: the paired name where the source gives one, otherwise WA's `commodity` and `target_com` groups. Low confidence: WA `ST`, `SPN`, `GSP`, `MGSNI`, `TTL`, `GRU`, `DIG`, `GDL`, `STO`, `FROC`, `CA`, `CARB`; QLD `BTM`, `RM`, `BR`, `LZL`, `SP`, `GS`, `OLN`. These are all under 60 tokens; uncertain ones go to OTHER or to the broad term | 114 tokens |
| J16 | **Size ladder:** TAS "Very large: greater than 10 000 000 t" → 5, which is 102 rows (QLD has only 8 GIANT); VIC `size_cat` MAJOR → 4 (VIC grades no 5); NT Large → 4; VIC mineral points Minor Deposit → 2 and Occurrence → 1; QLD uses `deposit_size`, not `main_occur_size` | section 5 |
| J17 | **Era comes only from `discovery_year`**, which only SA has. Era is null elsewhere: MineView `startDate` and `endDate`, QLD `date_recorded` and TAS `STATUS_DATE` are record dates, not mining dates. The bounds settle Quinten's overlapping descriptions at 1945 | 5,963 silver rows |
| J18 | **Working realm.** Every `working_type` term gets a `realm` that follows its existing `group`, with two exceptions. TAILINGS is SURFACE, as the D74 tier texts treat tailings as a surface working. DRILLHOLE is EXPLORATION. The new SUBSIDENCE term (for the feature layer's type) is UNDERGROUND, because it marks voids below | section 6A |
| J19 | **Which raw values are workings.** QLD exposure types that describe a natural exposure (outcrop, float, creek, ridge, soil and others), or that only say MINE or PROSPECT, give no working type. WA targets, outcrops, environment and "Unspecified" give none. TAS has no working field, so its class gives ALLUVIAL and TAILINGS. Generic values get new terms: SA `UG` and NT "Underground" become UNDERGROUND_UNSPECIFIED; NT "Surface" and QLD "EXCAVATION (UNSPECIFIED)" become SURFACE_UNSPECIFIED | QLD: 1,838 of 21,378 rows give a working type |
| J20 | **NT `DEPTH`, `LENGTH` and `WIDTH` are not used as working dimensions.** 266 of the 752 rows with a DEPTH are unworked occurrences, so they read as orebody dimensions. They are left alone until the publisher's field definition is read | 752 / 1,503 / 1,436 |
| J21 | **Depth and extent columns stay in A1.8**, as SPEC-INTEREST assigns them. A1.4 reports only where the evidence is (section 6A.3) | n/a |

## 1. Scope, and what must not change

A1.4 adds harmonised **kind, commodity, working type, size and era** to silver and gold. Nothing else changes:

- Existing silver and gold columns, `ama_id`s, `site_members` and the resolver are untouched. Nothing
  added here is read by matching, clustering or ids. `commodity_codes` stays as it is: `name_geo`
  reads it, so changing it could move ids.
- Existing pinned mapping lines are not edited. Each mapping gains a new top-level `harmonise:` block
  and, for six sources, one new `fields` line (`size_class_raw`). The existing coarse `working_type`
  column (the six-value enum) is kept as it is; the new `working_types` sits beside it.
- `tests/test_data_contract.py` needs **no edit**, and the design depends on that:
  - It checks that `fields` and `constants` targets are silver columns. `size_class_raw` becomes one.
  - It checks that `op: map` targets are in its fixed `ENUMS`. The harmonise block is not a `fields`
    entry and uses no `op`.
  - It checks that silver and gold schemas equal `schema.SILVER` and `schema.GOLD_SITES`. Both are
    updated in the same pull request as the data.
  - It checks the index's `sites`, `points` and `extent`. The new `ontology` key is extra.

Not in scope: production, depth, extent and interest (A1.8, A2); a primary commodity symbol (only QLD
and SA give a primary commodity); free-text parsing; any change to the site (Track B reads the new
columns and `ontology.json` when it is ready, under the additive contract).

## 2. Where it lives

**Vocabularies stay in `catalog/ontology/`** (SPEC section 6.3). From A1.4 every vocabulary file has an
integer `version`, bumped when terms are added; terms are never removed or renamed. Files changed
here get 2 (`site_kind`, `commodity`, `mining_era`, `working_type`). `commodity_group` and
`working_realm` are new at 1. Every other file
gets `version: 1`.

**A mapping references a vocabulary by name and version** in a new top-level block. The
proposed per-source blocks are complete; the builder copies them verbatim:

```yaml
harmonise:
  site_kind:
    vocabulary: site_kind
    vocabulary_version: 2        # the version the rules were reviewed against
    confidence: 0.8              # as for fields: from evidence; below 0.8 = judgement, say why
    pinned: false
    rules:                       # first match wins
      - {when: {site_class_raw: [Mine], working_type_raw: [Borrow Pit]}, then: QUARRY}
      - {when: {site_class_raw: [Mine]}, then: MINE}
  commodity:
    vocabulary: commodity
    vocabulary_version: 2
    from: commodity_codes        # or commodities_raw, with sep
    names: false                 # true: a token missing from `map` is looked up in names and aliases
    confidence: 0.8
    pinned: false
    map: {AU: AU, GVL: GRAVEL, POWER: ~, TANB2O5: [NB, TA]}
  size_class:                    # only sources with a size field
    vocabulary: size_class
    vocabulary_version: 1
    from: size_class_raw
    basis: deposit               # significance | deposit | mine
    confidence: 0.7
    pinned: false
    map: {GIANT: 5, LARGE: 4, MEDIUM: 3, SMALL: 2, VERY SMALL: 1}
  working_type:                  # ~ when the source has no working field
    vocabulary: working_type
    vocabulary_version: 2
    from: working_type_raw
    sep: ";"                     # only where one value lists several workings (VIC)
    confidence: 0.8
    pinned: false
    map: {Shaft: SHAFT, Adit: ADIT, Open cut: OPEN_CUT, Sluicing: SLUICE}
```

Rules read **silver columns only**: `site_class_raw`, `working_type_raw`, `status_raw`,
`commodity_codes`, `commodities_raw`, `size_class_raw`, `discovery_year`. So harmonisation is a pure
function of the silver row, computed in `transform.silver_table` after the existing mapping. A
`pinned: true` block may not be changed by an automated proposal, as for `fields`.

`ama.checks` reports, as DRIFT (not ERROR), any mapping whose `vocabulary_version` is lower than the
vocabulary's `version`. That means terms were added that the mapping has not been reviewed against.

## 3. Site kind

### 3.1 Terms (`site_kind` version 2)

| Term | Meaning | `worked` |
|---|---|---|
| MINE | a place where material was or is extracted | yes |
| QUARRY *(new)* | a mine or pit for construction materials: stone, gravel, sand, limestone, clay | yes |
| WORKINGS *(new)* | minor or informal extraction recorded as an area: diggings, alluvial and shallow workings, pits, dryblowing, scrapings | yes |
| TREATMENT | a mill, battery, smelter or processing site | yes |
| DEPOSIT | a defined body of mineralisation, with or without workings | no |
| PROSPECT | an explored target with no production | no |
| OCCURRENCE | a recorded showing of mineralisation | no |
| AREA *(new)* | a named field or area rather than a point: mineral field, resource area, extractive interest area | no |
| INFRASTRUCTURE | roads, dams, plant, dumps, tailings and other facilities recorded as rows | no |
| OTHER | drillholes, targets, observations and anything else that is not a site | no |
| UNKNOWN | the source does not say | no |

`worked` is a term attribute for later use, such as a default view of worked sites. Nothing in
A1.4 reads it.

### 3.2 Rule semantics (exact)

- A rule is `{when: {<silver column>: [<raw value>, ...], ...}, then: <term>}`. A row matches when, for
  every column named, the row's value is in the list. Values are compared exactly, as stored in silver
  (already trimmed, with empty strings null). `~` in a list matches null. A column the rule does not
  name matches anything. A rule must name at least one column.
- Rules are tried in order and the **first match wins**.
- **Exhaustive by test:** for every source, every distinct combination of the rule columns in the
  committed silver must match some rule (section 9). There is no catch-all; "the source does not say"
  is written as an explicit rule to UNKNOWN.
- At sync, a row that matches no rule gets UNKNOWN and is reported as DRIFT; `site_class_raw`,
  `working_type_raw` and `status_raw` keep the value.

### 3.3 Quarry rule (cross-source, after the per-source rules)

`if kind == MINE and commodity_groups is not empty and set(commodity_groups) <= {CONSTRUCTION}: kind = QUARRY`.
It moves 7,940 rows: TAS 2,958 (its "Construction" type), WA 3,347, SA 908, VIC 460, QLD 263 and NT 4.
2,863 rows are QUARRY directly from the source (SA operation type OQ, WA borrow pits, QLD quarries,
ACT open cut quarries).

### 3.4 Per-source rules, in short

The full rules are in each proposed mapping file. Appendix A lists every distinct raw combination
with its row count and term.

| Source | Reads | Rule, in words |
|---|---|---|
| `au_act_minocc` | `site_class_raw` | the class maps one to one; "Alluvial/Placer Mine" is MINE (the source says mine) |
| `au_nat_deposits` | `status_raw` | historic, operating, closed, care and maintenance → MINE; mineral deposit and every study stage → DEPOSIT |
| `au_nat_mineview` | `status_raw` | as `au_nat_deposits` |
| `au_nat_occurrences` | `site_class_raw` | deposit → DEPOSIT; project → PROSPECT (J4); mineralized zone → OCCURRENCE |
| `au_nsw_mineview` | `status_raw` | worked statuses → MINE; pending approval → DEPOSIT; identified prospect and never worked → PROSPECT; blank → UNKNOWN (J5) |
| `au_nt_modat` | `status_raw` | ceased mine and historical workings → MINE (J6); deposit; prospect; occurrence and show → OCCURRENCE |
| `au_qld_minocc` | `status_raw`, `working_type_raw` (exposure) | J7; processing plant → TREATMENT; dump, tailings, dam → INFRASTRUCTURE |
| `au_sa_mindep` | `site_class_raw`, `working_type_raw` (operation type), `status_raw` | treatment site → TREATMENT; not worked or exploration keeps the class; OQ → QUARRY; UG, PC → MINE; DG → WORKINGS; a worked status → MINE; then the class (J3) |
| `au_tas_minocc` | `site_class_raw`, `status_raw` | tailings → INFRASTRUCTURE; mineral field → AREA; alluvial workings → WORKINGS; worked status → MINE; prospect or new area → PROSPECT; occurrence statuses → OCCURRENCE; unknown → UNKNOWN (J8) |
| `au_vic_mineralp` | `site_class_raw` | major and minor deposit → DEPOSIT; occurrence; blank → UNKNOWN |
| `au_vic_minsite` | `site_class_raw` | production centre → MINE; extractive interest area and resource area → AREA; occurrence |
| `au_wa_minedex` | `site_class_raw`, `working_type_raw` (sub-type) | infrastructure → INFRASTRUCTURE, except processing plant → TREATMENT; a mine's heap leach pad → TREATMENT; its tailings, ponds, stockpiles and dumps → INFRASTRUCTURE; its borrow pits → QUARRY; its shallow workings, scrapings, dryblowing, costeans and dredging → WORKINGS; otherwise the class; target, geological observation and other → OTHER |

### 3.5 Result (silver rows)

| Source | Rows | MINE | QUARRY | WORKINGS | TREATMENT | DEPOSIT | PROSPECT | OCCURRENCE | AREA | INFRASTRUCTURE | OTHER | UNKNOWN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `au_act_minocc` | 76 | 20 | 31 |  |  | 1 | 19 | 5 |  |  |  |  |
| `au_nat_deposits` | 4,324 | 1,896 |  |  |  | 2,428 |  |  |  |  |  |  |
| `au_nat_mineview` | 2,553 | 2,286 |  |  |  | 267 |  |  |  |  |  |  |
| `au_nat_occurrences` | 17,399 |  |  |  |  | 6,062 | 349 | 10,988 |  |  |  |  |
| `au_nsw_mineview` | 13,811 | 9,348 |  |  |  | 81 | 1,259 |  |  |  |  | 3,123 |
| `au_nt_modat` | 3,461 | 930 | 4 |  |  | 319 | 36 | 2,172 |  |  |  |  |
| `au_qld_minocc` | 21,380 | 14,754 | 675 | 685 | 5 |  | 1,613 | 3,597 |  | 51 |  |  |
| `au_sa_mindep` | 8,801 | 2,390 | 2,906 | 403 | 27 | 264 | 258 | 2,537 |  |  |  | 16 |
| `au_tas_minocc` | 8,298 | 2,414 | 2,958 | 745 |  |  | 1,145 | 532 | 74 | 12 |  | 418 |
| `au_vic_mineralp` | 620 |  |  |  |  | 338 |  | 270 |  |  |  | 12 |
| `au_vic_minsite` | 18,794 | 16,656 | 460 |  |  |  |  | 632 | 1,046 |  |  |  |
| `au_wa_minedex` | 48,589 | 18,895 | 3,769 | 1,110 | 984 | 3,646 | 6,745 | 4,787 |  | 5,372 | 3,280 | 1 |

The residual UNKNOWN is 3,570 rows: NSW blank status 3,123, TAS 418, SA 16, VIC mineral points 12,
WA 1. Each comes from an explicit rule.

## 4. Commodities

### 4.1 Output

Two silver and gold columns:

- `commodity_symbols`: sorted, distinct terms of `commodity`.
- `commodity_groups`: sorted, distinct `group` of those terms.

`commodity_codes` (the source codes) is kept beside them, unchanged.

### 4.2 Vocabulary (`commodity` version 2, `commodity_group` version 1)

- **Groups.** Each commodity term has exactly one `group`. Quinten's `category` is kept for lineage only.

| Group | Label | Terms |
|---|---|---|
| PRECIOUS | Precious metals | AU AG PT PD RH IR RU OS **PGE** |
| BASE | Base and minor metals | CU ZN PB SN NI AL BAUX CD SB BI AS HG |
| FERROUS | Iron and alloy metals | FE MN CR W MO V |
| TECH | Battery, rare-earth and technology metals | LI CO GR **RB** REE SC Y LA CE PR ND SM EU GD TB DY HO ER TM YB LU GA GE IN TE SE NB TA BE RE |
| MINERAL_SANDS | Mineral sands | ZR TI ILMENITE RUTILE **HMS** |
| ENERGY | Energy | COAL U TH OIL GAS SHALE |
| GEMSTONES | Gemstones | GEMS OPAL SAPH RUBY EMER DIAM **JADE** |
| INDUSTRIAL | Industrial minerals | KAOL TALC MICA FLSP QTZ PHOS SALT GYPS BENT PERLITE VERM DIATO FLUOR BARITE MAGNESITE POTASH SULPHUR SILICA ASBESTOS MG **GARNET** **OCHRE** |
| CONSTRUCTION | Construction materials | SAND GRAVEL LIME DOLO CLAY **STONE** **DIMSTONE** |
| OTHER | Other or unknown | OTHER UNKNOWN |

  New terms are in bold (J12). STONE is "construction stone and aggregate": crushed or broken rock,
  road base, calcrete and unspecified construction material. DIMSTONE is dimension stone, marble and
  slate.

- **Names and aliases.** A term's `name` upper-cased always matches. `aliases` lists the other
  spellings sources use (`IRON ORE`, `TIN OXIDE/CASSITERITE`, `COAL - BLACK`, `GRAVEL - AGGREGATE`).
  `compound_aliases` maps a name to more than one term (`LEAD-ZINC: [PB, ZN]`,
  `SAND AND GRAVEL: [SAND, GRAVEL]`). Across the whole vocabulary no name may point to two different
  terms (tested).

### 4.3 Normalisation (exact)

1. **Input.** Each source names its input. `commodity_codes` is used where the source has codes or
   split names. `commodities_raw` split on `sep` is used where `commodity_codes` is empty for the whole
   source: `au_nat_mineview` (sep `,`) and `au_vic_minsite` (sep `;`). NSW has no commodity field, so
   its columns are empty.
2. **Clean** each token (`clean_token` in the reference): upper-case; trim; strip surrounding `"`;
   collapse runs of whitespace. Then:
   - if it starts with `(` and ends with `)`, drop both;
   - else if it starts with `(` and has no `)`, drop the `(`;
   - else if it ends with `)` and has no `(`, drop the `)`.

   Trim again and drop empty tokens. This repairs GA's comma-split lists such as
   `Gold, (Silver, Copper)`. Brackets inside a name, such as `QUARTZ (LUMP FORM)`, are kept.
3. **Look up** each distinct token:
   1. the source's `map` (value: a term, a list of terms, or `~` for not a commodity);
   2. only if `names: true`, the names, aliases and compound aliases.

   Anything else is **unmapped**. A test makes that zero on committed data; at sync an unmapped token
   contributes nothing and is reported as DRIFT.
4. **Code sources have a complete explicit map** (`names: false`): `au_act_minocc`,
   `au_nat_deposits`, `au_qld_minocc`, `au_sa_mindep`, `au_vic_mineralp`, `au_wa_minedex`. Codes that
   look canonical are not trusted to mean the canonical term. QLD `GR` is granite (STONE), not
   graphite; QLD `MS` is magnesite; WA `SHALE` is construction shale (CLAY), not oil shale; VIC `BA`
   is barite. So every code is listed. **Name sources** (`au_nat_mineview`, `au_nat_occurrences`,
   `au_nt_modat`, `au_tas_minocc`, `au_vic_minsite`) use `names: true`. Their `map` holds only
   artefacts, for example `IV) OXIDE: ~`, the tail of "Terbium(III,IV) oxide" split on its comma.
5. Where a code's meaning was taken from the source's own paired name (SA `deposit_commodities`, GA
   `COMMODITY_NAMES`, VIC `commdsc`, ACT `COMMODITY_NAMES`, QLD `main_commodity`), that name decides.
   The `codes` op truncates GA's oxide formulas (`MoO3` becomes `MOO`), so those truncated codes are
   listed explicitly.

### 4.4 Coverage and residual

| Source | Input | Distinct tokens | Token occurrences | to a named commodity | to OTHER | to UNKNOWN | ignored | Rows with input | Rows with a symbol |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `au_act_minocc` | `commodity_codes` | 8 | 87 | 100.0% | 0 | 0 | 0 | 76 | 76 |
| `au_nat_deposits` | `commodity_codes` | 123 | 7,146 | 99.8% | 14 | 0 | 0 | 4,306 | 4,306 |
| `au_nat_mineview` | `commodities_raw` | 138 | 4,674 | 99.9% | 5 | 0 | 1 | 2,552 | 2,552 |
| `au_nat_occurrences` | `commodity_codes` | 163 | 24,253 | 99.8% | 30 | 0 | 18 | 13,385 | 13,385 |
| `au_nsw_mineview` | none | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 |
| `au_nt_modat` | `commodity_codes` | 58 | 3,461 | 99.9% | 2 | 0 | 0 | 3,461 | 3,461 |
| `au_qld_minocc` | `commodity_codes` | 145 | 31,770 | 99.9% | 39 | 3 | 0 | 21,377 | 21,377 |
| `au_sa_mindep` | `commodity_codes` | 127 | 11,171 | 98.8% | 133 | 0 | 0 | 8,786 | 8,786 |
| `au_tas_minocc` | `commodity_codes` | 76 | 10,037 | 98.6% | 8 | 133 | 0 | 8,265 | 8,265 |
| `au_vic_mineralp` | `commodity_codes` | 44 | 773 | 96.0% | 31 | 0 | 0 | 620 | 620 |
| `au_vic_minsite` | `commodities_raw` | 70 | 19,494 | 100.0% | 8 | 0 | 0 | 18,791 | 18,791 |
| `au_wa_minedex` | `commodity_codes` | 307 | 74,192 | 98.9% | 221 | 128 | 454 | 48,586 | 48,192 |

Every token of every source is mapped: 1,259 distinct (source, token) pairs, with 0 unmapped.
The 394 WA rows with input but no symbol carry only non-mineral products (J14). The rest of the
tail, with counts:

- `au_nat_deposits`: HF 3 → OTHER, HFO 3 → OTHER, SR 2 → OTHER, ZEOL 1 → OTHER, KY 1 → OTHER, COR 1 → OTHER, ALU 1 → OTHER, ATTA 1 → OTHER, CS 1 → OTHER
- `au_nat_mineview`: IV) OXIDE 1 → ignored, HAFNIUM 1 → OTHER, HAFNIUM OXIDE 1 → OTHER, KYANITE 1 → OTHER, ALUNITE 1 → OTHER, ATTAPULGITE 1 → OTHER
- `au_nat_occurrences`: IV) OXIDE 18 → ignored, HAFNIUM 8 → OTHER, HAFNIUM OXIDE 6 → OTHER, CESIUM 4 → OTHER, WOLLASTONITE 3 → OTHER, STRONTIUM 3 → OTHER, ATTAPULGITE 2 → OTHER, KYANITE 1 → OTHER, ZEOLITE 1 → OTHER, CORUNDUM - UNDIFFERENTIATED 1 → OTHER, ALUNITE 1 → OTHER
- `au_nt_modat`: CORUNDUM 2 → OTHER
- `au_qld_minocc`: WOL 9 → OTHER, ZEOL 6 → OTHER, CN 5 → OTHER, KY 4 → OTHER, UNK 3 → UNKNOWN, SODA 2 → OTHER, PEAT 2 → OTHER, RM 2 → OTHER, STAU 2 → OTHER, ANDL 2 → OTHER, SODB 1 → OTHER, BR 1 → OTHER, SR 1 → OTHER, NEP 1 → OTHER, AM 1 → OTHER
- `au_sa_mindep`: CELES 29 → OTHER, ALU 18 → OTHER, EPS 16 → OTHER, COR 9 → OTHER, SILL 9 → OTHER, PALY 9 → OTHER, WOLL 8 → OTHER, KYN 8 → OTHER, PEAT 7 → OTHER, POZZ 6 → OTHER, AND 5 → OTHER, RA 3 → OTHER, GTH 2 → OTHER, CARP 2 → OTHER, EVAP 1 → OTHER, TRN 1 → OTHER
- `au_tas_minocc`: UNKNOWN 133 → UNKNOWN, PEAT 5 → OTHER, WOLLASTONITE 2 → OTHER, ZEOLITE 1 → OTHER
- `au_vic_mineralp`: PEAT 20 → OTHER, WO 11 → OTHER
- `au_vic_minsite`: WOLLASTONITE 6 → OTHER, PEAT 2 → OTHER
- `au_wa_minedex`: POWER 246 → ignored, H2O 159 → ignored, UN 128 → UNKNOWN, ST 55 → OTHER, CS 36 → OTHER, KY 26 → OTHER, GLT 25 → OTHER, ALU 17 → OTHER, SPN 11 → OTHER, HF 11 → OTHER, NH4 10 → ignored, PEAT 9 → OTHER, CHAR 9 → ignored, NH4NO3 7 → ignored, SRP 7 → OTHER, PEG 7 → OTHER, TIMBER 7 → ignored, UREA 5 → ignored, ATTA 4 → OTHER, AND 3 → OTHER, SIL 3 → OTHER, NACN 2 → ignored, JAR 2 → OTHER, CORE 2 → OTHER, GTL-FUELS 2 → ignored, CHLORALKA 2 → ignored, METHANOL 2 → ignored, C 1 → ignored, HNO3 1 → ignored, DME 1 → ignored, SR 1 → OTHER, CA 1 → OTHER, CARB 1 → OTHER

Groups per source (silver rows with at least one symbol in the group):

| Source | rows with a group | PRECIOUS | BASE | FERROUS | TECH | MINERAL_SANDS | ENERGY | GEMSTONES | INDUSTRIAL | CONSTRUCTION | OTHER |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `au_act_minocc` | 76 | 37 | 9 | 5 |  |  |  |  |  | 31 |  |
| `au_nat_deposits` | 4,306 | 2,216 | 1,121 | 572 | 301 | 246 | 698 | 23 | 163 | 3 | 11 |
| `au_nat_mineview` | 2,552 | 1,609 | 781 | 248 | 182 | 79 | 287 | 15 | 85 | 8 | 4 |
| `au_nat_occurrences` | 13,385 | 7,623 | 4,037 | 1,811 | 1,254 | 517 | 1,472 | 70 | 437 | 11 | 24 |
| `au_nsw_mineview` | 0 |  |  |  |  |  |  |  |  |  |  |
| `au_nt_modat` | 3,461 | 837 | 1,177 | 482 | 76 | 30 | 417 | 39 | 391 | 10 | 2 |
| `au_qld_minocc` | 21,377 | 10,925 | 10,162 | 1,870 | 298 | 152 | 432 | 941 | 583 | 976 | 40 |
| `au_sa_mindep` | 8,786 | 1,847 | 2,058 | 483 | 261 | 143 | 394 | 376 | 1,025 | 3,328 | 129 |
| `au_tas_minocc` | 8,265 | 1,947 | 2,219 | 369 | 42 | 58 | 361 | 35 | 258 | 3,536 | 141 |
| `au_vic_mineralp` | 620 | 52 | 166 | 55 | 4 | 12 | 43 | 24 | 190 | 124 | 31 |
| `au_vic_minsite` | 18,791 | 16,438 | 388 | 102 | 22 | 169 | 62 | 53 | 264 | 1,452 | 8 |
| `au_wa_minedex` | 48,192 | 26,195 | 7,490 | 5,116 | 3,031 | 1,108 | 931 | 1,771 | 2,346 | 5,338 | 337 |
| **All silver** | **129,811** | **69,726** | **29,608** | **11,113** | **5,471** | **2,514** | **5,097** | **3,347** | **5,742** | **14,817** | **727** |

## 5. Size class

### 5.1 Terms and basis

The existing five-step ladder (`size_class` 1 to 5) is kept, together with its `bases` (significance,
deposit, mine).

- `size_class` is int32, 1 to 5, or null.
- `size_basis` says what the source graded.
- `size_class_raw` is the source value, verbatim (a new `fields` line copies it from bronze).

Null means the source has no size field, left the field blank, or says the size is not known (the map
value `~`). **Nothing is guessed**: WA, NSW, ACT, GA deposits, GA occurrences and MineView have no size
field, and their columns are null.

### 5.2 Per source

| Source | Field | Basis | 5 | 4 | 3 | 2 | 1 | says unknown | blank | coverage |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `au_sa_mindep` | `size_type_value` | significance | 2 | 10 | 50 | 799 | 7,860 | 0 | 80 | 99.1% |
| `au_qld_minocc` | `deposit_size` | deposit | 8 | 171 | 330 | 722 | 19,896 | 0 | 253 | 98.8% |
| `au_nt_modat` | `OCCUR_SIZE` | deposit | 0 | 23 | 174 | 268 | 2,884 | 44 | 68 | 96.8% |
| `au_tas_minocc` | `DEPOSIT_SIZE` | deposit | 102 | 152 | 1,179 | 700 | 324 | 5,483 | 358 | 29.6% |
| `au_vic_mineralp` | `resclad` | deposit | 0 | 44 | 0 | 294 | 270 | 0 | 12 | 98.1% |
| `au_vic_minsite` | `size_cat` | mine | 0 | 50 | 351 | 3,828 | 0 | 14,565 | 0 | 22.5% |

The maps are:

| Source | 5 | 4 | 3 | 2 | 1 | `~` (unknown) |
|---|---|---|---|---|---|---|
| SA | World-wide Significance | Significant to Australia | Significant to SA | Locally Significant | Low Significance | |
| QLD | GIANT | LARGE | MEDIUM | SMALL | VERY SMALL | |
| NT | | Large | Medium | Small | Occurrence only, Occurrence Only | Unknown |
| TAS | Very large (>10 Mt) | Large (1–10 Mt) | Medium (10 kt–1 Mt) | Small (100 t–10 kt) | Very small (<100 t) | Not determined |
| VIC sites | | MAJOR | INTERMEDIATE | MINOR | | UNKNOWN |
| VIC mineral points | | Major Deposit | | Minor Deposit | Occurrence | |

The exact keys are in the proposed mapping files.

## 6. Era

- `era` is the `mining_era` term whose bounds contain the year; it is null when there is no year.
- **The only year source today is `discovery_year`**, which only SA has (5,963 rows). So era is
  "the era of the earliest recorded year" and says so on the ontology page.
- The fields that look like dates elsewhere are record dates and are not used (J17).
- When A1.8 adds a first-worked year, it becomes a second input (the earlier year wins) without
  changing any term.

Bounds (`from_year` inclusive, `to_year` exclusive), added to `mining_era` version 2:

| Term | from | to | silver rows |
|---|---|---|---:|
| ANCIENT | | 500 | 0 |
| MEDIEVAL | 500 | 1500 | 0 |
| PRE_INDUSTRIAL | 1500 | 1750 | 0 |
| EARLY_INDUSTRIAL | 1750 | 1850 | 109 |
| MID_INDUSTRIAL | 1850 | 1900 | 1,184 |
| LATE_INDUSTRIAL | 1900 | 1945 | 1,309 |
| POST_WAR | 1945 | 1980 | 1,511 |
| MODERN | 1980 | 2010 | 1,590 |
| CONTEMPORARY | 2010 | | 260 |

PREHISTORIC, MIXED, OTHER and UNKNOWN have no bounds and are never derived from a year.

## 6A. Working types, depth and extent (D74 `workings` scale)

### 6A.1 Vocabulary (`working_type` version 2, `working_realm` version 1)

The existing `working_type` vocabulary (84 terms in 7 groups, carried over from Quinten) is kept.
Every term gains `realm`, a term of the new `working_realm`:

| Realm | Means | `working_type` terms |
|---|---|---|
| UNDERGROUND | underground access, development and extraction | the groups UNDERGROUND_ACCESS (SHAFT and its kinds, WINZE, RAISE, DECLINE, INCLINE, ADIT, PORTAL), UNDERGROUND_DEVELOPMENT (DRIVE, TUNNEL, CROSSCUT, LEVEL...), UNDERGROUND_EXTRACTION (STOPE and its kinds, caves, GLORY_HOLE...) and VENTILATION_AND_SERVICES; new **UNDERGROUND_UNSPECIFIED** and **SUBSIDENCE** |
| SURFACE | surface workings | the group SURFACE_WORKINGS (OPEN_PIT, OPEN_CUT, PIT, TRENCH, COSTEAN, ALLUVIAL, SLUICE, RACE, QUARRY, BORROW_PIT, DIGGINGS, FOSSICK, MULLOCK, DUMP, STOCKPILE), plus TAILINGS; new **SURFACE_UNSPECIFIED** |
| INFRASTRUCTURE | facilities | the group SURFACE_INFRASTRUCTURE except TAILINGS (PLANT, MILL, BATTERY, DAM, SETTLING_POND, LEACH_PAD, CAMP, POWER...); new **FACILITY** (roads, rail, airstrips, ports, pipelines, borefields, wells, buildings) |
| EXPLORATION | drilling | new **DRILLHOLE** |
| OTHER | other or unknown | OTHER, UNKNOWN |

The existing group names do not all match the `working_category` vocabulary: VENTILATION_AND_SERVICES
and SURFACE_INFRASTRUCTURE have no category of that name, and the category EXPLORATION is never used.
`realm` makes the underground and surface split explicit without renaming anything. `working_category`
is left as it is.

The A1.3 feature layer (SPEC section 9) uses `feature_type` SHAFT, ADIT, PIT, OPEN_CUT, DUMP, TAILINGS,
COSTEAN, SUBSIDENCE and OTHER. Each is a `working_type` term of the same name (SUBSIDENCE is new for
that reason), so features and sites share one vocabulary and one realm for the `workings` scale.
Feature raw values are profiled in A1.3, not here.

### 6A.2 Per source

`working_types` is the sorted set of terms from one silver column per source. VIC sites split it on
`;`. Each map is complete (tested); `~` means the value names no working. The table gives silver rows
with at least one term, and the rows holding each realm:

| Source | Field | Distinct values | Rows with a working type | UNDERGROUND | SURFACE | INFRASTRUCTURE | EXPLORATION | OTHER |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `au_act_minocc` | `working_type_raw` (class) | 6 | 41 |  | 41 |  |  |  |
| `au_nt_modat` | `working_type_raw` (`MIN_METHOD`) | 6 | 1,187 | 468 | 882 |  |  |  |
| `au_qld_minocc` | `working_type_raw` (`exposure_type`) | 42 | 1,838 |  | 1,747 | 8 | 83 |  |
| `au_sa_mindep` | `working_type_raw` (`operation_type`) | 5 | 5,558 | 2,308 | 3,224 |  |  | 26 |
| `au_tas_minocc` | `site_class_raw` | 5 | 757 |  | 757 |  |  |  |
| `au_vic_minsite` | `working_type_raw` (`miningmeth`, split on `;`) | 7 | 10,679 | 9,366 | 1,529 |  |  | 6 |
| `au_wa_minedex` | `working_type_raw` (`site_sub_t`) | 38 | 23,188 | 1,669 | 13,510 | 3,061 | 4,577 | 371 |
| the other five | none | | 0 | | | | | |

Every raw value with its count and term is in the `working_type` block of each proposed mapping file.

Gold (union over members), sites per realm: UNDERGROUND 13,811 · SURFACE 21,690 · INFRASTRUCTURE 3,069 ·
EXPLORATION 4,660 · OTHER 403 · none 93,315.

Sites per term: SHAFT 9,885 · OPEN_PIT 8,140 · DRILLHOLE 4,660 · OPEN_CUT 2,855 ·
UNDERGROUND_UNSPECIFIED 2,776 · QUARRY 2,453 · DUMP 1,779 · DIGGINGS 1,464 · FACILITY 1,419 ·
ALLUVIAL 1,073 · TAILINGS 994 · PLANT 946 · ADIT 906 · PIT 760 · DECLINE 464 · FOSSICK 440 ·
STOCKPILE 438 · BORROW_PIT 432 · OTHER 403 · COSTEAN 363 · SURFACE_UNSPECIFIED 329 · CAMP 297 ·
POWER 215 · SLUICE 153 · SETTLING_POND 97 · STOPE 63 · TRENCH 56 · DAM 52 · LEACH_PAD 43 · TUNNEL 1.

Underground evidence on sites is concentrated in VIC (shafts and adits), SA (`UG`) and WA (shafts and
declines). QLD's site layer records almost no underground type; its underground evidence is the A1.3
mine openings layer and the free text below. NSW and the national layers have no working field at all.

### 6A.3 Depth and extent: where the evidence is

No column is added in A1.4 (J21). This table is the map for A1.8 and A2:

| Source | Field | Kind | Rows with a value | Note |
|---|---|---|---:|---|
| `au_vic_minsite` | `depth` | number, metres (many are converted feet: 30.5, 61.0, 91.4) | 2,785 (> 0); 2,301 of them shafts; 1,905 at 30 m or more | −999 means none; 416 rows say 0, read as not recorded |
| `au_vic_minsite` | `minedleng` | number, metres of mined length | 824 (> 0) | −999 means none; 1,363 say 0 |
| `au_qld_minocc` | `work_extent` | free text ("15 DEEP", "3 LONG, 2 WIDE AND 2 DEEP"), metres implied | 11,694 with text: 10,046 give a depth, 9,797 a length | parseable with one pattern; 122 say BACKFILL |
| `au_qld_minocc` | `work_extent_comments` (silver `description`) | free text | 1,205: 428 name an underground working, 63 a depth | |
| `au_sa_mindep` | `summary_description` (silver `description`) | free text | 8,780: 466 name an underground working, 1,244 have a number before DEEP or DEPTH | needs review: drillhole depths also match |
| `au_tas_minocc` | `DESCRIPTION` (silver `description`) | free text | 3,664: 1,402 name an underground working, 69 a depth | |
| `au_nt_modat` | `DEPTH`, `LENGTH`, `WIDTH` | numbers | 752 / 1,503 / 1,436 | probably orebody dimensions (J20) |
| `au_nt_modat` | `COMMENTS1` (silver `description`) | free text | 620: 1 names an underground working | |
| A1.3 features (WA WABMINES, QLD mine openings, VIC shafts) | `depth_m` | number | measured in A1.3 | the main depth source for the `workings` scale |
| WA, NSW, ACT, VIC mineral points, the national layers | none | | 0 | |

How the free-text counts were taken:

- "Names an underground working" means the upper-cased text matches
  `\b(SHAFTS?|ADITS?|DECLINES?|WINZES?|TUNNELS?|DRIVES?|STOPES?|STOPING|UNDERGROUND|INCLINE)\b`.
- "A depth" means a number, an optional unit, then DEEP, DEPTH or IN DEPTH.
- These are coverage counts, not parsed values.

## 7. Columns and survivorship

**Silver** (`schema.SILVER`), appended after `row_hash` in this order:

| Column | Type | Derivation |
|---|---|---|
| `site_kind` | string | section 3; never null (UNKNOWN when no rule matches) |
| `commodity_symbols` | list\<string\> | section 4 |
| `commodity_groups` | list\<string\> | section 4 |
| `working_types` | list\<string\> | section 6A; empty when the source has no working field or the value names none |
| `working_realms` | list\<string\> | the `realm` of each of `working_types`, sorted and distinct |
| `size_class` | int32 | section 5 |
| `size_class_raw` | string | `fields` line, verbatim |
| `size_basis` | string | section 5; null exactly when `size_class` is null |
| `era` | string | section 6, from `discovery_year` |

**Gold** (`schema.GOLD_SITES`), appended after `licences`. Members are ordered by (`priority`,
`site_uid`), as for every gold column.

| Column | Survivorship |
|---|---|
| `site_kind` | first member value that is not UNKNOWN, else UNKNOWN (like `status`) (J9) |
| `commodity_symbols` | sorted union (like `commodity_codes`) |
| `commodity_groups` | sorted union; equal to the groups of `commodity_symbols` (tested) |
| `working_types`, `working_realms` | sorted union; realms equal to the realms of `working_types` (tested) |
| `size_class`, `size_basis` | both from the first member whose `size_class` is not null; they are one fact, like a position and its accuracy |
| `era` | `era(gold.discovery_year)`, so the era of the minimum year across members; not a survivorship of member eras |

`size_class_raw` stays in silver and on the card's member rows; it is not a gold column.

Gold result (136,563 sites):

| Vocabulary | Sites per term |
|---|---|
| `site_kind` | MINE 66,481 · QUARRY 10,803 · WORKINGS 2,942 · TREATMENT 1,016 · DEPOSIT 7,373 · PROSPECT 11,272 · OCCURRENCE 23,328 · AREA 1,115 · INFRASTRUCTURE 5,435 · OTHER 3,280 · UNKNOWN 3,518 |
| `commodity_groups` (a site counts in each of its groups) | PRECIOUS 63,913 · BASE 26,950 · FERROUS 9,976 · TECH 4,795 · MINERAL_SANDS 2,075 · ENERGY 3,973 · GEMSTONES 3,289 · INDUSTRIAL 5,370 · CONSTRUCTION 14,766 · OTHER 704 · none 16,915 |
| `size_class` | 5: 112 · 4: 447 · 3: 2,084 · 2: 6,586 · 1: 31,217 · null 96,117 |
| `size_basis` | significance 8,721 · deposit 27,496 · mine 4,229 · null 96,117 |
| `era` | EARLY_INDUSTRIAL 109 · MID_INDUSTRIAL 1,184 · LATE_INDUSTRIAL 1,309 · POST_WAR 1,511 · MODERN 1,590 · CONTEMPORARY 260 · null 130,600 |
| `working_realms` | UNDERGROUND 13,811 · SURFACE 21,690 · INFRASTRUCTURE 3,069 · EXPLORATION 4,660 · OTHER 403 · none 93,315 |
| `commodity_symbols` (top 15) | AU 60,593 · AG 15,966 · CU 14,546 · SN 6,062 · GRAVEL 5,927 · PB 5,535 · FE 5,445 · ZN 4,089 · SAND 3,594 · STONE 3,417 · NI 3,108 · LIME 2,178 · W 2,008 · CO 1,896 · U 1,886 |

All 106 commodity terms are used by at least one site.

On J9: 7,064 gold sites have more than one member, and on 5,055 of them the members' kinds disagree.
Priority order and a "most worked" ladder (MINE > QUARRY > WORKINGS > TREATMENT > DEPOSIT > PROSPECT >
OCCURRENCE > AREA > INFRASTRUCTURE > OTHER > UNKNOWN) give different answers on 608 sites. The largest
cases:

- PROSPECT vs DEPOSIT, 170: a state prospect against GA's deposit.
- OCCURRENCE vs DEPOSIT, 131.
- INFRASTRUCTURE vs OCCURRENCE, 125: a WA facility row anchoring a GA occurrence.

Priority is recommended because it is the existing rule for every scalar column and stays explainable
on the card. Either rule is one line of SQL.

## 8. Published counts: `data/gold/ontology.json`

Generated by `ama.gold` on every run, listed in `index.json` as `"ontology": "ontology.json"`, and
read by the site for the facets and the `/data/ontology/` pages (ROADMAP B2). It is deterministic:
keys sorted, lists sorted by raw value, no timestamps.

```json
{
  "schema": 1,
  "vocabularies": {
    "site_kind":       {"version": 2, "label": "Site kind", "terms": [{"term": "MINE", "label": "Mine", "description": "...", "worked": true, "sites": 66481}], "null_sites": 0},
    "commodity_group": {"version": 1, "terms": [{"term": "PRECIOUS", "label": "Precious metals", "order": 1, "sites": 63913}], "null_sites": 16915},
    "commodity":       {"version": 2, "terms": [{"term": "AU", "label": "Gold", "group": "PRECIOUS", "sites": 60593}]},
    "size_class":      {"version": 1, "terms": [{"term": 5, "label": "World class", "sites": 112}], "null_sites": 96117, "by_basis": {"deposit": 27496, "mine": 4229, "significance": 8721}},
    "working_type":    {"version": 2, "terms": [{"term": "SHAFT", "label": "Shaft", "group": "UNDERGROUND_ACCESS", "realm": "UNDERGROUND", "sites": 9885}]},
    "working_realm":   {"version": 1, "terms": [{"term": "UNDERGROUND", "label": "Underground", "order": 1, "sites": 13811}], "null_sites": 93315},
    "mining_era":      {"version": 2, "terms": [{"term": "MID_INDUSTRIAL", "label": "Mid Industrial", "from_year": 1850, "to_year": 1900, "sites": 1184}], "null_sites": 130600}
  },
  "sources": {
    "au_wa_minedex": {
      "site_kind":  {"vocabulary_version": 2, "columns": ["site_class_raw", "working_type_raw"],
                     "values": [{"raw": ["Mine", "Openpit"], "term": "MINE", "rows": 8140}], "unmatched_rows": 0},
      "commodity":  {"vocabulary_version": 2, "from": "commodity_codes",
                     "values": [{"raw": "AU", "terms": ["AU"], "rows": 25085}], "unmapped": [], "rows_with_symbols": 48192},
      "working_type": {"vocabulary_version": 2, "from": "working_type_raw",
                     "values": [{"raw": "Shaft", "terms": ["SHAFT"], "rows": 1135}], "unmapped": [], "rows_with_types": 23188},
      "size_class": null,
      "era":        {"from": "discovery_year", "rows_with_era": 0}
    }
  }
}
```

- `terms[].sites` counts gold sites (a site counts once per term it holds; `commodity` and
  `commodity_group` are multi-valued). `null_sites` counts sites without a value.
- `values[].term` under `site_kind` is the term **after** the quarry rule, so one raw combination can
  appear twice: once as MINE and once as QUARRY.
- `values[].rows` counts silver rows of that source.
- Terms appear in vocabulary order, including terms with 0 sites, so the site can show disabled facet
  values.
- Expected size is about 150 KB.

## 9. Checks and tests

**Code** (new module `src/ama/harmonise.py`, ported from the functions marked PORT in the reference):
`clean_token`, `commodity_names`, `tokens`, `commodity_terms`, `site_kind`, `quarry_rule`,
`working_types`, `size_class`, `era`. Also `apply(row, mapping, vocab) -> row`, which sets the nine
silver columns, and
`ontology_report(silver, gold, vocab, mappings) -> dict`, which builds `ontology.json`.

`transform.silver_table` calls `harmonise.apply` last. `pipeline` adds a `"vocab"` key (the parsed
`commodity`, `site_kind`, `size_class`, `mining_era` and `working_type` files) to each bucket's `source_cfg`, so
CocoIndex rebuilds when a vocabulary changes; `PIPELINE_VERSION` 9.

**`ama.checks`** (DRIFT, at sync), for each source:

- rule combinations with no rule (those rows were set to UNKNOWN);
- unmapped commodity tokens;
- unmapped `size_class_raw` values;
- unmapped working-type values;
- `vocabulary_version` lower than the vocabulary's `version`.

**Tests the builder writes:**

- `tests/test_harmonise.py`, unit tests with no data:
  - `clean_token` on `(SILVER` → `SILVER`, `SILVER)` → `SILVER`, `(SILVER)` → `SILVER`, ` gold ` → `GOLD`,
    `"Copper` → `COPPER`, `Coal  -  black` → `COAL - BLACK`; and these unchanged: `QUARTZ (LUMP FORM)`,
    `TERBIUM(III`, `IV) OXIDE`, `TUNGSTEN TRIOXIDE (WOLFRAMITE))`.
  - `commodity_terms`: the map beats names; names are used only with `names: true`; a list value
    expands; `~` is ignored; unmapped tokens are returned.
  - `site_kind`: the first match wins; `~` matches null; an omitted column matches anything; no match
    gives None.
  - `quarry_rule`: MINE + [CONSTRUCTION] → QUARRY; MINE + [CONSTRUCTION, PRECIOUS] → MINE; MINE + [] →
    MINE; PROSPECT + [CONSTRUCTION] → PROSPECT.
  - `size_class`: a mapped value, `~`, an unmapped value, and null.
  - `working_types`: a split value (`Adit; Shaft;` → [ADIT, SHAFT]), a list value, `~`, an unmapped
    value, and null.
  - `era` on 1849, 1850, 1944, 1945, 2009, 2010 and None.
- `tests/test_ontology.py`, additions:
  - every vocabulary has an int `version` ≥ 1;
  - `schema.SITE_KIND` equals the `site_kind` terms;
  - every commodity `group` is a `commodity_group` term, and every group is used;
  - every `working_type` term has a `realm` that is a `working_realm` term; once A1.3 adds the
    `feature_type` values to `schema`, each is a `working_type` term;
  - `commodity_names` raises on nothing, and every compound alias names existing terms;
  - the `mining_era` bounds are ascending and do not overlap;
  - every mapping has `harmonise.site_kind` and `harmonise.commodity`;
  - `vocabulary_version` ≤ the vocabulary's `version`;
  - every `then` is a `site_kind` term; every commodity map value is a term, a list of terms or null;
    every size map value is a `size_class` term or null; every working-type map value is a
    `working_type` term, a list of them, or null;
  - a mapping has a `size_class` block exactly when it has a `size_class_raw` field;
  - every rule names at least one column.
- `tests/test_ontology_data.py`, over the committed data and every source:
  - every distinct combination of rule columns in silver matches a rule;
  - zero unmapped commodity tokens;
  - every distinct `size_class_raw` is a map key;
  - every distinct working-type value (after the split) is a map key;
  - the nine silver columns equal `harmonise.apply` recomputed from the silver raw columns;
  - (B3) gold `site_kind` is a term and never null;
  - (B3) `commodity_groups` equals the groups of `commodity_symbols`;
  - (B3) `size_basis` is null exactly when `size_class` is null;
  - (B3) `working_realms` equals the realms of `working_types`;
  - (B3) `era == era(discovery_year)`;
  - (B3) gold `site_kind` and `size_class` equal the survivorship recomputed in DuckDB;
  - (B3) `ontology.json` equals a fresh `ontology_report` (as `test_generated_licence_files_are_current`
    does), and `index.json` lists it.

`tests/test_data_contract.py` is not edited.

## 10. Build plan

Three pull requests, each one Sonnet session at medium effort, in order. **B1 can start now.** It
touches only `catalog/ontology/`, a new `src/ama/harmonise.py` and tests, so it does not collide with
A1.3. **B2 and B3 start from `main` after A1.3 has merged**, because they touch `schema.py`,
`transform.py`, `pipeline.py`, `gold.py` and `data/`. Every step runs `uv run pytest -q` and
`uv run python -m ama.checks`, stages paths explicitly, and writes a handoff.

**Tolerance.** `raw/` is not in git, so B2 re-fetches every source (method in handoff
`2026-12-13-a1-2b-regions.md`). If every manifest is unchanged, the numbers must match this spec
**exactly**. If a source's upstream changed:

- each term's count must be within ±1% or ±20 rows of the table, whichever is larger;
- new raw values are mapped by the principles in sections 3 and 4 and listed in the PR for the lead;
- a source whose row count moved by more than 1% is reported, not fixed.

In every case, `docs/ontology-proposed/reference.py --catalog` on the new data must agree exactly
with the committed columns.

### B1: vocabularies and the pure functions

- **Do:**
  - Copy the seven proposed vocabulary files into `catalog/ontology/`, dropping the `PROPOSED` header
    and keeping every other comment.
  - Add `version: 1` to the five other vocabulary files.
  - Create `src/ama/harmonise.py` with the pure functions (section 9), ported from the reference.
  - Write `tests/test_harmonise.py` and the vocabulary-level additions to `tests/test_ontology.py`.
  - Update SPEC section 6.3: the table gains `commodity_group`, the version rule, and the new term
    counts.
- **Do not:** touch mappings, schema, pipeline or data.
- **Accept:**
  - `site_kind` has 11 terms;
  - `commodity` has 106 terms, each with a group;
  - `commodity_group` has 10 terms;
  - `working_type` has 89 terms, each with a realm; `working_realm` has 5 terms;
  - `commodity_names(...)` has no conflicts (1 name per key);
  - pytest is green;
  - `git diff --stat` shows only `catalog/ontology/`, `src/ama/harmonise.py`, `tests/`, `docs/SPEC.md`.

### B2: silver

- **Do:**
  - Copy each proposed `harmonise:` block, and `fields_add` into `fields:`, into the 12
    `catalog/mappings/*.yaml`. Leave existing lines unchanged.
  - `schema.py`: `SILVER` gains the nine columns (section 7); `SITE_KIND` constant;
    `SCHEMA_VERSION = 5`.
  - Add `harmonise.apply` to `transform.silver_table`, `vocab` to the pipeline config, and
    `PIPELINE_VERSION = 9`.
  - Add the DRIFT checks to `checks.py`.
  - Write the mapping-level tests and the silver part of `tests/test_ontology_data.py`.
  - Re-fetch all sources, then run `pipeline`, `gold`, `licences` and `checks`.
  - Update SPEC 6.1 (columns) and 6.2 (the `harmonise` block).
- **Accept:**
  - The section 3.5 table and the section 4.4, 5.2 and 6A.2 coverage tables match: run
    `reference.py --catalog`, and the DuckDB query
    `SELECT source_id, site_kind, count(*) FROM read_parquet('data/silver/*/*.parquet') GROUP BY ALL`
    must agree with it.
  - 0 unmatched combinations, 0 unmapped tokens, 0 unmapped size values, 0 unmapped working values.
  - For each source, the 27 existing silver columns are identical to `main`. Check with
    `git worktree add /tmp/base origin/main`, then
    `SELECT * EXCLUDE (<9 new>) FROM new EXCEPT SELECT * FROM base` (and the reverse) returns 0 rows.
  - Every gold file is byte-identical to `main`: gold does not read the new columns yet.
  - The schema change has the lead's sign-off in the PR (SPEC section 13).

### B3: gold and the published counts

- **Do:**
  - `GOLD_SITES` gains eight columns (section 7); `SCHEMA_VERSION = 6`.
  - Add survivorship to `gold.survive`, plus the era.
  - Write `ontology.json` and add `"ontology"` to `index.json`.
  - Write the gold part of `tests/test_ontology_data.py`.
  - Regenerate gold and `docs/resolution-report.md`.
  - Update SPEC section 7 (survivorship lines) and SPEC 6.3 (`ontology.json`).
- **Accept:**
  - The section 7 gold table matches exactly (or within tolerance, as above).
  - `site_members.parquet`, `regions.json`, `points/*.json` and `sources.json` are byte-identical to
    `main`.
  - For every gold site file, the 20 existing columns are identical to `main` (the same `EXCEPT`
    check), and `ama_id`s are identical.
  - `docs/resolution-report.md` is unchanged apart from anything that reports the new columns.
  - `ontology.json` is under 300 KB and listed in the index.
  - The lead signs off the schema change.

After B3, Track B can enable the kind, commodity group, workings, size and era facets and build
`/data/ontology/` from `ontology.json`, with no change to Track A.

## 11. Open questions

1. **SPEC-UX section 4** still says "98 terms in 7 groups" and lists the kinds as "mine, prospect,
   occurrence, working, battery". This design gives 106 terms in 10 groups and the 11 kinds above.
   SPEC-UX is Track B's, so it was not edited here; the lead or Track B updates it when B3 lands.
2. **Default view.** WA alone has 5,372 INFRASTRUCTURE and 3,280 OTHER rows, and DELEGATION I1 asks
   for WA infrastructure to leave the default view. Whether the explorer's default excludes
   INFRASTRUCTURE and OTHER, or shows only `worked` kinds, is a product decision for the lead and
   Track B. The data supports either.
3. **SPEC section 6.1** says "no cross-source code harmonisation in v1" for `commodity_codes`. That stays
   true; `commodity_symbols` is the harmonisation. The B2 doc edit should say so beside the column.
4. **Era is thin.** Era is known for 5,963 gold sites (4.4%), all from SA. The facet will show "era is
   recorded for 1 of 12 sources" until A1.8 adds years worked. If the lead prefers not to publish era
   until then, B3 can leave it out with no other change.
5. **Uncertain codes (J15).** A published MINEDEX commodity code list would settle the WA codes marked
   low confidence. None of them is above 60 tokens.

## 12. Proposed DECISIONS entry (unnumbered; the lead numbers it)

| # | Decision | Options considered | Why | Evidence | To reverse |
|---|---|---|---|---|---|
| D? | **Harmonise sites to the ontology by declared, exhaustive rules** (A1.4). Each mapping gains a `harmonise:` block that references a versioned vocabulary in `catalog/ontology/`. `site_kind` comes from ordered first-match rules over silver raw columns, with QUARRY, WORKINGS and AREA added and a cross-source quarry rule. `commodity_symbols` and `commodity_groups` come from per-source token maps (complete for code sources, names and aliases for name sources) into `commodity` version 2, which has 8 new terms and 10 groups. `working_types` and `working_realms` come from per-source maps into `working_type` version 2, whose terms gain a `realm` that separates underground from surface workings (for the D74 `workings` scale). `size_class` with `size_basis` maps the six sources that grade size onto the existing five-step ladder. `era` comes from `discovery_year` through year bounds on `mining_era`. Silver gains nine columns and gold eight; gold takes kind by priority, commodities and working types as unions, size and its basis together from one member, and era from the gold year. Counts per term and every source's raw values are published in `data/gold/ontology.json`. Existing columns, ids and members do not change, and every raw value must be mapped or explicitly unknown (tested) | Map in the resolver or at gold time only; a catch-all default rule; a "most worked" kind ladder; a single cross-source code table; keep Quinten's 7 categories | Rules over silver keep harmonisation a pure, testable function of each row, and never touch matching. Exhaustive tests make a new upstream value visible instead of silently unknown. Codes conflict across sources (QLD `GR` is granite), so each source has its own map. The counts let the site show honest coverage | docs/SPEC-ONTOLOGY.md; `docs/ontology-proposed/`; handoff 2026-12-13-a1-4-ontology-design.md | Drop the `harmonise` blocks and the new columns (schema version bump); the vocabularies' added terms stay, unused |

## Appendix A. Site kind: every raw combination per source

`rule gives` is the per-source rule's term; `after quarry rule` is filled only where section 3.3
changed it. Counts are silver rows. `*(null)*` is a null value.

#### `au_act_minocc`

| `site_class_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| Open Cut Quarry | 31 | QUARRY |  |
| Prospect | 19 | PROSPECT |  |
| Alluvial/Placer Mine | 10 | MINE |  |
| Mine | 10 | MINE |  |
| Occurrence/Anomaly | 5 | OCCURRENCE |  |
| Deposit | 1 | DEPOSIT |  |

#### `au_nat_deposits`

| `status_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| mineral deposit | 2,263 | DEPOSIT |  |
| historic mine | 1,130 | MINE |  |
| operating mine | 559 | MINE |  |
| care and maintenance | 153 | MINE |  |
| closed | 54 | MINE |  |
| scoping | 32 | DEPOSIT |  |
| pre-feasibility | 32 | DEPOSIT |  |
| feasibility | 32 | DEPOSIT |  |
| definitive feasibility | 31 | DEPOSIT |  |
| under development | 28 | DEPOSIT |  |
| bankable feasibility | 10 | DEPOSIT |  |

#### `au_nat_mineview`

| `status_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| historic mine | 1,283 | MINE |  |
| operating mine | 675 | MINE |  |
| care and maintenance | 203 | MINE |  |
| closed | 125 | MINE |  |
| pre-feasibility | 60 | DEPOSIT |  |
| scoping | 56 | DEPOSIT |  |
| definitive feasibility | 53 | DEPOSIT |  |
| feasibility | 47 | DEPOSIT |  |
| under development | 39 | DEPOSIT |  |
| bankable feasibility | 12 | DEPOSIT |  |

#### `au_nat_occurrences`

| `site_class_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| mineralized zone | 10,988 | OCCURRENCE |  |
| deposit | 6,062 | DEPOSIT |  |
| project | 349 | PROSPECT |  |

#### `au_nsw_mineview`

| `status_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| closed | 6,028 | MINE |  |
| *(null)* | 3,123 | UNKNOWN |  |
| operating intermittently | 2,798 | MINE |  |
| identified prospect | 923 | PROSPECT |  |
| operating continuously | 475 | MINE |  |
| never worked | 336 | PROSPECT |  |
| pending approval | 81 | DEPOSIT |  |
| care and maintenance | 47 | MINE |  |

#### `au_nt_modat`

| `status_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| Mineral occurrence | 2,089 | OCCURRENCE |  |
| Historical workings | 592 | MINE |  |
| Ceased mine | 338 | MINE |  |
| Deposit | 319 | DEPOSIT |  |
| Show | 83 | OCCURRENCE |  |
| Prospect | 36 | PROSPECT |  |
| Ceased mine | 3 | MINE | QUARRY |
| Historical workings | 1 | MINE | QUARRY |

#### `au_qld_minocc`

| `status_raw` | `working_type_raw` | rows | rule gives | after quarry rule |
|---|---|---:|---|---|
| ABANDONED MINE | MINE | 14,209 | MINE |  |
| MINERAL OCCURRENCE | OUTCROP | 3,148 | OCCURRENCE |  |
| MINERAL OCCURRENCE | PROSPECT | 1,088 | PROSPECT |  |
| OPERATING MINE | QUARRY | 365 | QUARRY |  |
| OPERATING MINE | MINE | 241 | MINE |  |
| MINERAL OCCURRENCE | PIT | 235 | PROSPECT |  |
| ABANDONED MINE | ALLUVIAL WORKINGS | 208 | WORKINGS |  |
| ABANDONED MINE | PIT | 189 | WORKINGS |  |
| ABANDONED MINE | MINE | 176 | MINE | QUARRY |
| MINERAL OCCURRENCE | PITS | 173 | PROSPECT |  |
| MINERAL OCCURRENCE | MINE | 173 | OCCURRENCE |  |
| ABANDONED MINE | PITS | 160 | WORKINGS |  |
| MINERAL OCCURRENCE | DRILL SITE | 79 | OCCURRENCE |  |
| ABANDONED MINE | OUTCROP | 78 | MINE |  |
| ABANDONED MINE | PROSPECT | 75 | MINE |  |
| CARE AND MAINTENANCE | MINE | 66 | MINE |  |
| MINERAL OCCURRENCE | COSTEAN | 57 | PROSPECT |  |
| ABANDONED MINE | MINE DUMP | 46 | INFRASTRUCTURE |  |
| MINERAL OCCURRENCE | STREAM/CREEK/RIVER | 42 | OCCURRENCE |  |
| MINERAL OCCURRENCE | TRENCH | 41 | PROSPECT |  |
| MINERAL OCCURRENCE | FLOAT | 40 | OCCURRENCE |  |
| OPERATING MINE | ALLUVIAL WORKINGS | 39 | WORKINGS |  |
| ABANDONED MINE | QUARRY | 36 | QUARRY |  |
| OPERATING MINE | OPEN CUT | 29 | MINE | QUARRY |
| OPERATING MINE | MINE | 26 | MINE | QUARRY |
| ABANDONED MINE | STREAM/CREEK/RIVER | 24 | WORKINGS |  |
| OPERATING MINE | OPEN CUT | 23 | MINE |  |
| ABANDONED MINE | OPEN CUT | 22 | MINE |  |
| ABANDONED MINE | EXCAVATION (UNSPECIFIED) | 19 | WORKINGS |  |
| ABANDONED MINE | TRENCH | 15 | WORKINGS |  |
| MINERAL OCCURRENCE | OPEN CUT | 15 | OCCURRENCE |  |
| ABANDONED MINE | COSTEAN | 15 | WORKINGS |  |
| MINERAL OCCURRENCE | SOIL | 10 | OCCURRENCE |  |
| MINERAL OCCURRENCE | RIDGE | 10 | OCCURRENCE |  |
| OPERATING MINE | PROSPECT | 10 | MINE |  |
| CARE AND MAINTENANCE | PROSPECT | 9 | MINE |  |
| MINERAL OCCURRENCE | SHORELINE/COASTLINE | 9 | OCCURRENCE |  |
| ABANDONED MINE | OUTCROP | 8 | MINE | QUARRY |
| MINERAL OCCURRENCE | QUARRY | 8 | OCCURRENCE |  |
| MINERAL OCCURRENCE | BEACH | 8 | OCCURRENCE |  |
| CARE AND MAINTENANCE | MINE | 8 | MINE | QUARRY |
| MINERAL OCCURRENCE | ALLUVIAL WORKINGS | 8 | PROSPECT |  |
| MINERAL OCCURRENCE | ISOLATED HILL | 7 | OCCURRENCE |  |
| CARE AND MAINTENANCE | QUARRY | 7 | QUARRY |  |
| MINERAL OCCURRENCE | ROAD/HIGHWAY CUTTING | 7 | OCCURRENCE |  |
| MINERAL OCCURRENCE | GRAVEL SCRAPE | 6 | PROSPECT |  |
| MINERAL OCCURRENCE | EXCAVATION (UNSPECIFIED) | 5 | PROSPECT |  |
| MINERAL OCCURRENCE | SUB-OUTCROP | 5 | OCCURRENCE |  |
| CARE AND MAINTENANCE | OPEN CUT | 5 | MINE | QUARRY |
| MINERAL OCCURRENCE | GULLY/WASHOUT | 4 | OCCURRENCE |  |
| OPERATING MINE | PROCESSING PLANT (OPERATIONAL OR ABANDONED) | 4 | TREATMENT |  |
| ABANDONED MINE | RIDGE | 4 | MINE |  |
| ABANDONED MINE | GULLY/WASHOUT | 4 | WORKINGS |  |
| CARE AND MAINTENANCE | OPEN CUT | 4 | MINE |  |
| MINERAL OCCURRENCE | ESCARPMENT | 4 | OCCURRENCE |  |
| ABANDONED MINE | OPEN CUT | 4 | MINE | QUARRY |
| MINERAL OCCURRENCE | COASTLINE | 3 | OCCURRENCE |  |
| MINERAL OCCURRENCE | DIAMOND DRILLHOLE | 3 | OCCURRENCE |  |
| ABANDONED MINE | MINE TAILINGS | 3 | INFRASTRUCTURE |  |
| ABANDONED MINE | SCREE | 3 | MINE |  |
| OPERATING MINE | OUTCROP | 3 | MINE |  |
| ABANDONED MINE | GRAVEL SCRAPE | 3 | QUARRY |  |
| ABANDONED MINE | SHORELINE/COASTLINE | 3 | WORKINGS |  |
| OPERATING MINE | STREAM/CREEK/RIVER | 3 | WORKINGS |  |
| MINERAL OCCURRENCE | TRACK | 3 | OCCURRENCE |  |
| MINERAL OCCURRENCE | RUBBLE | 2 | OCCURRENCE |  |
| MINERAL OCCURRENCE | BLUFF | 2 | OCCURRENCE |  |
| MINERAL OCCURRENCE | MINE DUMP | 2 | OCCURRENCE |  |
| MINERAL OCCURRENCE | *(null)* | 2 | OCCURRENCE |  |
| CARE AND MAINTENANCE | PITS | 2 | WORKINGS |  |
| ABANDONED MINE | BEACH | 2 | WORKINGS |  |
| OPERATING MINE | OUTCROP | 2 | MINE | QUARRY |
| CARE AND MAINTENANCE | OUTCROP | 2 | MINE |  |
| ABANDONED MINE | PROSPECT | 2 | MINE | QUARRY |
| MINERAL OCCURRENCE | DAM | 2 | OCCURRENCE |  |
| MINERAL OCCURRENCE | GORGE | 2 | OCCURRENCE |  |
| CARE AND MAINTENANCE | OUTCROP | 1 | MINE | QUARRY |
| ABANDONED MINE | CAPPING | 1 | MINE |  |
| *(null)* | QUARRY | 1 | QUARRY |  |
| ABANDONED MINE | BOULDER(S) | 1 | MINE |  |
| CARE AND MAINTENANCE | FLOAT | 1 | MINE |  |
| MINERAL OCCURRENCE | CLIFF | 1 | OCCURRENCE |  |
| ABANDONED MINE | PROCESSING PLANT (OPERATIONAL OR ABANDONED) | 1 | TREATMENT |  |
| ABANDONED MINE | DAM | 1 | INFRASTRUCTURE |  |
| ABANDONED MINE | REEF (ROCKS SUBMERGED AT HIGH TIDE) | 1 | MINE | QUARRY |
| MINERAL OCCURRENCE | BOULDER(S) | 1 | OCCURRENCE |  |
| ABANDONED MINE | COASTLINE | 1 | WORKINGS |  |
| OPERATING MINE | PITS | 1 | WORKINGS |  |
| MINERAL OCCURRENCE | CAPPING | 1 | OCCURRENCE |  |
| ABANDONED MINE | SUB-OUTCROP | 1 | MINE |  |
| ABANDONED MINE | SOIL | 1 | MINE | QUARRY |
| MINERAL OCCURRENCE | RAILWAY CUTTING | 1 | OCCURRENCE |  |
| OPERATING MINE | MINE TAILINGS | 1 | INFRASTRUCTURE |  |
| *(null)* | OUTCROP | 1 | OCCURRENCE |  |
| ABANDONED MINE | FLOAT | 1 | MINE |  |
| MINERAL OCCURRENCE | PERCUSSION DRILLHOLE | 1 | OCCURRENCE |  |
| MINERAL OCCURRENCE | MESA | 1 | OCCURRENCE |  |

#### `au_sa_mindep`

| `site_class_raw` | `status_raw` | `working_type_raw` | rows | rule gives | after quarry rule |
|---|---|---|---:|---|---|
| OCCURRENCE | Not worked | *(null)* | 2,480 | OCCURRENCE |  |
| OCCURRENCE | Abandoned | UG | 1,797 | MINE |  |
| OCCURRENCE | Abandoned | OQ | 1,051 | QUARRY |  |
| OCCURRENCE | Abandoned | DG | 283 | WORKINGS |  |
| OCCURRENCE | Seasonal | OQ | 279 | QUARRY |  |
| OCCURRENCE | Rehabilitated | OQ | 264 | QUARRY |  |
| OCCURRENCE | Rehabilitated | PC | 255 | MINE | QUARRY |
| PROSPECT | Not worked | *(null)* | 241 | PROSPECT |  |
| DEPOSIT | Not worked | *(null)* | 227 | DEPOSIT |  |
| OCCURRENCE | Abandoned | PC | 210 | MINE | QUARRY |
| DEPOSIT | Seasonal | OQ | 128 | QUARRY |  |
| DEPOSIT | Abandoned | UG | 109 | MINE |  |
| DEPOSIT | Seasonal | PC | 91 | MINE | QUARRY |
| DEPOSIT | Active Mine | OQ | 73 | QUARRY |  |
| PROSPECT | Abandoned | UG | 67 | MINE |  |
| OCCURRENCE | Abandoned | *(null)* | 62 | MINE |  |
| PROSPECT | Abandoned | OQ | 60 | QUARRY |  |
| OCCURRENCE | Seasonal | PC | 58 | MINE | QUARRY |
| OCCURRENCE | Seasonal | *(null)* | 55 | MINE | QUARRY |
| OCCURRENCE | Seasonal | DG | 49 | WORKINGS |  |
| OCCURRENCE | Ceased | PC | 46 | MINE | QUARRY |
| DEPOSIT | Seasonal | UG | 41 | MINE |  |
| OCCURRENCE | Abandoned | *(null)* | 40 | MINE | QUARRY |
| OCCURRENCE | Seasonal | UG | 39 | MINE |  |
| DEPOSIT | Care/ Maintenance | UG | 35 | MINE |  |
| OCCURRENCE | Care/ Maintenance | UG | 32 | MINE |  |
| OCCURRENCE | Ceased | OQ | 28 | QUARRY |  |
| DEPOSIT | Active Mine | PC | 27 | MINE | QUARRY |
| DEPOSIT | Active Mine | UG | 24 | MINE |  |
| OCCURRENCE | Recreation | DG | 23 | WORKINGS |  |
| DEPOSIT | Abandoned | OQ | 21 | QUARRY |  |
| DEPOSIT | *(null)* | *(null)* | 19 | DEPOSIT |  |
| OCCURRENCE | Rehabilitated | UG | 19 | MINE |  |
| OCCURRENCE | Unknown | UG | 19 | MINE |  |
| OCCURRENCE | Recreation | UG | 19 | MINE |  |
| OCCURRENCE | Unknown | *(null)* | 19 | OCCURRENCE |  |
| OCCURRENCE | Care/ Maintenance | PC | 19 | MINE | QUARRY |
| OCCURRENCE | Exploration | *(null)* | 18 | OCCURRENCE |  |
| PROSPECT | Seasonal | DG | 18 | WORKINGS |  |
| OCCURRENCE | Care/ Maintenance | OQ | 17 | QUARRY |  |
| OCCURRENCE | Abandoned | UG | 17 | MINE | QUARRY |
| DEPOSIT | Exploration | *(null)* | 15 | DEPOSIT |  |
| OCCURRENCE | Rehabilitated | PC | 15 | MINE |  |
| *(null)* | *(null)* | *(null)* | 14 | UNKNOWN |  |
| OCCURRENCE | Recreation | OQ | 13 | QUARRY |  |
| DEPOSIT | Ceased | UG | 12 | MINE |  |
| PROSPECT | Seasonal | OQ | 12 | QUARRY |  |
| DEPOSIT | Care/ Maintenance | OQ | 11 | QUARRY |  |
| OCCURRENCE | Ceased | UG | 11 | MINE |  |
| DEPOSIT | Rehabilitated | OQ | 10 | QUARRY |  |
| PROSPECT | Rehabilitated | OQ | 10 | QUARRY |  |
| DEPOSIT | Seasonal | UG | 10 | MINE | QUARRY |
| OCCURRENCE | Abandoned | PC | 10 | MINE |  |
| DEPOSIT | Seasonal | PC | 10 | MINE |  |
| PROSPECT | Abandoned | PC | 10 | MINE | QUARRY |
| OCCURRENCE | Not worked | UG | 9 | OCCURRENCE |  |
| PROSPECT | Care/ Maintenance | DG | 9 | WORKINGS |  |
| DEPOSIT | Active Mine | PC | 9 | MINE |  |
| TREATMENT SITE | Rehabilitated | OTH | 9 | TREATMENT |  |
| TREATMENT SITE | Recreation | OTH | 9 | TREATMENT |  |
| PROSPECT | Care/ Maintenance | UG | 8 | MINE |  |
| OCCURRENCE | Care/ Maintenance | DG | 8 | WORKINGS |  |
| PROSPECT | Exploration | *(null)* | 7 | PROSPECT |  |
| PROSPECT | *(null)* | *(null)* | 7 | PROSPECT |  |
| DEPOSIT | Rehabilitated | PC | 7 | MINE | QUARRY |
| PROSPECT | Seasonal | PC | 7 | MINE | QUARRY |
| DEPOSIT | Ceased | OQ | 7 | QUARRY |  |
| DEPOSIT | Recreation | UG | 7 | MINE |  |
| OCCURRENCE | *(null)* | *(null)* | 6 | OCCURRENCE |  |
| DEPOSIT | Ceased | PC | 6 | MINE | QUARRY |
| DEPOSIT | Abandoned | PC | 5 | MINE | QUARRY |
| PROSPECT | Ceased | OQ | 5 | QUARRY |  |
| PROSPECT | Rehabilitated | PC | 5 | MINE | QUARRY |
| DEPOSIT | Active Mine | *(null)* | 5 | MINE |  |
| OCCURRENCE | Rehabilitated | UG | 5 | MINE | QUARRY |
| DEPOSIT | Abandoned | *(null)* | 4 | MINE |  |
| PROSPECT | Abandoned | DG | 4 | WORKINGS |  |
| OCCURRENCE | Unknown | OQ | 4 | QUARRY |  |
| DEPOSIT | Seasonal | DG | 4 | WORKINGS |  |
| OCCURRENCE | Not worked | OQ | 4 | OCCURRENCE |  |
| OCCURRENCE | Ceased | PC | 4 | MINE |  |
| DEPOSIT | Abandoned | UG | 4 | MINE | QUARRY |
| PROSPECT | Seasonal | UG | 4 | MINE |  |
| DEPOSIT | Active Mine | *(null)* | 4 | MINE | QUARRY |
| PROSPECT | Abandoned | *(null)* | 3 | MINE |  |
| OCCURRENCE | Recreation | *(null)* | 3 | MINE |  |
| PROSPECT | Care/ Maintenance | PC | 3 | MINE | QUARRY |
| PROSPECT | Abandoned | PC | 3 | MINE |  |
| TREATMENT SITE | Active Mine | OTH | 3 | TREATMENT |  |
| DEPOSIT | Abandoned | *(null)* | 3 | MINE | QUARRY |
| DEPOSIT | Rehabilitated | UG | 3 | MINE |  |
| TREATMENT SITE | Seasonal | OTH | 3 | TREATMENT |  |
| DEPOSIT | Rehabilitated | PC | 3 | MINE |  |
| DEPOSIT | Abandoned | DG | 2 | WORKINGS |  |
| DEPOSIT | Care/ Maintenance | *(null)* | 2 | MINE |  |
| PROSPECT | Care/ Maintenance | OQ | 2 | QUARRY |  |
| OCCURRENCE | Rehabilitated | DG | 2 | WORKINGS |  |
| OCCURRENCE | Recreation | PC | 2 | MINE | QUARRY |
| OCCURRENCE | *(null)* | OQ | 2 | QUARRY |  |
| *(null)* | Exploration | *(null)* | 2 | UNKNOWN |  |
| PROSPECT | Ceased | UG | 2 | MINE |  |
| DEPOSIT | Care/ Maintenance | PC | 2 | MINE | QUARRY |
| DEPOSIT | Abandoned | PC | 2 | MINE |  |
| DEPOSIT | Care/ Maintenance | UG | 2 | MINE | QUARRY |
| PROSPECT | Abandoned | UG | 2 | MINE | QUARRY |
| PROSPECT | Rehabilitated | UG | 2 | MINE |  |
| TREATMENT SITE | Ceased | OTH | 2 | TREATMENT |  |
| DEPOSIT | Not worked | UG | 2 | DEPOSIT |  |
| DEPOSIT | Active Mine | UG | 2 | MINE | QUARRY |
| PROSPECT | Not worked | OQ | 2 | PROSPECT |  |
| OCCURRENCE | Care/ Maintenance | PC | 2 | MINE |  |
| DEPOSIT | Seasonal | *(null)* | 1 | MINE | QUARRY |
| *(null)* | Active Mine | *(null)* | 1 | MINE | QUARRY |
| PROSPECT | Ceased | *(null)* | 1 | MINE | QUARRY |
| TREATMENT SITE | Abandoned | *(null)* | 1 | TREATMENT |  |
| DEPOSIT | Not worked | OQ | 1 | DEPOSIT |  |
| DEPOSIT | Ceased | PC | 1 | MINE |  |
| PROSPECT | Not worked | PC | 1 | PROSPECT |  |
| DEPOSIT | Recreation | OQ | 1 | QUARRY |  |
| OCCURRENCE | Recreation | UG | 1 | MINE | QUARRY |
| DEPOSIT | Ceased | UG | 1 | MINE | QUARRY |
| OCCURRENCE | Exploration | UG | 1 | OCCURRENCE |  |
| PROSPECT | Ceased | PC | 1 | MINE | QUARRY |
| PROSPECT | Seasonal | PC | 1 | MINE |  |
| DEPOSIT | Care/ Maintenance | DG | 1 | WORKINGS |  |
| DEPOSIT | Rehabilitated | UG | 1 | MINE | QUARRY |
| PROSPECT | Seasonal | *(null)* | 1 | MINE | QUARRY |
| DEPOSIT | Ceased | *(null)* | 1 | MINE | QUARRY |
| OCCURRENCE | Rehabilitated | *(null)* | 1 | MINE | QUARRY |
| PROSPECT | Ceased | PC | 1 | MINE |  |
| OCCURRENCE | Seasonal | UG | 1 | MINE | QUARRY |

#### `au_tas_minocc`

| `site_class_raw` | `status_raw` | rows | rule gives | after quarry rule |
|---|---|---:|---|---|
| Mine or Prospect | Abandoned | 2,254 | MINE |  |
| Mine or Prospect | Abandoned | 1,622 | MINE | QUARRY |
| Mine or Prospect | Prospect | 983 | PROSPECT |  |
| Mine or Prospect | Occasionally Operating | 754 | MINE | QUARRY |
| Mine or Prospect | Fully Operating | 538 | MINE | QUARRY |
| Mine or Prospect | Unknown | 380 | UNKNOWN |  |
| Mineral Occurrence | Mineral occurrence | 370 | OCCURRENCE |  |
| Area of alluvial workings | Abandoned | 362 | WORKINGS |  |
| Area of alluvial workings | Mineralised area | 323 | WORKINGS |  |
| Mine or Prospect | New area | 137 | PROSPECT |  |
| Mine or Prospect | Non-operating | 75 | MINE |  |
| Mine or Prospect | Mineralised area | 62 | OCCURRENCE |  |
| Mine or Prospect | Non-operating | 44 | MINE | QUARRY |
| Mine or Prospect | Fully Operating | 41 | MINE |  |
| Mine or Prospect | *(null)* | 38 | UNKNOWN |  |
| Mineral Field | Mineralised area | 38 | AREA |  |
| Mineral Occurrence | Mineralised area | 37 | OCCURRENCE |  |
| Mineral Occurrence | *(null)* | 35 | OCCURRENCE |  |
| Mineral Occurrence | Abandoned | 32 | MINE |  |
| Area of alluvial workings | Prospect | 28 | WORKINGS |  |
| Mineral Occurrence | Prospect | 23 | PROSPECT |  |
| Area of alluvial workings | Mineral occurrence | 21 | WORKINGS |  |
| Mine or Prospect | Mineral occurrence | 19 | OCCURRENCE |  |
| Mineral Field | Abandoned | 13 | AREA |  |
| Mine or Prospect | Occasionally Operating | 12 | MINE |  |
| Mineral Field | *(null)* | 11 | AREA |  |
| Mineral Occurrence | Unknown | 9 | OCCURRENCE |  |
| Mineral Field | Prospect | 8 | AREA |  |
| Area of alluvial workings | *(null)* | 6 | WORKINGS |  |
| Tailings | Abandoned | 6 | INFRASTRUCTURE |  |
| Tailings | Prospect | 3 | INFRASTRUCTURE |  |
| Area of alluvial workings | Unknown | 2 | WORKINGS |  |
| Area of alluvial workings | Non-operating | 2 | WORKINGS |  |
| Mineral Occurrence | New area | 2 | PROSPECT |  |
| Mineral Field | Fully Operating | 2 | AREA |  |
| Mineral Field | Occasionally Operating | 1 | AREA |  |
| Tailings | *(null)* | 1 | INFRASTRUCTURE |  |
| Tailings | Mineralised area | 1 | INFRASTRUCTURE |  |
| Area of alluvial workings | Occasionally Operating | 1 | WORKINGS |  |
| Tailings | Non-operating | 1 | INFRASTRUCTURE |  |
| Mineral Field | Non-operating | 1 | AREA |  |

#### `au_vic_mineralp`

| `site_class_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| Minor Deposit | 294 | DEPOSIT |  |
| Occurrence | 270 | OCCURRENCE |  |
| Major Deposit | 44 | DEPOSIT |  |
| *(null)* | 12 | UNKNOWN |  |

#### `au_vic_minsite`

| `site_class_raw` | rows | rule gives | after quarry rule |
|---|---:|---|---|
| Production Centre | 16,656 | MINE |  |
| Extractive Ind. Interest Area | 907 | AREA |  |
| Occurrence | 632 | OCCURRENCE |  |
| Production Centre | 460 | MINE | QUARRY |
| Resource Area | 139 | AREA |  |

#### `au_wa_minedex`

| `site_class_raw` | `working_type_raw` | rows | rule gives | after quarry rule |
|---|---|---:|---|---|
| Mine | Unspecified | 12,264 | MINE |  |
| Mine | Openpit | 4,954 | MINE |  |
| Prospect | Drillhole | 4,171 | PROSPECT |  |
| Deposit | Unspecified | 3,646 | DEPOSIT |  |
| Mine | Openpit | 3,186 | MINE | QUARRY |
| Occurrence | Unspecified | 2,534 | OCCURRENCE |  |
| Other | Environment | 1,834 | OTHER |  |
| Infrastructure | Dump (waste) | 1,647 | INFRASTRUCTURE |  |
| Occurrence | Outcrop | 1,534 | OCCURRENCE |  |
| Prospect | Unspecified | 1,382 | PROSPECT |  |
| Mine | Shaft | 1,132 | MINE |  |
| Target | Untested | 953 | OTHER |  |
| Infrastructure | Processing Plant | 941 | TREATMENT |  |
| Infrastructure | Tailings storage facility | 851 | INFRASTRUCTURE |  |
| Prospect | Outcrop | 604 | PROSPECT |  |
| Mine | Shallow workings | 498 | WORKINGS |  |
| Target | Tested | 474 | OTHER |  |
| Mine | Decline | 453 | MINE |  |
| Mine | Borrow Pit | 422 | QUARRY |  |
| Mine | Scraping-Detecting area | 414 | WORKINGS |  |
| Infrastructure | Stockpile | 414 | INFRASTRUCTURE |  |
| Occurrence | Drillhole | 406 | OCCURRENCE |  |
| Infrastructure | Road | 367 | INFRASTRUCTURE |  |
| Infrastructure | Handling-loading-storage | 336 | INFRASTRUCTURE |  |
| Prospect | Shallow workings | 333 | PROSPECT |  |
| Infrastructure | Town/Village/Camp | 297 | INFRASTRUCTURE |  |
| Infrastructure | Building | 251 | INFRASTRUCTURE |  |
| Infrastructure | Power Plant | 215 | INFRASTRUCTURE |  |
| Prospect | Costean/Trench | 185 | PROSPECT |  |
| Occurrence | Other | 162 | OCCURRENCE |  |
| Mine | Unspecified | 158 | MINE | QUARRY |
| Infrastructure | Borefield | 151 | INFRASTRUCTURE |  |
| Infrastructure | Other | 135 | INFRASTRUCTURE |  |
| Infrastructure | Pipeline | 128 | INFRASTRUCTURE |  |
| Mine | Tailings storage facility | 127 | INFRASTRUCTURE |  |
| Occurrence | Shallow workings | 117 | OCCURRENCE |  |
| Mine | Dryblowing area | 109 | WORKINGS |  |
| Infrastructure | Airstrip | 91 | INFRASTRUCTURE |  |
| Mine | Costean/Trench | 81 | WORKINGS |  |
| Infrastructure | Port | 70 | INFRASTRUCTURE |  |
| Infrastructure | Dump (unspecified) | 66 | INFRASTRUCTURE |  |
| Mine | Stope | 63 | MINE |  |
| Infrastructure | Pond | 62 | INFRASTRUCTURE |  |
| Infrastructure | Dam | 49 | INFRASTRUCTURE |  |
| Prospect | Other | 48 | PROSPECT |  |
| Mine | Heap leach pad | 43 | TREATMENT |  |
| Mine | Pond | 35 | INFRASTRUCTURE |  |
| Occurrence | Costean/Trench | 25 | OCCURRENCE |  |
| Mine | Stockpile | 24 | INFRASTRUCTURE |  |
| Infrastructure | Railway | 24 | INFRASTRUCTURE |  |
| Prospect | Scraping-Detecting area | 18 | PROSPECT |  |
| Mine | Adit | 17 | MINE |  |
| Mine | Dump (waste) | 15 | INFRASTRUCTURE |  |
| Other | Other | 13 | OTHER |  |
| Mine | Other | 12 | MINE |  |
| Infrastructure | Unspecified | 9 | INFRASTRUCTURE |  |
| Mine | Dredging Area | 8 | WORKINGS |  |
| Occurrence | Scraping-Detecting area | 8 | OCCURRENCE |  |
| Prospect | Dryblowing area | 4 | PROSPECT |  |
| Mine | Shaft | 3 | MINE | QUARRY |
| Infrastructure | Environment | 3 | INFRASTRUCTURE |  |
| Geological Observation | Outcrop | 2 | OTHER |  |
| Geological Observation | Unspecified | 2 | OTHER |  |
| Mine | Dump (unspecified) | 2 | INFRASTRUCTURE |  |
| Infrastructure | Well | 1 | INFRASTRUCTURE |  |
| Geological Observation | Other | 1 | OTHER |  |
| Unknown | Unspecified | 1 | UNKNOWN |  |
| Other | Dump (unspecified) | 1 | INFRASTRUCTURE |  |
| Occurrence | Borrow Pit | 1 | OCCURRENCE |  |
| Other | Unspecified | 1 | OTHER |  |
| Infrastructure | Tunnel | 1 | INFRASTRUCTURE |  |
