# minetl: harmonising sources into statements, features and one registry

**Status:** built, 2026-12-22 (generic since the Australian sources; S1.4 built it for the two MINOCC distributions).
Governs `src/minetl/sources/harmonise.py`, `sources/features.py`, `sources/values.py`, `registry/sites.py`,
`checks/harmonise.py`, `jobs/harmonise.py`. D149, D163.

## Shape

```
source/<id>/*.parquet ── mapping (format 2), crosswalks, ontology ─┬─ harmonised/<id>/statements.parquet
   (every source in publish.yaml that has a mapping)               ├─ harmonised/<id>/features.parquet, links.parquet
                                                                   ├─ harmonised/<id>/coverage.json
catalogue `priority`, `identity.match` ── registry ────────────────┼─ registry/sites.parquet
                                                                   ├─ registry/site_members.parquet
                                                                   ├─ registry/conflicts.parquet
                                                                   └─ ids/aliases.parquet
```

There is one interpreter and no code per source (PLATFORM invariant: source ids are data). A source is harmonised when
`publish.yaml` lists it and `catalog/mappings/<entry.mapping or source_id>.yaml` exists; the mapping says what each table
and column means. A source table the mapping does not name is an error; a mapping table the source lacks is an error
when the mapping says `complete: true` (one product, every table exported), and otherwise belongs to another source of
the same product (the Queensland abandoned-mines layers share one mapping).

## Rows

* **About a site** (`row: {kind: site}`, and any row whose `subject` is a site: activities, measures, links,
  statements): one **statement** per value. Subject: `(site_namespace, site_key)`, the row's namespace and its key
  (`int_text`, or `key_template: "{identifier tail}"`, the number at the end of a URI). Each statement carries source,
  table, row, column, attribute, one value family, `origin` (`source` or `derived`), `confidence`, `basis`, rule and
  version, mapping version and retrieval time. Never edited; two sources that disagree give two statements. The
  statement id hashes source, table, row, column, attribute, emit key and term, so a value keeps its id across runs.
* **Of a feature** (`kind: working | place`, and statements about a working): one **feature** row per source row, every
  mapped column as `<target>` (the term), `<target>_raw` (the publisher's word) and `<target>_match`; the source's own
  geometry passes through. Each relation it states is a **link** (`relate`), resolved after the registry is built:
  `resolved` (with the site id), `dangling`, `ambiguous` or `unchecked`. A working that no key links to a site is linked
  to the nearest site within the table's `nearest_site.within_m` (method `nearest`, with its distance and the rule's
  confidence), or not at all. A feature is never a site.
* A word a crosswalk lacks is counted as drift per crosswalk in `coverage.json` and not emitted; a value a rule does not
  handle is counted as unhandled; a column the mapping does not list is listed as `unlisted`. Nothing is guessed.

## Identity: which records are one site

Every join is recorded in `registry/site_members.parquet` with its basis; nothing is merged silently.

1. **Key** (basis `key`): rows of any source that name the same subject are one record of one site. Both MINOCC
   distributions list `au_qld_minocc:<site_no>`; Geoscience Australia's three layers all list `au_nat_eno:<ENO>`.
2. **Declared key** (`same_as`): a mapping's `relate: {kind: site, relation: same_as, namespace, key}` states that a
   record is another source's record (NSW MineView's `specification_uri` names the MinOcc deposit). The statement id is
   kept as the evidence.
3. **Position and name** (`position_name`, `position`): a source whose catalogue entry has `identity.match` compiles or
   supplements others. A cluster whose records all come from such sources joins at most one site that holds a record of a
   register (a source without the rule): the nearest whose normalised name (case, punctuation and the words mine,
   deposit, prospect, workings, shaft, pit, quarry folded away; Mount = Mt) is the same within `within_m`, or failing
   that the nearest within `copied_within_m` whatever its name (a copied position). It never joins two, so it cannot
   bridge two sites, and the candidates are fixed before any join, so the result does not depend on order. The distance
   and the name are recorded. A record that finds nothing is a site of its own.

