# Rebuild glossary

One word per concept and one concept per word, the same in YAML, Python, SQL, paths, cards and prose.
The frozen pipeline keeps its own words; these apply to the rebuild. Words marked **Unify** are those of the layer
being built (`openspec/changes/unify-layer`); where the code still has the older one, both are said. Rules for forming names are in
[NAMING.md](NAMING.md); a worked example is in [EXAMPLE.md](EXAMPLE.md).

## The twenty words

| Word | Meaning |
|---|---|
| **source** | One catalogue entry for something a publisher serves: a web service, a file, a report repository. |
| **resource** | One thing a source offers: a `table`, `files` (PDFs, scans), a `raster` or a `service`. Each has a media type. A source with only PDFs has one `files` resource. |
| **adapter** | The code that reads one protocol (`arcgis`, `ckan`, `stac`, `file`). |
| **unit** | The smallest piece of a resource that can be fetched by a stable id: a key range, a file, a tile. |
| **driver** | What goes through the units of a source: the engine's, which resumes, for `run` and `land`; the plain loop for `check` and the pins. |
| **raw** | Unit bodies exactly as served, each known by its SHA-256, never changed or deleted. *Landing* is the step that fills it. |
| **snapshot** | The immutable record of one source at one moment: its parent, its units, their hashes, the watermark and the resolved parameters. |
| **watermark** | What one cheap request says about upstream change (an ETag, a maximum edit date). |
| **blob** | Bytes identified by their SHA-256: a PDF, a scan, a crop, a render. Every blob has a row in a blob table saying what it is and where it came from. |
| **facet** | A published table in the ontology. A *base* facet has one row per thing of a kind; a *derived* facet is computed from other facets; a *view* is a derived facet published as SQL instead of files. |
| **property** | One named, typed thing a facet row says. It has a value type and, where the value is content, a content type. A *column* is the physical Parquet or publisher's column; a mapping goes from column to property. |
| **relation** | A property whose value points to a row of another facet. Declared with a target, whether it is many, and whether it is required. |
| **link** | A stored row of a relation that carries confidence and evidence (document, page, box, span). Built today: a facet named after the relation. Unify: rows of one `link` table, kept even when the target is not found. |
| **cell** | One property of one row: `<facet>/<id>/<property>`. Has a value and an `origin`, or a `missing` reason. |
| **producer** | A plain function, with an id and an integer version, that makes rows from one input. The only unit of transformation. |
| **partition** | The unit of ownership and of files: a source for base facets, an H3 cell for derived spatial facets. |
| **run** | One execution of `minetl run`: plan, fetch, produce, publish, clean up. One commit per dataset. |
| **edition** | What one commit of the facets dataset holds. The commit is its version; `manifest.json` lists its files. |
| **runner** | A machine or job that executes runs (`imac`, `cloud`, `burst`), with what it can do and what it takes. |
| **lease** | A runner's time-limited claim on a partition, to avoid duplicate work. Correctness does not depend on it. |
| **pin** | A small raw store recorded from real responses and kept with the tests. Running a pin is running production with the network off. |

## Supporting words

| Word | Meaning |
|---|---|
| **kind** | A type of thing in the ontology (site, working, document, page, chunk). Existing term. |
| **mapping** | What says what a source's columns mean. Unify: rows, one a column, in blocks, each about one record; a block may have a query that reshapes the table first. Built today: one catalogue file a source. |
| **origin** | Where a value came from: `source`, `derived`, `inferred`; Unify adds `curated`, said by a named person. |
| **missing** | Why a cell has no value: `not_asked`, `pending`, `error`, `invalid`, `not_fillable`; Unify adds `unknown` (the publisher says so) and `not_applicable`. |
| **record** | Unify: one thing as one key space names it. |
| **key space** | Unify: one publisher's numbering of its records. Each has one own source and a place in one order (`catalog/key_spaces.yaml`). |
| **thing** | Unify: the records joined as one, under the id of the first. |
| **statement** | Unify: one value of one property said of one record, with what made it. |
| **blob**, **file origin** | A stored file content, by SHA-256 (`blob`); an address a publisher offers a file at (`blob_origin`). |
| **piece** | Unify: a part cut from a file's content: `page`, `passage`, `table`, `figure`. A `chunk` as built is a passage. |
| **member** | Unify: the row that says which thing a record is in. There is no alias table (D174). |
| **input hash** | SHA-256 over a producer's named inputs' content hashes and its parameters. With producer and version it identifies a piece of work; published rows carry all three and are reused when they match. |
| **storage** | What is kept of a resource's raw bytes: `keep`, `reference`, `never`. |
| **completion** | How much a backfill fetches: `all`, `metadata`, `sample`. |
| **row hash** | SHA-256 of a row's canonical JSON. |
| **staging** | Local, unpublished files between produce and publish. Transient. |
| **plan** | The list of pending work and its cost, computed from catalogue and published state. |
| **erratum** | Our statement that one record of a publisher is wrong or belongs with another: a row of the list of errata, with a reason and evidence. The publisher's table is not changed. Plural *errata*. |
| **guard** | The publisher's value when an erratum was written (`match_column`, `match_value`). When it no longer fits, the erratum is `stale` and not used. |
| **mention** | A value read from document text before it is tied to a row: a coordinate, a map sheet, a lease number, a name. |
| **card** | A generated page describing a source, a facet or a property. Never written by hand. |

## Later (reserved, not built in S1 to S8)

| Word | Meaning |
|---|---|
| **rule** | Data that authorises spending: trigger, scope, properties, limits. |
| **claim** | A reader's recorded interest in a cell, deduplicated by cell id. |
| **lane** | A class of work with its own concurrency and budget: `net`, `cpu`, `heavy`, `model`. |
| **lesson** | An approved instruction supplied to model calls on a scope path. |

## Removed words

| Not used | Say |
|---|---|
| connector, adapter kind | adapter |
| field | property (column for the physical one) |
| edge | link |
| derivation | origin |
| absence, absence reason | missing |
| wave | run |
| release | edition |
| pointer, current | the head commit |
| fence | the publish check |
| fragment | staging file |
| result store, cache | reuse of published rows |
| work view | plan |
| worker, profile, daemon | runner |
| fill rule | rule |
| node, node table | row, base facet |
| landing (as a place) | raw |
| table (of a source) | resource |
