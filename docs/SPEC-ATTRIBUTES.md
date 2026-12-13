# Site attributes: what to capture, in what order (A1.8)

**Status:** proposed, 2026-12-13. This is the capture list: each attribute's sources, coverage and parsing rule, ranked by
what a reader sees in the explorer soonest. **How values, provenance, confidence and absence are stored, and the
contract, are [SPEC-UOD.md](SPEC-UOD.md) (D77); every step below builds "per SPEC-UOD".** The field-by-field audit
of every source is generated in [SOURCE-ATTRIBUTES.md](SOURCE-ATTRIBUTES.md) by `scripts/source_attributes.py`;
the proposed mapping lines it measures are in [`attributes-proposed/`](attributes-proposed/), and every related
table found (endpoint, rows, key, paging, licence, state) is in
[`attributes-proposed/related.yaml`](attributes-proposed/related.yaml). Numbers are on the committed data at `3e5e59c`.

## Ranked capture list

Gold sites are counted through the committed `site_members`. "In bronze" means already committed and only unmapped;
"related" means a publisher table not fetched today, joined by key (reachable by plain requests unless marked).

| # | What the reader sees | Attribute | Source and fields | Rule | Provenance | Gold sites | Step |
|---|---|---|---|---|---|---:|---|
| 1 | **Depth facet, Queensland** | depth, length, width of workings (m) | QLD `work_extent` (in bronze): "12 LONG, 3 WIDE AND >5 DEEP" | `dimensions_v1`; no unit = metres; `>` lower bound; L/W/D abbreviations; depth over 2,500 m dropped | derived | 10,340 depth (1,517 at 30 m or more, 1,471 abandoned mines); 10,115 length; 9,377 width | A1.8b + c |
| 2 | Depth facet, Victoria | depth, mined length (m) | VIC `depth`, `minedleng` (in bronze; -999 and 0 = unknown) | number | source | 2,785; 824 | A1.8b + c |
| 3 | Openings and remediation on Queensland mines | openings by type, remediation | QLD AbandonedMines layer 45 by `minocc_id` (8,038 openings, about 1,500 sites; no depth) | features (A1.3b) | source | about 1,500 | A1.3b, A1.8i |
| 4 | Depth and size facets, NSW | depth, length, width, size class, workings text | NSW `mineral_occurrence_deposit_class` (related, 30,898 rows; `occurrence_id` = MineView id, 13,802 of 13,811) | number; size ladder VLG 5, LGE 4, MED 3, SML 2, OCC 1 | source | 2,765 depth; 13,802 size | A1.8e |
| 5 | Drawer: publisher page, references, operator | detail URL; references; operator | WA `web_link`, TAS `DETAILS`; VIC `ref_ids`/`plan_nos`, SA `main_reference`, TAS `REPORT_REFERENCES`; GA `COMPANIES`, MineView `owner` (all in bronze) | text, split | source | 56,887; 29,742; 3,193 | A1.8d |
| 6 | Tonnage facet (production) | production quantity (t), commodity, period | VIC `prod`/`prod_units`/`prod_comm` and `gold_ore_t` (in bronze); WA MINEDEX `SiteProduction` (related, 27,606 rows on 11,998 sites, 1851 to 2002) | aligned lists, troy oz to t; per period | source | 3,991; then about 16,000 | A1.8b + c; A1.8f |
| 7 | Tonnage facet (resources) | resource and reserve (t), grade, category, year | WA `ResourceEstimates` (74,644 rows, 5,034 sites); GA `ama:ReservesAndResources` (19,849 rows, 2,600 deposits); SA contained resource and reserve layers (355 rows, 261 deposits) | latest estimate; units to t and g/t or % | source | about 7,900 | A1.8f, g, h |
| 8 | Production and resource flags | recorded, no quantity | SA `db_production` 2,316, `db_resource_reserve` 958; TAS `RESOURCES` 377 (in bronze) | flag | source | 3,651 | A1.8d |
| 9 | Size from tonnage; NT orebody | size class; orebody dimensions | GA `ama:MineralDepositsSizes` (1,796); NT `DEPTH`/`LENGTH`/`WIDTH` (in bronze; orebody, not workings, per MODAT documentation) | number | source | 1,796; 752 / 1,503 / 1,436 | A1.8g; A1.8d |
| 10 | Later | production and resource text; NT full database; QLD major mines | NSW, NT, TAS text (`production_text_v1`); NT MODAT `.accdb` (production 1,160 periods, citations 6,071, open-cut dimensions about 670); QLD MINOCC zip (696 QMIN sites) | rules; an Access reader; **in progress**: the QLD zip answers a firewall challenge from the cloud (D65) | source / derived | | A1.8j, k |

Derivable deterministically from these (SPEC-UOD section 6): era from opening year or the first production period (a
second input to A1.4's era); size class from production or resource tonnage where a source grades none; depth bands
(under 10, 10 to 30, 30 m and more) for the facet; `not_applicable` depth for occurrences never worked.

## Judgement calls for the lead

1. QLD `work_extent` numbers without a unit are metres (5,554 of the depths); VIC `depth` and `minedleng` are metres
   (converted feet such as 30.5, 61.0, 91.4). No publisher definition was found for either.
2. VIC `gold_p_gms` repeats `prod` in grams (15 oz = 466 g), so it is not mapped twice; `ore`/`ore_units` stay in
   bronze (units S and C undefined).
3. NT `DEPTH`, `LENGTH`, `WIDTH` are orebody dimensions (NTGS Record 1999-002 p. 11): never depth of workings.
4. GA MineView `startDate`/`endDate` are not opening and closure years: 754 of 1,069 are 2010 or later and they sit on
   feasibility projects. Left in bronze.
5. Existing silver columns (`has_production`, `discovery_year`) are not refilled; new evidence is new attributes.
6. Licence leads, not acted on: the SARIG catalogue's licence field says CC-BY-4.0 for SA's layer and service (D5);
   Tasmania's service iteminfo says CC BY 3.0 AU.

## What A1.4 B2 and B3 need from the attribute side

- **B2 (silver):** nothing to build for attributes. Its brief should reserve the attribute ids above in the SPEC-UOD
  registry (`depth_m`, `length_m`, `width_m`, production, resources, `size_class` from related tables,
  `year_opened`, `year_closed`, `operator`, `references`, `detail_url`), so that silver and the contract carry them
  as `unknown` from the start and each A1.8 step only fills values.
- **B3 (gold):** emit those attributes as `unknown` with their companions per SPEC-UOD, so A1.8c adds values, not
  columns. Gold `size_class` survivorship should accept a related-table size (NSW, GA) where no member's own row
  grades one.

## Steps

A1.8a attribute functions (`dimensions_v1`, units) from `scripts/source_attributes.py`; A1.8b QLD and VIC in silver;
A1.8c gold and the Depth facet (**data release**); A1.8d the rest already in bronze (**release**); A1.8e record sources
and NSW (**release**); A1.8f, g, h WA, GA, SA tables (**release** each); A1.8i features into depth after A1.3b;
A1.8j, k text rules, TAS and NT tables, the QLD zip. Acceptance per step is the coverage in SOURCE-ATTRIBUTES.md
(exact when the source's manifest is unchanged, else within 1% or 20 rows), all per SPEC-UOD. Steps that touch
`schema.py`, `pipeline.py` or `gold.py` queue behind A1.3 (#42), B2, B3 and A1.3b; mapping-only steps run in
parallel and merge one at a time.
