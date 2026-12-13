# Handoff: the Depth facet (A1.8a, b, c) and the `derived_from` fix

Branch `claude/depth-facet`, from `main` at `8371697` (U1), merged with `origin/main` before the PR. Specs:
`docs/SPEC-ATTRIBUTES.md` rows 1 and 2, `docs/SPEC-UOD.md`.

## What a visitor sees
A Depth facet in the explorer (under 10 m, 10 to 30 m, 30 m and more, Unknown; URL `dp=`), and a Depth line in the
site drawer: the value (with "at least", "at most" or "about" where the text said so), how it is known (stated by the
publisher, or read from the publisher's text) and its confidence grade. Queensland and Victoria only; every other
source's depth is `unknown`.

## Done
- `src/ama/measure.py`: `dimensions_v1` (promoted from `scripts/source_attributes.py`, which now imports it), units
  (`to_metres`), `parse_field`. `<` and "UP TO" are now `at_most` (the script had called them approximate).
- Registry: `depth_m` (facet: bands from `edges: [10, 30]`), `length_m`, `width_m`: site, silver and gold, survivorship
  `max` (the greatest across members; its own provenance, confidence and note travel with it), `note_kinds: [bound]`
  (`at_least`, `at_most`, `approx`, `range`). Rule `dimensions_v1` v1 (reliability 0.8) in `derivations.yaml`.
- Mappings: QLD `work_extent` is `derived` (`op: parse`, basis the rule, confidence 0.8 times the line's confidence 1.0,
  times 0.9 for a bound, approximation or range, which makes those `medium`). VIC `depth`, `minedleng` are `source`
  (`-999` and `0` are unknown, confidence 0.8). `max_valid` drops text slips (depth over 2,500 m, length over 20,000 m,
  width over 5,000 m). The mappings' `mapping_version` stays 1: only lines were added.
- `transform.silver_table` runs `parse` lines and hands each row's qualifier to `attributes.add_companions`, which keeps
  the qualifier already in a silver file's `__note`, so companions stay a function of the file
  (`test_silver_companions_are_a_function_of_the_base_row_and_its_mapping`). The `float` op gained `min_valid` and
  `max_valid`.
- `python -m ama.attributes` now also brings silver to a changed schema: for a source whose mapping states a new column it
  rebuilds that source's silver from committed bronze, checks every column the file already had is identical (except
  `row_hash`, which hashes raw records that bronze does not keep), and takes only the new columns.
- Gold and `explore/all.json` regenerated; the explore file gains `depth` (`edges`, `values`, `labels`, `i`).
- Explorer: facet, URL state, chip, drawer line, one smoke assertion. No source or region is named in `site/`: the band labels, the words for a provenance code and for a bound come from the registry (`attributes.yaml`) through `explore/all.json`, and the facet states its coverage generically ("known for N of M", from the facet counts), naming no source or region; a smoke assertion checks the facet text holds no region code, name or source id. To make the rail fit (the existing 'fits without scrolling' assertion), the commodity list shows 5 rows (was 6) and the static 'not in the sources yet' line is gone (the "30 m and more" count equals a brute-force
  count over the facet file). "No depth, tonnage or size in the sources yet" became "No tonnage or size".
- `derived_from` on `au_nat_mineview`, `au_nat_deposits`, `au_nat_occurrences` (the nine state site sources).
  `values.independent` now collapses a national source into the first listed parent that is among the site's voters, and
  leaves it alone when none is (the first-parent rule alone would have collapsed it into one fixed state for every site).

## Numbers (committed data)
| | Queensland | Victoria |
|---|---|---|
| silver rows with depth | 10,340 | 2,785 |
| gold sites with depth | 10,340 | 2,785 |
| gold sites with depth at 30 m or more | 1,517 | 1,905 |
| gold sites with length, width | 10,115, 9,377 | 824, 0 |

These equal `docs/SOURCE-ATTRIBUTES.md` exactly (10,340; 2,785; 1,517; 10,115; 9,377; 824). In `explore/all.json`:
6,150 under 10 m, 3,553 from 10 to 30 m, 3,422 at 30 m or more, 122,838 unknown (135,963 sites).

Corroboration (`derived_from`): sites with `name` confidence 0.99, **4,414 before, 2,585 after**; `status` above 0.9,
2,255 before, 1,064 after. Only confidences changed; no value, id or member did. The remainder are mostly GA layers
agreeing with each other (`au_nat_deposits` with `au_nat_occurrences`): no state record is present, and whether two GA
layers are one voice is for the owner to say (not declared).

## Proof that nothing else moved
Gold: 136,563 sites, 147,949 members; `site_members.parquet` byte-identical; every pre-existing base column of all 10
gold site files equal to `main`; the only companion columns that differ are `name`, `status` and `is_legacy`
confidences (the `derived_from` effect). Silver: for the 88 site files every pre-existing column equals `main`
(`name__confidence` and the like are recomputed, not changed).

## Sizes (bytes, before to after)
| | before | after |
|---|---|---|
| `explore/all.json` | 9,579,565 | 9,851,818 |
| gold sites (10 files) | 11,389,706 | 11,708,527 |
| largest gold file | 4,057,864 | 4,060,471 |
| silver sites (88 files) | 9,796,826 | 10,280,237 |
| `data/gold` in total | 35,034,652 | 35,636,044 |

## Where the spec was silent (decisions made, please check)
1. Qualifier multipliers (0.9 for a bound, approximation or range) and the rule's reliability (0.8) are hypotheses, as
   SPEC-UOD section 6 says of all reliabilities; they live in the mapping and `derivations.yaml`.
2. "Derived" for QLD: SPEC-ATTRIBUTES says derived; the basis is therefore the rule, not the field, so the basis does
   not name `work_extent`. The record is found through `depth_m__member`.
3. `max` for gold depth: SPEC-UOD names "greatest depth". A bound's value is its stated number (a ">30" is 30 for the band).
4. `test_values.test_registry_is_well_formed` required a rule's `output` to be one attribute; it now allows a list
   (`dimensions_v1` gives three).
5. VIC depth of 30 m or more is 1,905 sites; the brief gave only the Queensland figure.
6. No raw is in the checkout, so silver was brought forward from bronze as above; CI's full rebuild from raw should give
   the same bytes.
7. `SCHEMA_VERSION` is 8 (sites gain three columns; additive). Merged with `main` after #49 (schema 7) and #52.
8. Every committed silver and gold file is what the current code writes (same writer as the pipeline). U1's committed site silver differed from a fresh rebuild by a few bytes of embedded Arrow schema with identical table content; rewriting them here removes that byte difference, which is expected and content-identical.
