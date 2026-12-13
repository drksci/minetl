# Identifiers

Status: grammar, validator and the mappings for sites and sources are **built**
(`src/ama/ids.py`, `tests/test_ids.py`); the crosswalk tables and the resolver are
specified (tasks ID1, ID2). Owner request 2026-12-13; DECISIONS D45.

One scheme names every thing the project talks about: sites, sources and their records,
live resources, documents and the pages and figures inside them, stored bytes, analysis
outputs, cards, maps, books, tables and vocabulary terms.

## 1. Grammar

```
ama://<kind>/<segment>[/<segment>…][@<version>]
```

- Lower case only. A segment is `a-z 0-9` with `-`, `.` or `_` inside, 1 to 64
  characters, starting and ending with a letter or digit. The whole id is at most 255
  characters. No trailing slash, no query, no fragment.
- `@<version>` names one release of the thing. Without it the id names the thing itself
  and resolves to the latest release.
- Kinds are a closed list (below). The first segment of a storage location
  (`ama://gold/…`, `ama://silver/…`, SPEC section 8) is never a kind; a test keeps the
  two sets apart. **An identifier is a name and never changes; a storage location is
  where bytes are today and may change.**

| Kind | Form | Example |
|---|---|---|
| `site` | `<id>` | `ama://site/2t645rto4x` |
| `source` | `<jurisdiction>/<name>` | `ama://source/au-qld/minocc` |
| `record` | `<jurisdiction>/<source>/<upstream id>` | `ama://record/au-qld/minocc/12345` |
| `feature`, `tenement` | `<jurisdiction>/<source>/<upstream id>` | `ama://tenement/au-qld/mines-online/epm-12345` |
| `resource` | `<jurisdiction>/<custodian>/<name>[/<layer>…]` | `ama://resource/au/ga/magnetics-tmi` |
| `doc` | `<jurisdiction>/<system>/<upstream id>[/p<page>[/fig<n>]]` | `ama://doc/au-qld/qdex/cr12345/p17/fig2` |
| `artifact` | `sha256/<64 hex>` | `ama://artifact/sha256/9a98…` |
| `analysis` | `<component>/<subject path>@<version>` | `ama://analysis/interest/site/2t645rto4x@0.1.0+3fa9c2d1` |
| `card` | `<subject kind>/<subject path>@<n>` | `ama://card/site/2t645rto4x@3` |
| `map`, `book` | `<jurisdiction>/<number>` | `ama://map/au/001@2` |
| `dataset` | `<repository>[/<table>]` | `ama://dataset/ama/sites@2026.12.13` |
| `term` | `<vocabulary>/<term>` | `ama://term/commodity/au` |
| `model` | the Hub repository id, lower-cased | `ama://model/ibm-granite/granite-docling-258m@<commit>` |

Jurisdiction is ISO 3166 in lower case: `au` for national, `au-qld` for a state.

## 2. Stability

1. An id, once published in an edition, is never changed and never reused.
2. **Keep the upstream id** where the publisher has one that is stable: a QDEX report
   number, a DIGS id, a MINOCC number, a tenement number. It is normalised into a
   segment (`CR 12345` becomes `cr-12345`) and the original string is always stored
   beside it in `native_id`.
3. **Otherwise mint deterministically**: base32 of a hash of the normalised defining
   parts (`ids.mint`). Never a counter, never a random value, so two machines agree.
4. **Only intrinsic, immutable facts go in an id.** A document's issuing system is
   intrinsic. A site's state is not: coordinates get corrected and a site near a border
   can change state. So the canonical site id is `ama://site/<id>` with **no**
   jurisdiction, and `ama://site/au-qld/<id>` is not an id. Browsing by state is a
   query and a page (`/dossier-ama/au-qld/…`), not a name. This departs from the
   example in the request, for that reason.
5. **Merges and splits never delete.** `ids/aliases.parquet` (`alias, canonical, reason,
   since_edition`) is append-only. A merged site's id is an alias of the survivor; a
   split keeps the old id on the larger part and lists the new ids. Aliases never chain:
   when a survivor is itself merged, every alias is re-pointed. The existing
   `redirects.parquet` of SPEC-PERMALINKS becomes a view of this table for sites.
6. A slug made from a name is decoration and never part of an id.

## 3. Versions and bytes

- The logical id names the thing; `@version` names a release (a map edition, a card
  number, an analysis version, a dataset edition).
- Bytes are named by content: `ama://artifact/sha256/<hex>`. Every table that points at
  a file carries the logical id, the version and the `sha256`, so a logical id plus a
  version resolves to exact bytes, and the same bytes found twice are one artifact.
- This replaces the `DOC-…` and `ART-…` hash ids first drafted in SPEC-HF: a document is
  named by its issuer's id, its file by its hash.

## 4. Resolution

One resolver (`ama.ids.resolve`, task ID2) turns an id into where to get it:

| Kind | Resolves to |
|---|---|
| `site`, `source`, `map`, `book`, `card`, `doc`, `dataset`, `model` (ours) | its page on the web app, and its row in a table |
| `resource` | its registry record and, for pipelines, the adapter that calls it (SPEC-RESOURCES section 3); there is no public endpoint |
| `artifact` | the stored file, through the storage port (Hugging Face, section 3 of SPEC-HF) |
| `record`, `feature`, `tenement` | the row, and the publisher's own URL for it |
| `analysis` | the rows with that `analysis_id` and subject |
| `term` | the ontology row |

Table keys stay as they are; each is one mechanical step from the id, both ways, tested
against every row:

| Id | Column |
|---|---|
| `ama://site/2t645rto4x` | `ama_id = 'AMA-2T645RTO4X'` |
| `ama://source/au-qld/minocc` | `source_id = 'au_qld_minocc'` (`au_nat_*` maps to jurisdiction `au`) |
| `ama://record/au-qld/minocc/12345` | `site_uid = 'au_qld_minocc:12345'` with `native_id` holding the original |
| `ama://analysis/interest/…@0.1.0+3fa9c2d1` | `analysis_id = 'interest@0.1.0+3fa9c2d1'` plus the subject key |

Permalinks are the same mapping: `ama://site/2t645rto4x` is
`/dossier-ama/site/<slug>-2t645rto4x`, and only the trailing id is read back. Nothing
about current permalinks changes.

## 5. Outside our scheme

- The canonical public identifier of anything with a page is its **https permalink**;
  that is the `@id` in JSON-LD. `ama://` ids appear as `identifier`.
- `ids/same_as.parquet` (`id, scheme, value, url, evidence`) records links to upstream
  and third-party identifiers: state site numbers, OZMIN, Wikidata, and Mindat only
  where its terms allow. Each link carries how it was established.
- A DOI is added per public dataset edition when the owner chooses (SPEC-HF section 5).

## 6. Migration

No stored key changes. `ama_id`, `source_id` and `site_uid` keep their columns and
values; the new ids are derived from them (tested for every gold site and every
catalogued source). New layers (documents, resources, artifacts) are born with ids of
this scheme. Card ids of the form `ama:map:MAP-AU-001:1` become aliases of
`ama://card/map/au/001@1`.
