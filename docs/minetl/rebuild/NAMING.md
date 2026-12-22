# Rebuild naming and contracts

**Status:** specified, not built. Built in S1 (`openspec/changes/s1-first-table`).

Every name, path and key in the rebuild is produced by one module, `minetl.contracts`, and nowhere else.
The module is pure (no I/O, no clock, no environment), so the same rules can be implemented in TypeScript
for the edge. The two are held together by **conformance vectors**: JSON files of input and expected
output that both must pass. Words are defined in [GLOSSARY.md](GLOSSARY.md); everything here is shown in
use in [EXAMPLE.md](EXAMPLE.md).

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

`dataset / layer / name / version / partition / file`

### `drksci/minetl-source`: what publishers serve, as served

| Path | Holds | Changes |
|---|---|---|
| `raw/<source>/<aa>/<sha256>.<ext>` | unit bodies as served (`aa` = first two hex digits) | add only |
| `blobs/<aa>/<sha256>.<ext>` | source files: report PDFs, scans | add only |
| `tables/<source>/<resource>/v<N>/part-<n>.parquet` | table resources, decoded, in the publisher's own columns | replaced per run |
| `snapshots/<source>/<snapshot_id>.json` | snapshots | add only |
| `blob/v<N>/<source>/part-<n>.parquet` | the blob table: one row per source blob | replaced per run |

### `drksci/minetl-facets`: the same data through the ontology

| Path | Holds | Changes |
|---|---|---|
| `facets/<facet>/v<N>/<partition>/part-<n>.parquet` | current rows | replaced per run |
| `facets/<facet>/v<N>/<partition>/history-<n>.parquet` | withdrawn and superseded rows | add only |
| `blobs/<aa>/<sha256>.<ext>` | derived files that pages link to: renders, posters | add only |
| `views/<facet>.sql` | views | per edition |
| `cards/sources/<source>.md`, `cards/facets/<facet>.md` | generated cards | per edition |
| `schemas/<name>.json` | JSON Schema of every record and facet | per edition |

### Both

| Path | Holds |
|---|---|
| `editions/<edition>.json` | edition manifests, add only |
| `current.json` | the one mutable file: the current edition |
| `README.md` | the generated dataset card with viewer configs |

- **Partition** is the source id for a base facet, `h3r<res>-<cell>` for a derived spatial facet, `all`
  for a small global one. Reserved: `t<period>` (`t2026-12`) and two levels. Never `key=value`.
- **Version** `v<N>` is one integer per facet, bumped only by a breaking change.
- The catalogue itself is published as facets: `catalog_source`, `catalog_resource`, `catalog_facet`,
  `catalog_property`, `catalog_mapping`, and `catalog_stat` (measured per edition).
- Small blobs in bulk (crops, thumbnails) are rows of a facet with a bytes column, not files (PLAN.md
  section 2a).

### There is no application state

Nothing durable exists beside the data. What a run needs to know, it reads from what is published:

| Question | Answered by |
|---|---|
| What did we last fetch from this source? | its latest snapshot (units, hashes, watermark, parameters) |
| Did the source change? | probe again; compare with the snapshot's watermark |
| Which units are still to fetch? | the adapter's unit list minus what is in `raw/` by id and hash |
| Is this work already done? | published rows with the same producer, version and input hash |
| Is the source healthy? | recomputed every run: the new snapshot is compared with the last; a failed comparison holds it again |
| Has a person accepted a held change? | a line in the source's YAML (`accept: <snapshot_id>`), in git |
| Is someone else working on this partition? | a lease file, transient |

A private working store (`MINETL_STATE_URL`) holds only transient things: lease files, a saved copy of
engine state to spare a rebuild, and facets declared `visibility: private`. Deleting the first two costs
time only. Fault tolerance is asking again: every step is idempotent, so the answer to any failure is the
next run.

## 3. Identity and hashes

Identity is structural and stable; content is hashed. The two are never mixed. No id or hash contains a
timestamp, a run, a machine path, a version or a scope.

| Name | Definition |
|---|---|
| `sha256` | of a blob's or unit body's bytes; 64 lower-case hex. A blob has no other id. |
| `unit_id` | `<source>/<resource>/<kind>:<range or name>`, e.g. `au_qld_minocc/occurrence/oid:0-1999` |
| `row_hash` | SHA-256 of the row as canonical JSON (geometry as hex WKB) |
| `input_hash` | SHA-256 of canonical JSON `{inputs, params}`, `inputs` the sorted hashes a producer read |
| `params_hash` | SHA-256 of the resolved parameters |
| `snapshot_id` | first 26 base32 characters of SHA-256 of `{source, units: [[unit_id, sha256]…], params}` |
| `cell_id` | `<facet>/<id>/<property>` |
| `edition` | `<UTC date>.<n>`, the existing form: `2026-12-23.1` |

- Canonical JSON is RFC 8785. base32 is RFC 4648, lower case, unpadded. Only SHA-256 is used: it is what
  Web Crypto provides.
- Row ids keep the forms of IDENTIFIERS.md. Added for document elements: `<document_id>/p<page>` for a
  page; `<page_id>/<b|t|f><ordinal>` for a block, table or figure; `<document_id>/c<ordinal>` for a chunk.
- CocoIndex's memo keys are its own and are not a contract.

