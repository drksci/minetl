# Rebuild naming and contracts

**Status:** S1 and S7 are built: `minetl.contracts`, the store, landing, the engine, the runner and both
publishers with their cards. The other cards and schemas are specified, not built.

Every name, path and key in the rebuild is produced by one module, `minetl.contracts`, and nowhere else.
The module is pure (no I/O, no clock, no environment), so the same rules can be implemented in TypeScript
for the edge. The two are held together by **conformance vectors**: JSON files of input and expected
output that both must pass. Words are defined in the [glossary](../../guide/glossary.md).

## 1. Rules for forming a name

The catalogue loader enforces the mechanical ones; a name that breaks them does not load.

| Rule | Example |
|---|---|
| Lower-case snake case everywhere: YAML keys, columns, facet and property names, CLI flags use hyphens | `producer_version`, `--max-usd` |
| A facet, a property, an enum type and a YAML key for one thing are **singular** | `site`, `chunk`, `licence` |
| A directory and a YAML key holding several are **plural** | `facets/`, `blobs/`, `properties:` |
| Things are nouns; commands and functions are verbs | `producer`, `minetl run` |
| One or two words; no abbreviation except `id`, `url`, `crs`, `h3`, `bbox`, `sha256`, `usd` | `row_hash`, not `rh` |
| No prefix repeating the parent | `site.name`, not `site.site_name` (existing ontology names are kept as they are) |
| `_id` identifies a thing; `_hash` is a SHA-256 of content; `_at` is a UTC timestamp; `_count` is a count; a quantity ends in its unit | `unit_id`, `row_hash`, `fetched_at`, `row_count`, `depth_m`, `cost_usd` |
| A boolean reads as a statement | `is_many`, `required` |
| A relation property is named for its target; a link facet for its relation | `document_id`; `site_document` |
| A source id is `<country>_<region>_<name>` | `au_qld_minocc` |

**Kept after review:** the dataset names `minetl-source` and `minetl-facets`, the words *source* and
*facet*, and every name in the existing ontology. None had a clearly better alternative, and keeping the
ontology's names keeps the S1 comparison a plain equality with no mapping table.

## 2. Where things are

`dataset / layer / name / partition / file`

### `drksci/minetl-source`: what publishers serve, as served

| Path | Holds | Changes |
|---|---|---|
| `raw/<source>/<snapshot_id>-<n>.parquet` | packs: unit bodies under 8 MB, as served (`unit_id`, `sha256`, `ext`, `body`); `<n>` is five digits, the parts of one snapshot's pack | add only |
| `raw/<source>/<aa>/<sha256>.<ext>` | a unit body of 8 MB or more, in its own file (`aa` = first two hex digits) | add only |
| `blobs/<aa>/<sha256>.<ext>` | source files: report PDFs, scans | add only |
| `tables/<source>/<resource>/part-<n>.parquet` | table resources, decoded, in the publisher's own columns | replaced by commit |
| `snapshots/<source>/<snapshot_id>.json` | snapshots | add only |
| `cards/sources/<source>.md` | the card of each source: its tables, their columns and how full each is | per commit |

### `drksci/minetl-facets`: the same data through the ontology

| Path | Holds | Changes |
|---|---|---|
| `facets/<facet>/<partition>/part-<n>.parquet` | the rows | replaced by commit |
| `blobs/<aa>/<sha256>.<ext>` | derived files that pages link to: renders, posters | add only |
| `cards/sources/<source>.md`, `cards/facets/<facet>.md` | generated cards | per commit |
| `schemas/<name>.json` | JSON Schema of every record and facet | per commit |
| `manifest.json` | every facet file with its hash, and what they were built from | replaced by commit |
| `errata/errata.csv` | the list of errata: corrections to single records, written by people and never by a run (`paths.ERRATA`; the entry that reads it is `xx_minetl_errata`) | a person's commit |
| `docs.json` | the documentation as data: datasets, facets and their properties, producers, sources, commands, enumerations; generated from the catalogue, the data and the code, with no time or commit in it; its schema is `schemas/docs.json` | per commit |