A cluster with a listed record is a **site**. Its **anchor** is the record of the best-ranked register source
(catalogue `priority`, then source id and key); a match-rule source anchors only a site no register lists, so a
compiled source never moves an anchor. **Site id**: `AMA-` + base-32 of the SHA-1 of the anchor record
(`<source_id>:<key>`), ported from AMA: every Queensland site keeps the id it had (`au_qld_minocc:<n>`, else
`au_qld_minocc_db:<n>`).

## The view

* **Sites**: per single-valued attribute (name, status, site kind, position, size, commodity, dimensions, locality ...)
  the value that outranks the others (catalogue `priority`, then confidence, then statement id) with its source,
  confidence and statement id; the anchor's namespace and key; every source that lists the site; the number of records.
  The ranking exists only in this view (D163).
* **Conflicts**: every (site, attribute) with more than one distinct value; all values and statement ids kept, and
  whether they come from more than one source. Positions within 10 m agree. Text compares case- and space-folded; terms
  by code; numbers to 6 digits.
* **Aliases**: `native` (another record of the site), `future` (the record an outranking source of the same namespace
  would anchor the site on if it listed it), `retired` (an id that left the registry and the id that replaced it,
  found through the anchor record; carried forward every edition).
* No `is_legacy`; `status` only from `site_status`; the publisher's word is kept in `status_raw`.

## Engine

One memoised CocoIndex component `/harmonise` (key: each source's input digest, the identity rules, the catalogue digest,
the previous registry's digest, the version) harmonises every source, builds the registry, resolves the links, runs the
checks and declares all outputs together. A failing check declares nothing, writes the candidate to
`quarantine/harmonise/<run>/`, and the last good files stay. The per-source step is cached on disk by its own input
digest (its files, its mapping and the crosswalks it names, the ontology, its retrieval time), so a changed source does
not re-harmonise the others. Retrieval time is read from the run record that holds exactly these bytes. Outputs are
deterministic Parquet.

Checks: status vocabulary, provenance, one record per site, statement ids unique, disagreements kept, no orphan
statements (warn), register complete (every listed record in exactly one site), joins recorded (one anchor per site, a
known basis, a distance on every position join), retirements aliased, unmapped values (warn), mapping columns present,
no legacy flag.

## Facets

Facets read the registry and every source's statements (`table: harmonised/*/statements`); the site profile resolves a
statement to its site through `site_members`. A facet that joins a publisher's own numbers (work extent, MINOCC
bibliography and company reports, terrain captures, the scene's working flags) names the namespace of those numbers and
reaches only sites anchored in it. State, LGA and locality come from the national ABS boundaries (`geo/site_geography`).

## What the database interpreter covers, and does not

Covered: 17 of the MINOCC database's 19 tables (every column placed, excluded with a reason, or listed): names,
positions, status, size, exploration status, commodities, record date, localities, work extent (derived depth, length,
width by `dimensions_v1`), working flags, host rock, models, ore and orebody observations, orientations, ages, narratives
(`text_join_v1`), document links, tenures, exploration and mining periods, the per-site production totals. Relations to
places, documents, tenures and parties are `ref` statements, not entities.

**Deferred, listed in `coverage.json` with the reason:** `Production` and `Resources` (rules `production_items_v1`,
`resource_*_v1`, `ore_amount_v1`, `production_date_v1`), the `size_band_v2` column, `depth_phrase_v1`/`infer` facets,
entity tables for parties, tenures, documents and places, and unit conversion to UCUM.

## Judgement calls

1. The MINOCC database mapping's `overlap: newer_release_wins` is not followed; D163 governs (the service outranks, only
   in the view).
2. `Production`/`Resources` are deferred rather than half-done.
3. The position-and-name rule is the catalogue's, per source, with its tolerances stated there; a record it cannot place
   stands alone rather than joining a guess.
