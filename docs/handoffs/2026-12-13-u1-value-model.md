# Handoff: U1, the value model on the existing attributes

Branch `claude/u1-value-model`, from `main` at `7e189bf`, merged with `main` once before the PR. Spec:
`docs/SPEC-UOD.md` (D77), step U1.

## Done
- `catalog/ontology/attributes.yaml`: the registry. 14 site attributes and 7 feature attributes carry
  companions; the other columns (keys, `*_raw`, bookkeeping) are entries with `role: key|raw|meta` and have none.
- `catalog/ontology/derivations.yaml`: the two rules already in use, `is_legacy_from_status` and
  `site_from_nearest_position` (the feature link).
- `src/ama/values.py`: codes, `q`/`grade`, derived and inferred confidence, `corroborate`, `independent`
  (copies count once), `basis_key` and `analysis_id`. `src/ama/attributes.py`: registry reader, companion
  columns, silver, gold-site and gold-feature writers, `basis.json` and `coverage.json` content.
- `schema.py`: `SILVER`, `GOLD_SITES`, `SILVER_FEATURES`, `GOLD_FEATURES` are the old column lists (now
  `*_BASE`) plus the companions; `SCHEMA_VERSION` 6. `transform.py` and `gold.py` write them;
  `PIPELINE_VERSION` 9 and the registry fingerprint is in the pipeline's `source_cfg`.
- `data/gold/` gains `attributes.json`, `basis.json` (100 bases), `coverage.json`, all in `index.json`.
- Tests: `tests/test_uod_contract.py` (the seven contract points), `tests/test_values.py`. Silver was
  regenerated in place with `python -m ama.attributes` because `raw/` is not in this checkout; gold with
  `python -m ama.gold`. `python -m ama.explore` writes the same bytes as before.

## Proof that nothing else moved
Comparison against `main`, base columns only: 232 silver files (88 site, 144 feature), 10 gold site files,
2 gold feature files and `site_members.parquet` are identical column for column and row for row;
136,563 site ids, 147,949 members, `points/*.json`, `regions.json`, `sources.json` and
`explore/all.json` are byte-identical. Added columns per file: silver 43 (sites) and 18 (features), gold
56 (sites) and 21 (features). 311 tests pass; `ama.checks` 0 errors, 0 drift.

## Sizes (bytes, before to after)
| | before | after | largest file after |
|---|---|---|---|
| gold sites (10 files) | 6,444,862 | 11,389,706 | 4,057,864 |
| gold features (2) | 5,057,357 | 5,299,479 | 4,491,041 |
| `site_members.parquet` | 1,873,570 | 1,873,570 | |
| silver sites (88) | 8,531,539 | 9,796,826 | 213,348 |
| silver features (144) | 8,815,586 | 9,713,883 | 75,093 |
| `explore/all.json` | 9,579,565 | 9,579,565 | |
| `data/gold` in total | 29,769,607 | 35,034,652 | |
Gold sites grow 77 percent, mostly the `__member` strings (one `site_uid` per attribute per site). Every file is
far under 25 MB. If this matters, `__member` could become an index into `site_members` (a spec change).

## Where the spec was silent or wrong (decisions made, please check)
1. **"Every existing column" is every attribute.** Ids, `*_raw`, `licence`, `row_hash`, counts and lists of
   sources get a registry entry (`role`) but no companions. `coord_crs_src` and `admin1_reported` are `meta`.
2. **Corroboration has nothing to collapse.** No catalogue source declares `derived_from`, so federal rows that
   copy state rows count as independent voices: 4,414 sites show a `name` confidence of 0.99 and 2,255 a
   `status` confidence above 0.9. Declaring `derived_from` on the `au_nat_*` sources (a catalogue edit, not mine)
   fixes it; the arithmetic is tested.
3. **`is_legacy` for an unknown status** stays False (values may not change), so it is `derived` with
   confidence 0, not `unknown` (which would require a null value).
4. **No qualifier tables exist**, so a source value's confidence is its mapping line's. Position is the lower of
   lon and lat; its accuracy is a note (`accuracy_m=N`). VIC shafts' constant `feature_type: SHAFT` has no
   mapping confidence and is 1.0. `feature_type` `OTHER` (131,032 WA rows) is `source`: the enum has no UNKNOWN.
5. **Notes**: only `position` (accuracy) and `status`, `working_type`, `primary_commodity_code` (a
   "differs in <sources>" disagreement) declare `note_kinds`. `name` and `description` would differ on every merge.
6. **`__member` is omitted on gold features** (the row is the record); the spec says gold only, meant sites.
7. **Region from a source's own state column** (`admin1_reported`) is `source` with that mapping line's
   confidence; a catalogue region is `source` at 1.0 with a `catalogue` basis.
8. **`gold.write` always writes** `attributes.json`, `basis.json` and `coverage.json`, because
   `test_features_change_no_site_file` lists the files it owns and compares them with the committed set.
9. **`config.ontology()` skips `attributes` and `derivations`**: they live in `catalog/ontology/` as the spec says
   but are not vocabularies, and `test_ontology.py` (not edited) requires every file there to be one.
10. **Basis keys are the first 31 bits of a hash**, not 0..n, so silver buckets and gold agree without shared
    state; `all_bases` fails on a collision. `analysis_id` follows SPEC-VERSIONING's format.

## Not done
- "Changing a rule without a version bump fails CI": no checksum pin yet (two rules). Add it with U2's rules.
- The SPEC-ONTOLOGY rules (era, kind, quarry, size) are not applied to data, so are not registered (U2).
- The explorer's packed provenance byte and any UI (U3). No `applies_when` rules, so `not_applicable` is unused.
- The pipeline was not run from `raw/` (no raw, no network). Silver companions are a pure function of the
  committed base row and its mapping, tested for all 232 files; CI's full rebuild will confirm the bytes.

## U2 must read first
SPEC-UOD sections 4 to 6 and `src/ama/attributes.py`. Adding an attribute is one registry entry plus its mapping
lines; add it to `schema.py`'s `*_BASE` list, then `python -m ama.attributes`, `python -m ama.gold` and
`python -m ama.explore`.