### Both

| Path | Holds |
|---|---|
| `README.md` | the generated dataset card with viewer configs |

- A version of either dataset is a commit (D174). A changed schema or layout is rebuilt from the stored originals and
  replaced in one commit; no path, column or file names a version.
- `raw/` and `snapshots/` are add-only and named by content. Tables and facets are current-state files
  replaced by commit; an earlier table is addressed by its commit and can be rebuilt from raw and its snapshot.
- A snapshot packs only the bodies its parent does not hold. Each unit's `pack` is the stem of the pack file
  that has its body (the parent's or an older one for an unchanged body), and is empty for a body in its own file.
- **Partition** is the source id for a base facet, `h3r<res>-<cell>` for a derived spatial facet, a country's
  two lower-case letters for an area of the unify layer (`cell` and the kinds' tables), `all`
  for a small global one. Reserved: `t<period>` (`t2026-12`) and two levels. Never `key=value`.
- The catalogue itself is published as facets: `catalog_source`, `catalog_resource`, `catalog_facet`,
  `catalog_property`, `catalog_mapping`, and `catalog_stat` (measured per commit).
- Files are two facets: `blob` (partition `all`, `id` = the SHA-256 of a stored content) and `blob_origin`
  (partition = the source that lists, `id` = SHA-256 of `<source>\n<url>`, `sha256` empty until fetched).
- A **key space** has one line in `catalog/key_spaces.yaml` (`key_space`, its own `source`); its number is its line.
  A new one is added at the end; no line moves or goes.
- Small blobs in bulk (crops, thumbnails) are rows of a facet with a bytes column, not files.

### There is no application state

Nothing durable exists beside the data. What a run needs to know, it reads from what is published:

| Question | Answered by |
|---|---|
| What did we last fetch from this source? | its latest snapshot (units, hashes, watermark, parameters): the one no other names as parent |
| Is the source due? | its cadence and the run history: never fetched first, then longest ago; repeated failures wait longer |
| Did the source change? | a strong watermark equal to the one its last whole fetch recorded in the run history, under 30 days old, says no; otherwise fetch it: the same unit hashes and parameters as the latest snapshot write no new one |
| Where did an interrupted fetch get to? | the units finished, by the records and bodies in the work folder's `fetch/<source>`; a collection, also its last committed delta |
| What does a collection hold? | the union of its chain of delta snapshots, the later unit winning |
| Is this work already done? | published rows with the same producer, version and input hash |
| Is a fetch suspiciously small? | under half the bytes of the last whole fetch: it is held (run status `held`), the last snapshot stays |
| Has a person accepted the drop? | `run --accept <source>`, for that run |

The run history is `runs.jsonl` in the root of the store, published as the facet `run`: the run row of section 7
without `watermark` and `failed_units`, with `run` as `run_id`, `started_at` and `ended_at` as UTC timestamps,
`status` as `outcome`, `token_count` as `model_token_count` and `message` in our own words.

A private working store (`MINETL_STATE_URL`) holds only transient things: a saved copy of engine state to
spare a rebuild, and facets declared `visibility: private`. Deleting the saved state costs time only. Fault
tolerance is asking again: every step is idempotent, so the answer to any failure is the next run.

## 3. Identity and hashes

Identity is structural and stable; content is hashed. The two are never mixed. No id or hash contains a
timestamp, a run, a machine path, a version or a scope.

| Name | Definition |
|---|---|
| `sha256` | of a blob's or unit body's bytes; 64 lower-case hex. A blob has no other id. |
| `unit_id` | `<source>/<resource>/<kind>:<range or name>`, e.g. `au_qld_minocc/occurrence/oid:0-1999` |
| `row_hash` | SHA-256 of the row as canonical JSON (geometry as hex WKB, a decimal as text) |
| `minetl_row_hash` | `row_hash` of the filled cells of a source table's row, so that an empty column moves no hash |
| `input_hash` | SHA-256 of canonical JSON `{inputs, params}`, `inputs` what a producer read as name → content hash |
| `params_hash` | SHA-256 of the resolved parameters |
| `snapshot_id` | first 26 base32 characters of SHA-256 of `{source, parent, units: [[unit_id, sha256]…], params}`, units sorted by id |
| `cell_id` | `<facet>/<id>/<property>` |
| `record_id` | `urn:minetl:<kind>:<key space>/<key>`: one publisher's row about one thing. A key of several columns is its parts joined by `\|`. In the key, U+0000 to U+0020, `#`, `%`, `/`, `?`, `@`, `\|`, U+007F to U+00A0, U+1680, U+2000 to U+200F, U+2028 to U+202F, U+205F to U+206F, U+3000 and U+FEFF are percent-encoded as UTF-8, a set that no version of Unicode changes; everything else is as served, and a lone surrogate is refused. A key space may be a document's id, which holds `/`, so the key is what follows the last `/` |
| `unify_id` | the `id` of a row of `link`, `cell`, `mapping` or `check`: SHA-256 of canonical JSON of its key columns, one with no value as null. `link`: `from_id`, `relation`, `of`, `to_id`, `reference`, `method`; `cell`: `thing_id`, `property`, `of`, `statement_id`; `mapping`: `subject_id`, `block`, `predicate_id`, `object_id`, `of`, `part`; `check`: `name`, `subject` |

- Canonical JSON is RFC 8785. base32 is RFC 4648, lower case, unpadded. Only SHA-256 is used: it is what
  Web Crypto provides.
- Row ids keep the forms of IDENTIFIERS.md. Added for document elements: `<document_id>/p<page>` for a
  page; `<page_id>/<b|t|f><ordinal>` for a block, table or figure; `<document_id>/c<ordinal>` for a chunk.
  A `document`'s id is the publisher record's URN (`urn:minetl:document:au/qld/gsq-reports/cr015690`). `document`
  and `chunk` are partitioned by collection, a part a part of it. An id is one row of its facet: when a file is
  fetched again, the earlier part is built without it.
- CocoIndex's memo keys are its own and are not a contract, nor is anything under `fetch/<source>` in the work folder.

### Collections

A source that is many files (connector kind `ckan_files`, listed from the tables of the source named in
`options.from`) is fetched by `run` like any other, a time slice at a time, once that source has a complete snapshot.
`options.select`, `{near: <facet>, has: <column>, within_km: <km>}`, orders the files by their distance from the facet's
rows (with `has`, only those with a value above zero in that column) and, with `within_km`, leaves the farther ones out.
Distances are approximate, good within one publisher's region. Without `select` every file is taken, in id order. It is not part of a snapshot's identity. A file that failed is asked for after the others: the run
row of a slice names them (`failed_units`). Each batch is one snapshot with `is_delta` true: its `units` are added
to, or replace, those of the parent chain. Its unit ids are `<source>/<resource>/id:<publisher's file id>`, and a
unit's `marker` is the listing's change marker (size and modified time): a file is fetched again only when it changes.

Each delta is decoded to its own part, `<n>` being its place in the chain, so a published part never changes. A file
that changed appears again in a later part: **a reader takes, for each `file_id`, the rows of the highest part that
holds it.**

## 4. Columns on every facet row

`id`, `row_hash`, `source`, `licence`, `origin`, `producer`, `producer_version`, `input_hash`.
`licence` is the recorded licence, or `LicenseRef-minetl-not-stated` where none is recorded (D177); it grants nothing.
Base-facet rows also carry `unit_id`. A property that can be missing has a sibling `<property>_missing`.

A kind's table of the unify layer has `id`, then a column for each property of the vocabulary, then what is said beside
them: `<property>_qualifier` for a number or a date ("at least", "about"), `<property>_unit` for a quantity to which the
vocabulary fixes no unit, `position_accuracy_m`, and `<property>_missing`. A list holds the best value first by the order
of the choice; a list of a property that is `of` a term is ordered by term first; its qualifiers and units are lists in
the same order. A period is one string of ISO 8601-2: `1902/1905`, `../1905`, or its start alone.

`id` is the one name for a facet's own identity: `site.id`, `statement.id`, never `site.site_id`. The name
`site_id` belongs on other facets, where it is the relation to a site. A facet whose identity is several
columns keeps them and gains `id`, their values joined by `|`. One identity column is optional:
`source_id` of a `site_member` that no source lists (a key only another record states). Its part of `id` is
empty, so the id is `<member_uid>|`. `row_hash` covers the columns the producer
returned, under the producer's names, but those the facet declares `unhashed` (a statement's `retrieved_at`: when it
was read, not what it says), and nothing the engine adds; a file's `minetl.content_hash` metadata
is the SHA-256 of its `row_hash` values in order (a table resource's also covers its column names and types), and is what
a later producer names as its input.

### Columns of a table resource

A table under `tables/` has the publisher's own columns, under the publisher's names. A reader adds a few of its own:
`feature_id`, `geometry_wkb`, `geometry_error`, `decode_error`, KML's `folder`, a geodatabase's object id, and an
OpenStreetMap table's `osm_id`, `lon` and `lat`. When the publisher has a column of one of those names, theirs keeps the
name and its values, and ours is written `minetl_<name>`, prefixed again while that is taken too
(`connectors.ports.own_name`). In KML, `name` and `description` are a placemark's own elements, so an `ExtendedData`
value of either name is `extended_<name>`.

Its last column is `minetl_row_hash`. A publisher's column of that name is refused. The names in the file's metadata are in
`contracts.metadata`: `minetl.crs`, `geo` (GeoParquet, made from it), `minetl.key_column` and `minetl.key_from`
(`contracts.states.KeyFrom`). The metadata of a field has the publisher's words for the column: `alias`, `description` and
`codes`; a column that a reader adds has `minetl.added` (`core.arrow.added`). Two files are the same table when their columns, types, content hash, CRS, key, words and decoder version are.

## 5. Types

| Value type | Notes |
|---|---|
| `string`, `int`, `double`, `bool`, `date`, `enum` | `enum` lists its values or names a vocabulary |
| `geometry` | WKB, with `crs` |
| `vector` | with `dimension` and `model` |
| `relation` | with `to`, `is_many`, `required` |
| `blob` | a `sha256`; the property lists the media types it allows |
| `list<…>`, `struct<…>` | of the above |

A property also has a **content type** when its value is content to render: a media type such as
`text/plain`, `text/markdown`, `application/pdf`, `image/svg+xml`, `model/gltf-binary`.

## 6. Enumerations

| Enum | Values |
|---|---|
| `origin` (who said a value) | `source`, `derived`, `inferred`, `curated` (a named person, with a reason) |
| `mapping_origin` (who gave a column its meaning) | `curated`, `derived`, `inferred` |
| `missing` | `unknown` (the publisher says that it is not known), `not_applicable` (the property does not apply to the record), `not_asked`, `pending`, `error`, `invalid`, `not_fillable` |
| `unify_table` | `statement`, `link`, `member`, `cell`, `change`, `check`, `mapping`, `property`, `term` |
| `change_operation` | `map`, `add`, `rename`, `merge`, `split`, `restructure`, `choose`, `undo` |
| `change_state` | `applied`, `waiting`, `refused`, `undone`, `adopted` |
| resource `kind` | `table`, `files`, `raster`, `service` |
| `storage` | `keep`, `reference`, `never` (a mode per resource; when unsure, `keep`; see PLAN.md section 1b) |
| `completion` | `all`, `metadata`, `sample` (how much a backfill fetches; PLAN.md section 1b) |
| `partition` | `source`, `h3`, `all`; reserved `time` |
| `visibility` | `public`, `private` |
| `error` | `transient`, `refused`, `resource`, `invalid`, `changed_shape` |
| `erratum_op` | `replace`, `clear`, `exclude`, `link`, `unlink`, `note` |
| `erratum_relation` (the `column` of a `link` or `unlink`) | `same_as`, `part_of`, `site_document` |
| `erratum_state` | `applied`, `recorded`, `adopted`, `stale`, `unmatched`, `conflict` |

## 7. Records

From S2 each has a JSON Schema in `src/minetl/contracts/schemas/`, published under `schemas/`.

| Record | Properties |
|---|---|
| snapshot | `snapshot_id`, `source`, `parent`, `watermark`, `fetched_at`, `is_complete`, `is_delta` (left out when false), `params` (name → `value`, `sql`, `edition`), `units` in the adapter's order (`unit_id`, `sha256`, `byte_count`, `status`, `resource`, `table`, `media_type`, `ext`, `part`, `index`, `pack`, and `marker` when a listing gave one) |
| run row | `source`, `run`, `kind` (`run`, `check`), `started_at`, `ended_at`, `status` (`ok`, `unchanged`, `held`, `failed`), `error_class`, `message`, `unit_count`, `changed_unit_count`, `held_unit_count`, `row_count`, `byte_count`, `request_count`, `retry_count`, `cpu_seconds`, `peak_memory_bytes`, `token_count`, `cost_usd`, `snapshot_id`, `edition`, `watermark` (null, or `value`, `is_strong`, `request`, `state`, `is_fetched`) (`contracts/records.py`) |
| manifest | `code`, `catalog_hash`, `snapshots` (source → `snapshot_id`), `files` (`path`, `media_type`, `sha256`, `byte_count`, `row_count`, `partition`, `licence`, `bbox`) |
| erratum | `id`, `source`, `table`, `key_column`, `key`, `column`, `op`, `match_column`, `match_value`, `value`, `reason`, `evidence`, `author`, `written_on` (`contracts/records.py`). A blank cell is one not given. A cell is written as text in its column's own type, a geometry as WKT in the table's CRS; a `match_value` over 200 characters as `sha256:<hex>` of its UTF-8 text, or of a geometry's stored bytes |
| inference call (later) | `call_id`, `task`, `model`, `prompt_version`, `input_hash`, `lessons_hash`, `lesson_ids`, `output`, `usage`, `cost_usd`, `status` |
| claim (later) | `cell_id`, `priority`, `deadline_at`, `payer`, `count`, `first_at` |
| statement | `id`, `record_id`, `kind`, `property`, `of`, `text`, `number`, `unit`, `qualifier`, `term`, `geometry_wkb`, `ref_id`, `starts`, `ends`, `said`, `origin`, `mapping_origin`, `confidence`, `mapping_id`, `row`, `evidence`, `erratum_id`, `accuracy_m`, `is_invalid`, `as_at` (the schema is of the unify table; today's facet `statement` has other columns until task 3.7) |
| link | `id`, `from_id`, `relation`, `of`, `to_id`, `reference` (the publisher's text), `method`, `confidence`, `distance_m`, `origin`, `evidence`, `used`, `unused_reason`, `link_level` |
| member | `id` (the record's), `thing_id`, `method`, `link_id` |
| cell | `id`, `thing_id`, `property`, `of`, `statement_id`, `origin`, `mapping_origin`, `confidence`, `said_count`, `value_count` |
| change | `id`, `at`, `run`, `commit` (filled only when a later commit is made anyway), `operation`, `subject`, `before`, `after`, `reason`, `evidence`, `trial`, `origin` (the values of `mapping_origin`), `author`, `profile`, `state`, `reverses` |
| check | `id`, `name`, `subject`, `figure`, `bound`, `is_met` |
| mapping | SSSOM's `subject_id`, `predicate_id`, `object_id`, `mapping_justification`, `confidence`, `author_id`, `mapping_tool`, `comment`; a column's facts `of`, `part`, `with`, `names`, `to`, `by`, `unit`, `nothing`, `split`, `readers`, `codes`, `aside`; `id`, `block`, `order`, `pinned`, `repeats`; a table's or block's facts `lang`, `country`, `distance_m`, `copied_m`, `kind`, `key_space`, `key`, `compiles`, `query`, `point_is`; `constant`; `profile`, `origin` (the values of `mapping_origin`) |
| property | `kind`, `name`, `definition`, `type`, `unit`, `range`, `is_many`, `required`, `choose`, `tolerance`, `applies`, `from`, `expression`, `pinned`, `column_count`, `table_count`, `source_count`, `publisher_count`, `country_count`, `filled_share` |
| term | `vocabulary`, `code`, `label`, `definition`, `judgement`, `pinned`, `column_count`, `table_count`, `source_count`, `publisher_count`, `country_count`, `filled_share` |

The rows of the unify tables (`link` to `term` above) also carry the columns of section 4, which their schemas list.
`id` is the row's own, as in section 4: in `member` the record's; in `link`, `cell`, `mapping` and `check` the
`unify_id` of section 3. The thing is `thing_id`.

## 8. Conformance vectors

`src/minetl/contracts/vectors/*.json`, four files by subject. `keys.json` (ids, hashes, canonical JSON with
the published cases of RFC 8785), `paths.json` and `names.json` (the rules of section 1) are lists of
`{"fn", "name", "input", "expected"}`, or `"error": true` in place of `expected`; `enums.json` gives each
enumeration its values. A cell JSON cannot hold is written `{"$<type>": <text>}`, and a double by the
hexadecimal of its bits. The Python tests run every vector; a TypeScript module, when the first edge consumer
needs one, runs the same files. A change to any rule here changes a vector in the same pull request.

## 9. Commands, code and configuration

| Thing | Names |
|---|---|
| commands, until the cutover | `python -m minetl.runner run`, `status`, `check`, `verify`, `probe`, `land`, `errata` and `errata draft` (the `minetl` verbs are untouched) |
| flags | `--store`, `--catalog`, `--work`; `land --units <n>`; `run --dry-run`, `--offline`, `--no-publish`, `--rehearse`, `--keep`, `--accept <source>`; `status --all`, `--offline`; `errata --file <csv>`; `errata draft --reason`, `--author` |
| flags reserved | `--where <sql>`, `--until <time>`, `--max-usd <n>`, `--part <i/n>` |
| packages | `contracts`, `landing`, `producers`, `engine`, `store`, `runner`, `harness` |
| ports | `Adapter`, `Raw`, `Files`, `Published`, `Publisher` (`HubPublisher`, `FilePublisher`); to come: `Staging` |
| runners (later) | `imac`, `cloud`, `burst` (`catalog/minetl/runners.yaml`; detected, not required) |
| image (later) | `ghcr.io/drksci/minetl:<git sha>`, targets `net` and `doc` |
| environment | `MINETL_STORE`, `MINETL_CATALOG`, `MINETL_STAGING`; with two datasets (S2): `MINETL_SOURCE_URL`, `MINETL_FACETS_URL`, `MINETL_STATE_URL`, `MINETL_WORK_DIR` |
| source YAML keys read today | `kind`, `url`, `options` (with `page_size`), `storage`, `backoff`, `limits`, `native_id`, `row_schema` (the record of `contracts/schemas` each row of its tables has to be), `crs`, `cadence` (`always` is due in every run; `one-off` and `frozen` only when a person says so or the entry asks for something else), `mapping`, `licence`, `redistribute`, `not_filled`, `covered_by` (with `not_filled: covered`, the entry that reads it), `waits_for` (`waits_for: "<reason>"` says what an entry waits for); a collection's `options.from` and `options.select` |
| source YAML keys to come | `resources` (each with `kind`, `media_type`, optional `text_of`, `match`), `unit`, `watermark`, `rate`, `completion`, `params`, `title`, `summary`, `caveats` |
| facet YAML keys | `id`, `title`, `summary`, `producer`, `partition`, `properties`, `visibility` |
| property YAML keys | `name`, `type`, `unit`, `content_type`, `summary`, `values`, `to`, `is_many`, `required` |
