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