## 4. Columns on every facet row

`id`, `row_hash`, `source`, `licence`, `origin`, `producer`, `producer_version`, `input_hash`, `row_status`.
Base-facet rows also carry `unit_id`. A property that can be missing has a sibling `<property>_missing`.

`id` is the one name for a facet's own identity: `site.id`, `statement.id`, never `site.site_id`. The name
`site_id` belongs on other facets, where it is the relation to a site. A facet whose identity is several
columns keeps them and gains `id`, their values joined by `|`. `row_hash` covers the columns the producer
returned, under the producer's names, and nothing the engine adds; a file's `minetl.content_hash` metadata
is the SHA-256 of its `row_hash` values in order, and is what a later producer names as its input.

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
`text/plain`, `text/markdown`, `application/pdf`, `image/svg+xml`, `model/gltf-binary`. For a blob, the
blob table holds the measured media type and a mismatch with the allowed list fails the check.

## 6. Enumerations

| Enum | Values |
|---|---|
| `origin` | `source`, `derived`, `inferred` (existing) |
| `missing` | `not_asked`, `pending`, `error`, `invalid`, `not_fillable` |
| `row_status` | `current`, `superseded`, `withdrawn` |
| resource `kind` | `table`, `files`, `raster`, `service` |
| `storage` | `keep`, `extract`, `reference`, `never` (a mode per resource; when unsure, `keep`; see PLAN.md section 1b) |
| `backfill` | `sync`, `trickle` |
| `partition` | `source`, `h3`, `all`; reserved `time` |
| `visibility` | `public`, `private` |
| `error` | `transient`, `refused`, `resource`, `invalid`, `changed_shape` |

## 7. Records

Each has a JSON Schema in `src/minetl/contracts/schemas/`, published under `schemas/`.

| Record | Properties |
|---|---|
| snapshot | `snapshot_id`, `source`, `parent`, `watermark`, `fetched_at`, `is_complete`, `params` (name → `value`, `sql`, `edition`), `units` in the adapter's order (`unit_id`, `sha256`, `byte_count`, `status`, `resource`, `table`, `media_type`, `ext`, `part`, `index`), `row_count`, `columns_hash` |
| blob row | `sha256`, `media_type`, `byte_count`, `kind`, `source`, `url`, `unit_id`, `producer`, `producer_version`, `input_hash`, `licence`, `storage`, `path` |
| run row | `source`, `run`, `kind` (`run`, `check`), `started_at`, `ended_at`, `status`, `error_class`, `message`, `unit_count`, `changed_unit_count`, `held_unit_count`, `row_count`, `byte_count`, `request_count`, `retry_count`, `cpu_seconds`, `peak_memory_bytes`, `token_count`, `cost_usd`, `snapshot_id`, `edition` (`contracts/records.py`) |
| edition | `edition`, `parent`, `code`, `catalog_hash`, `facets` (name → version), `snapshots` (source → `snapshot_id`), `files` (`path`, `media_type`, `sha256`, `byte_count`, `row_count`, `partition`, `licence`, `bbox`) |
| current | `edition`, `published_at` |
| lease | `partition`, `runner`, `expires_at` |
| inference call (later) | `call_id`, `task`, `model`, `prompt_version`, `input_hash`, `lessons_hash`, `lesson_ids`, `output`, `usage`, `cost_usd`, `status` |
| claim (later) | `cell_id`, `priority`, `deadline_at`, `payer`, `count`, `first_at` |

## 8. Conformance vectors

`src/minetl/contracts/vectors/*.json`, one file per function, each a list of
`{"name", "input", "expected"}`. The Python tests run every vector; a TypeScript module, when the first
edge consumer needs one, runs the same files. A change to any rule here changes a vector in the same pull
request. Vectors cover every path, id and hash (including the RFC 8785 edge cases), every enum, the naming
rules of section 1, and a valid and an invalid instance of each record.

## 9. Commands, code and configuration

| Thing | Names |
|---|---|
| commands | `minetl setup`, `add`, `plan`, `run`, `status` (existing verbs are untouched until cutover) |
| flags of `run` | `--where <sql>`, `--until <time>`, `--max-usd <n>`, `--part <i/n>`, `--pin <dir>` |
| packages | `contracts`, `landing`, `producers`, `engine`, `store`, `runner`, `harness` |
| ports | `Adapter`, `Raw`, `Files`, `Publisher`, `Published`, `Staging`, `Lease` |
| runners | `imac`, `cloud`, `burst` (`catalog/minetl/runners.yaml`; detected, not required) |
| image | `ghcr.io/drksci/minetl:<git sha>`, targets `net` and `doc` |
| environment | `MINETL_SOURCE_URL`, `MINETL_FACETS_URL`, `MINETL_STATE_URL`, `MINETL_WORK_DIR` |
| source YAML keys | `url`, `licence`, `adapter`, `resources` (each with `kind`, `media_type`, optional `text_of`, `match`), `unit`, `watermark`, `rate`, `backfill`, `storage`, `params`, `title`, `summary`, `caveats`, `accept` |
| facet YAML keys | `id`, `title`, `summary`, `producer`, `partition`, `properties`, `visibility` |
| property YAML keys | `name`, `type`, `unit`, `content_type`, `summary`, `values`, `to`, `is_many`, `required` |
