# Model diff: gold before and after the canonical model (L3b step 9)

Generated 2026-12-13 by comparing the committed gold (before) with `python -m ama.gold` after `python -m ama.model`
built the canonical layer for the three Queensland products. Resolution reads the matching silver (the committed
silver, equal to the stage-A compatibility silver); survivorship reads the full compatibility silver of
`au_qld_minocc` (`data/silver_full/au_qld_minocc/`, committed so gold rebuilds from git; `compat.compat_full`).

## Identity

| Check | Result |
|---|---:|
| gold sites before / after | 136,563 / 136,563 |
| `ama_id` lost / new | 0 / 0 |
| members lost / new | 0 / 0 |
| features whose `ama_id` changed, lost or new | 0 of 232,208 |

No existing `ama_id`, member or `feature_uid` changed. No new site or feature enters gold in this build: the coal
sites (406), the 9 sites only in the 2017 release and the 11,710 new workings are in the canonical layer and the views
only (see "Not built" below).

## Existing columns, by anchor source

Only columns with any difference are listed; every other column of every site is unchanged. "Filled" = unknown before
(null, empty list or UNKNOWN) and known after; "emptied" = known before and unknown after; "changed" = known before and
a different known value after.

| Column | Source | Unchanged | Filled | Emptied | Changed |
|---|---|---:|---:|---:|---:|
| `has_production` | au_qld_minocc | 16,244 | 5,136 | 0 | 0 |
| `depth_m` | au_qld_minocc | 21,122 | 257 | 1 | 0 |
| `alt_names` | au_qld_minocc | 21,278 | 93 | 0 | 9 |

Companions follow their values: each filled value's `__provenance` is `derived`, its `__confidence` and `__basis` the
rule's (`has_production_from_activities_v1` 0.95; `depth_phrase_v1` 0.6 times the line's; `former_name_v1` 1.0), and
its `__member` the `au_qld_minocc` member.

- **Emptied 1: Albion** (`AMA-A64E6TW247`, `au_qld_minocc:578045`): `depth_m` 2,015 m deprecated by
  `depth_consistency_v1` (115 m long, 15 m wide), in both releases; length and width stay. This is the one listed
  correction (SPEC-MODEL 7.5).
- **Changed 9 (`alt_names`)**: sites whose list already held another member's alternative name; the 2017 former name
  is added to the union. These are 9 of the 102 expected former names (SPEC-MODEL 9.4), not changed values.
- **`has_production` 5,136**: exactly the expected figure.
- **`depth_m` +257 against the forecast +156**: by source of the filling statement, `Text` 234 (the four kinds the
  mapping runs `depth_phrase_v1` on, over the joined texts of `text_join_v1`), layer 12 `work_extent_comments` 18, and
  `MineHist` comments 5. The forecast's 156 counted Text rows before joining and the narrower kind list of
  rules.yaml (WORKINGS, HISTORY, REMARKS); outside the 1 % band, so it is explained here and reported to the lead.
  A further depth phrase (1,800 m, `au_qld_minocc:494086`, MineHist) is deprecated by `depth_consistency_v1` and fills
  nothing.

## File sizes (25 MB limit)

| File | Before (bytes) | After (bytes) |
|---|---:|---:|
| `data/gold/sites/AU/AU-QLD.parquet` | 2,197,229 | 2,242,811 |
| `data/silver_full/au_qld_minocc/part-0.parquet` | (new) | 1,199,754 |

Every other gold file is byte-identical. `attributes.json` and `basis.json` gain the derivations folded from
`catalog/model/rules.yaml` (step 10); `coverage.json` is recounted.

## Not built in this step

The attach-only source entries (`au_qld_coal`, `au_qld_minocc_db`) and feature sources (`au_qld_am`, `au_qld_am_ugw`,
`au_qld_am_ugo`) in `catalog/sources/au.yaml`, and their compatibility silver, are not added: no new site or feature is
in gold yet. The SPEC-MODEL 9.2 columns and SCHEMA_VERSION 9 are not added.

## Gold superset (SCHEMA_VERSION 9, 2026-12-14)

Gold sites gain 275 columns in all (36 value columns after `licences`, each with companions). Every site attribute of
`catalog/model/attributes.yaml` declares `gold:`: 34 are gold columns, 8 name why not and where they are shown
(`working_presence`, `working_count`, `production_total`: views; `orientation`, `narrative`: site page; `historic_tenure_ref`:
relation; `coal_layer`: record). New catalogue sources: `au_qld_coal` (406 sites, attach-only), `au_qld_minocc_db` (9 sites,
attach-only; 2 attach to an existing site, AMA-3YYJ5A53MN and AMA-A6I4KLSWU6, kept attach-only by the lead's decision of 2026-12-14; 7 are new sites), `au_qld_am` (3,090 features), `au_qld_am_ugw` (8,345 features).
Layer 62 (275 outlines) stays in the views: one bucket of 275 rows cannot meet the feature contract (1,000 to 2,500 rows per bucket).

Existing columns of every existing site are unchanged (all regions compared with the committed files); 413 new QLD sites; 0
members lost or moved; the two sites that gain a 2017-only member change only `member_count`, `sources`, `commodity_codes`
and their companions. Features: QLD 10,439 to 21,874; other regions unchanged.

| Column | QLD sites with a value | All gold sites |
|---|---:|---:|
| `has_resource` | 818 | 9,619 |
| `site_kind` | 406 | 406 |
| `commodity_symbols` | 21,786 | 21,786 |
| `commodity_groups` | 21,786 | 21,786 |
| `working_types` | 15,602 | 15,602 |
| `working_realms` | 15,602 | 15,602 |
| `size_class` | 21,524 | 21,524 |
| `size_basis` | 0 | 0 |
| `era` | 0 | 5,963 |
| `primary_commodity` | 21,783 | 21,783 |
| `commodity_size_classes` | 21,376 | 21,376 |
| `main_commodity_size` | 21,346 | 21,346 |
| `exploration_status` | 5,182 | 5,182 |
| `first_worked_year` | 5,279 | 5,279 |
| `last_worked_year` | 5,279 | 5,279 |
| `exposure_type` | 21,782 | 21,782 |
| `site_groups` | 1,016 | 1,016 |
| `locality` | 21,729 | 21,729 |
| `location_method` | 21,362 | 21,362 |
| `field_checked` | 461 | 461 |
| `record_updated` | 21,772 | 21,772 |
| `record_created` | 21,700 | 21,700 |
| `in_current_release` | 9 | 9 |
| `host_units` | 17,873 | 17,873 |
| `host_ages` | 17,863 | 17,863 |
| `host_lithology` | 16,486 | 16,486 |
| `deposit_model` | 17,500 | 17,500 |
| `deposit_model_detail` | 15,370 | 15,370 |
| `mineralisation_age` | 11,651 | 11,651 |
| `ore_minerals` | 16,627 | 16,627 |
| `ore_observations` | 8,197 | 8,197 |
| `deposit_form` | 17,513 | 17,513 |
| `deposit_expression` | 4,638 | 4,638 |
| `alteration` | 4,395 | 4,395 |
| `web_links` | 1,078 | 1,078 |
| `document_count` | 18,582 | 18,582 |

`size_basis` has no statements yet (no Queensland column states what was graded); `era` follows the discovery year (SPEC-ONTOLOGY 7), which no Queensland record gives.
