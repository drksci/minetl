# Handoff: Track A step A1.4, design (harmonise to the ontology)

Written 2026-12-13 at the end of the A1.4 design session (DECISIONS D72). This was a docs-only pull
request: nothing under `src/`, `data/`, `site/` or `tests/` changed. A1.3 was being built in parallel,
in its own session.

## What was done
- **`docs/SPEC-ONTOLOGY.md`**: the design for `site_kind`, commodity symbols and groups, working
  types with an underground and surface realm, `size_class` with its basis, and `era`. It covers silver and gold columns, survivorship, the published
  `data/gold/ontology.json`, checks, tests, and a three-step build plan with acceptance numbers.
  Appendix A lists every distinct raw combination per source with its count and term.
- **Extension at the lead's request (D74, `workings` scale)**: section 6A. `working_type` v2 gives
  every term a `realm` (new vocabulary `working_realm`: UNDERGROUND, SURFACE, INFRASTRUCTURE,
  EXPLORATION, OTHER) and adds 5 terms, including SUBSIDENCE so that the A1.3 `feature_type` values are
  all `working_type` terms. There is a complete per-source map for the 7 sources with a working field.
  Section 6A.3 is a depth and extent coverage table. No depth column is added; that stays with A1.8.
- **`docs/ontology-proposed/`**: draft vocabularies (`site_kind` v2, `commodity` v2, `commodity_group`
  v1, `mining_era` v2, `size_class` v1, `working_type` v2, `working_realm` v1) and one `harmonise:` block per source. The blocks are
  complete; the builder copies them verbatim. Also `commodity-tokens.md` (all 1,259 source tokens with
  counts and terms) and `reference.py`, the algorithm in plain Python. `reference.py` reads only the
  drafts and the committed Parquet and prints every acceptance table. Nothing reads these files yet.
- **It builds on what existed**: `catalog/ontology/` (SPEC 6.3) already held `site_kind`,
  `size_class`, `mining_era` and the 98-term `commodity`, and DELEGATION O1 had sketched the work.
  Terms were only added, and every existing term's fields are preserved (checked).

## Numbers (committed data at `4a27aa0`: 148,106 silver rows, 136,563 gold sites)
- **Kind.** Every silver row matches an explicit rule; 0 fall through. Gold: MINE 66,481,
  QUARRY 10,803, WORKINGS 2,942, TREATMENT 1,016, DEPOSIT 7,373, PROSPECT 11,272,
  OCCURRENCE 23,328, AREA 1,115, INFRASTRUCTURE 5,435, OTHER 3,280, UNKNOWN 3,518. Residual UNKNOWN in
  silver is 3,570, of which 3,123 are NSW blank statuses.
- **Commodities.** 1,259 distinct (source, token) pairs, 0 unmapped. Coverage to a named commodity is
  96.0% to 100% of token occurrences per source. 491 tokens go to OTHER, 264 to UNKNOWN, and 473 are
  ignored as non-commodities (454 of them WA products such as power and water). NSW has no commodity
  field. 16,915 gold sites have no symbol. 8 new terms (PGE, HMS, DIMSTONE, STONE, GARNET, JADE, OCHRE,
  RB) and 10 groups.
- **Working types.** 0 unmapped values. 43,248 silver rows have a working type. Gold sites per realm:
  UNDERGROUND 13,811, SURFACE 21,690, INFRASTRUCTURE 3,069, EXPLORATION 4,660, OTHER 403; 93,315 have
  none. Depth as a field exists only in VIC (`depth`: 2,785 rows; `minedleng`: 824). QLD `work_extent`
  free text gives a depth for 10,046 rows. SA, TAS and QLD descriptions name underground workings in
  466, 1,402 and 428 rows. NT `DEPTH`, `LENGTH` and `WIDTH` look like orebody dimensions (J20).
- **Size.** Six sources grade it (SA significance; QLD, NT, TAS and VIC mineral points deposit; VIC
  sites mine). Size is known for 40,446 gold sites. WA, NSW, ACT and the three national layers have
  none, and stay null.
- **Era.** Only SA's `discovery_year` supports it: 5,963 gold sites. Other date fields are record
  dates and are not used.

## Decisions taken in the design (all listed for the lead as J1 to J21 in SPEC-ONTOLOGY section 0)
- Rules read silver columns only, so harmonisation is a pure function of the silver row, and
  matching, ids and members cannot move. `commodity_codes` is untouched because `name_geo` reads it.
- No catch-all rules: "unknown" is always an explicit rule or map entry, and tests make every raw
  value mapped.
- Code sources get complete per-source maps: canonical-looking codes are not trusted (QLD `GR` is
  granite). Name sources use the vocabulary's names and aliases.
- `test_data_contract.py` needs no edit: the harmonise block is not a `fields` entry, and
  `size_class_raw` becomes a silver column.

## Open items
1. The lead confirms J1 to J21 (top of the PR description), and numbers the proposed DECISIONS entry
   in SPEC-ONTOLOGY section 12. It was deliberately not added to `DECISIONS.md`.
2. SPEC-UX section 4 still says 98 terms in 7 groups, with the old kind list. Track B or the lead
   updates it when B3 lands.
3. Default view (INFRASTRUCTURE and OTHER, mostly WA) is a product decision; the data supports it.
4. Era is thin (4.4% of sites). The lead may defer publishing it; B3 can drop it alone.
5. The `workings` scale needs the A1.3 features (`depth_m`, openings per site). Section 6A ties their
   types to `working_type`; their raw values and depth coverage are measured in A1.3.
6. The WA codes marked low confidence (J15, 114 tokens) would be settled by a published MINEDEX code
   list.

## Next step
Build step **B1** (SPEC-ONTOLOGY section 10), one Sonnet session at medium effort: vocabularies into
`catalog/ontology/`, `src/ama/harmonise.py` (pure functions), unit and vocabulary tests. It can start
now; it does not touch A1.3's files. **B2** (silver) and **B3** (gold and `ontology.json`) start from
`main` after A1.3 merges.

Read first: `docs/SPEC-ONTOLOGY.md` sections 2 to 10, then `docs/ontology-proposed/reference.py`.
Run `uv run python docs/ontology-proposed/reference.py` once on `main` to see the expected tables
before writing code. After B1 and B2, run it with `--catalog`.
