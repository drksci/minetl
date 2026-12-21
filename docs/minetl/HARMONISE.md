# minetl: harmonising the two MINOCC distributions (S1.4)

**Status:** built, 2026-12-22. Governs `src/minetl/sources/harmonise.py`, `registry/sites.py`,
`checks/harmonise.py`, `jobs/harmonise.py`. D149, D163.

## Shape

```
source/au_qld_minocc/data.parquet  ─┐                       harmonised/<source>/statements.parquet
source/au_qld_minocc_db/*.parquet  ─┴─ mappings, crosswalks ─ harmonised/<source>/coverage.json
                                        ontology            registry/sites.parquet  (one row per occurrence number)
                                                            registry/conflicts.parquet
                                                            ids/aliases.parquet
```

* **Statement** (one row per value a source states): site key (`int_text` of the occurrence number), source, table,
  row, column, attribute, one value family, `origin` (`source` or `derived`), `confidence`, `basis`, rule and version,
  mapping version, retrieval time. Never edited; two sources that disagree give two statements.
* **Registry** (`sites`): one row per occurrence number; per single-valued attribute the value that outranks the others
  (catalogue `priority`, so the live service over the dated database, then confidence, then statement id) with its
  source, confidence and statement id. The ranking exists only in this view (D163).
* **Conflicts**: every (site, attribute) with more than one distinct value; all values and statement ids kept. Positions
  within 10 m agree (the mapping's own measure). Text compares case- and space-folded; terms by code; numbers to 6 digits.
* **Aliases**: `native` (the other distribution's key), `future` (the id a database-only site would have if the service
  listed it), `retired` (an id that left the registry and the id that replaced it; carried forward every edition).
* **Site id**: `AMA-` + base-32 of the SHA-1 of the anchor record (`au_qld_minocc:<n>`, else `au_qld_minocc_db:<n>`);
  ported from AMA, so every service site keeps the id it has (21,380 of 21,380 checked against AMA's committed registry).
* No `is_legacy`; `status` only from the `site_status` vocabulary (an unmapped word is counted as drift and not emitted;
  the publisher's word is kept in `status_raw`).

## Engine

One memoised CocoIndex component `/harmonise` (key: input digests, catalogue digest, previous registry digest, version)
builds both statement tables, the registry and the checks, and declares all five outputs together; a failing check declares
nothing, writes the candidate to `quarantine/harmonise/<run>/`, and the last good files stay. The heavy per-source step is
cached on disk by input digest. Retrieval time is read from the run record that holds exactly these bytes (S1.2a: not in
`source/`). Outputs are deterministic Parquet.

## What the format-2 interpreter covers, and does not

Covered: 17 of the database's 19 tables (every column placed, excluded with a reason, or listed): names, positions, status,
size, exploration status, commodities, record date, localities, work extent (derived depth, length, width by
`dimensions_v1`), working flags, host rock, models, ore and orebody observations, orientations, ages, narratives
(`text_join_v1`), document links (Biblio, Company reports, Det_Model references), tenures, exploration and mining periods,
the per-site production totals. Relations to places, documents, tenures and parties are `ref` statements, not entities.

**Deferred, listed in `coverage.json` with the reason:** `Production` and `Resources` (rules `production_items_v1`,
`resource_*_v1`, `ore_amount_v1`, `production_date_v1`), the `size_band_v2` column, `depth_phrase_v1`/`infer` facets, entity
tables for parties, tenures, documents and places, and unit conversion to UCUM. A column whose mapping names it but the data
lacks fails the run (`mapping-columns-present`).

## Judgement calls

1. The format-2 mapping's `overlap: newer_release_wins` is not followed; D163 governs (service outranks, only in the view).
2. The service's own mapping (format 1) is used as written: it does not map deposit size or dates, so those come only from the
   database.
3. `Production`/`Resources` are deferred rather than half-done; they are a follow-up item.
