# Handoff: Track A, source attribute audit and capture list (A1.8)

Written 2026-12-13 at the end of a short session (D72), started by the lead on the owner's request ("No depth,
tonnage or size in the sources yet": capture every attribute each source publishes, page every service to the end).
Mid-session the lead moved the value model (provenance, confidence, absence, storage, contract) to
`docs/SPEC-UOD.md` (D77, PR #45) and asked for a trimmed deliverable: the audit and a one-page ranked capture list.
Nothing under `src/ama/`, `catalog/`, `data/` or `site/` changed; no existing test was edited.

## Done
- `scripts/source_attributes.py`: for every catalogued source, every field upstream (ArcGIS layer JSON, WFS
  DescribeFeatureType or one GeoJSON feature, CSV header) and in bronze (type, coverage, distinct, range, -999
  and 0 counts), marked mapped / proposed / captured but unused / dropped. It applies the proposed attribute
  lines to bronze and reports coverage by provenance (source, derived, inferred, unknown). Offline by default;
  `--refresh` re-reads services politely (TLS via `config.tls_context`, refusals recorded as in progress);
  `--check` reports staleness.
- `docs/SOURCE-ATTRIBUTES.md` and `docs/source-attributes.json` (generated): 12 sources, 329 fields: 88 mapped,
  25 proposed, 216 captured but unused, 0 dropped. Every service's own count equals the committed bronze rows.
- `docs/SPEC-ATTRIBUTES.md`: the ranked capture list (one page), judgement calls, what A1.4 B2/B3 need, steps.
- `docs/attributes-proposed/`: `attributes.yaml` (21 attributes with meaning and unit, input to the SPEC-UOD
  registry), the proposed mapping lines for 8 sources, `related.yaml` (every related table found by seven
  publisher surveys: endpoint, rows, key, paging, licence, state).
- `tests/test_source_attributes.py` (19 tests). ROADMAP A1.8 row extended.

## Numbers
- Already committed and unmapped: Queensland depth for 10,340 sites (parsed from `work_extent`; 1,517 at 30 m or
  more, 1,471 abandoned mines), Victoria 2,785; 13,125 gold sites in all. Publisher page links 56,887, references
  29,742, operator 3,193, Victorian production 3,991.
- Related, reachable: NSW MetIndEx derivative (depth 2,765, size 13,802), WA MINEDEX CSV (production 11,998 sites,
  resources 5,034), GA resources 2,600, SA resources 261, TAS resource text 790, NT full MODAT (needs an Access reader).
- In progress (D65): Queensland MINOCC database zip (firewall challenge from the cloud; next a runner, then the GSQ
  email); SA MINDEP detail-page parameter; GSV reference titles (API credential not used).

## Open items for the lead
1. Judgement calls in SPEC-ATTRIBUTES (units of QLD and VIC depth; VIC `gold_p_gms` not mapped twice; NT
   dimensions are orebody; GA `startDate` not an opening year; no refill of existing columns).
2. Licence leads: SARIG catalogue licence field CC-BY-4.0 (D5); Tasmania iteminfo CC BY 3.0 AU.
3. An Access reader for NT MODAT; NSW depth units (SEED data-quality report).
4. WABMINES `SITE_CODE` does not match MINEDEX `site_code`; SOURCES.md says it is keyed to it.
5. The proposed DECISIONS row was dropped: D77 and SPEC-UOD cover the value model.

## Next step
A1.8a (port `parse_dimensions`, the ops and units from the script into `src/ama/attributes.py`, per SPEC-UOD) once
SPEC-UOD and A1.4 B1 have merged; A1.8b and A1.8c (Queensland and Victoria depth, first data release) in the
core-file queue after A1.3 (#42). Read: this file, SPEC-UOD, SPEC-ATTRIBUTES, SOURCE-ATTRIBUTES.
