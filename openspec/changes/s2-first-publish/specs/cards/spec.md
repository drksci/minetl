# Spec Delta

## Purpose

Defines how sources, facets and properties are described once in the catalogue, published as tables, and
rendered into cards, so that documentation cannot drift from the data.

## ADDED Requirements

### Requirement: One authored definition
Descriptive text for sources, facets and properties SHALL be authored only in the catalogue, and a property SHALL be defined once and referenced by every facet that has it.

#### Scenario: A published facet without a description
- **WHEN** the catalogue is loaded and the published facet `site` has no summary
- **THEN** loading fails and the error names the facet

#### Scenario: A source without a licence
- **WHEN** a published source has no licence
- **THEN** its card says the licence is not stated

### Requirement: Metadata is data
The catalogue SHALL be available as the tables `catalog_source`, `catalog_resource`, `catalog_facet`, `catalog_property` and `catalog_mapping`, and measured statistics as `catalog_stat`; authored and measured values MUST NOT share a column.

#### Scenario: Statistics come from the data
- **WHEN** a facet's row count changes and cards are rendered again
- **THEN** the card shows the new count with no catalogue edit

### Requirement: Cards are rendered, never written
Source and facet cards SHALL be rendered from the catalogue tables and statistics only, with properties shown as rows of the facet card's property table.

#### Scenario: Rendering the first cards
- **WHEN** a run publishes `au_qld_minocc`
- **THEN** a source card for `au_qld_minocc` and a facet card for `site` are written, each with licence, row count, fill rate per property and a runnable DuckDB query

### Requirement: Naming rules are enforced
The catalogue loader SHALL reject a source, facet or property whose name breaks the mechanical rules of NAMING.md section 1.

#### Scenario: A camel-case property
- **WHEN** a facet declares a property named `siteName`
- **THEN** loading fails and the error names the property and the rule

### Requirement: Fetch history on a source card
The run history SHALL be published as the facet `run`, a run named in the column `run_id` and its times as timestamps, and a source card SHALL show from it, dated by its newest row: last checked, last successful update, state, latest error and success rate over 30 days.

Attempts alone make no commit: the times and the success rate go out with the next change. A source whose state changes is itself a change.

#### Scenario: Nothing private is published
- **WHEN** a history row holds a publisher's text, a local path or a token
- **THEN** no published file holds it

#### Scenario: A source whose last two attempts failed
- **WHEN** the only attempts of the last 30 days, both failed, are in the published history
- **THEN** the card shows the plain words for the error class and 0 of 2, dated by the newest row

#### Scenario: Nothing new but the history
- **WHEN** a run records attempts and no other facet changes
- **THEN** the store's head is unchanged

#### Scenario: A catalogue without the facets file
- **WHEN** there is a facet to publish and the catalogue has no `facets.yaml`
- **THEN** nothing is published and the error names the file

### Requirement: The documentation is one generated file
The facets dataset SHALL hold one file, `docs.json`, written in the facets commit from what that commit publishes and from the code that made it: the datasets, every facet with its properties and counts, the producers, the sources, the commands and the enumerations. It SHALL hold no authored text of its own, no commit and no time of its own making (a source's measured times are data), and SHALL validate against a published JSON Schema.

#### Scenario: Read with no token
- **WHEN** `docs.json` is fetched from the public facets dataset
- **THEN** it validates against `schemas/docs.json` and names every facet that `manifest.json` lists a file of

#### Scenario: A summary is edited in the catalogue
- **WHEN** a facet's summary changes in `facets.yaml` and `run` publishes
- **THEN** `docs.json`, the facet's card and `catalog_facet` say the new words in the same commit

#### Scenario: Nothing changed
- **WHEN** `run` is started again and nothing it describes has changed
- **THEN** `docs.json` has the same bytes and no commit is made

### Requirement: Citation and provenance
Each dataset card and source card SHALL give the `urn:minetl:` id with `@<commit>` and say where the commit is read, and a facet card SHALL say which sources its rows draw on, or where its rows name none, which licences they carry.

#### Scenario: A source card
- **WHEN** a source card is rendered
- **THEN** it gives `urn:minetl:source:<source>@<commit>` and links the dataset's commit history

### Requirement: Every source says what state it is in
A catalogue entry SHALL stay in the catalogue whether or not it can be fetched, and `catalog_source` SHALL carry for every entry a `state` and a `state_reason`, worked out by the same code as `status`. No entry SHALL be removed, and no connector left unregistered, because a source does not work.

#### Scenario: A source that fails is listed as failing
- **WHEN** a source's last fetch failed because the publisher changed the shape of its answer
- **THEN** its row of `catalog_source` has `state` `failing` and a `state_reason` that names `changed_shape`, and its last good tables stay published

#### Scenario: A blocked source is listed, not hidden
- **WHEN** an entry is marked `not_filled: blocked`
- **THEN** its row of `catalog_source` has `state` `not filled` and `state_reason` `blocked`

#### Scenario: The table and the command agree
- **WHEN** `status` and the published `catalog_source` are read after the same run
- **THEN** every source has the same state in both

### Requirement: A source's health is measured columns
`catalog_source` SHALL carry, from the run history and nothing written by hand, `last_checked_at`, `last_ok_at`, `failing_since`, `last_error_class`, `last_error` and `success_rate_30d`. `last_error_class` SHALL be one of the error classes of `contracts` (`transient`, `refused`, `resource`, `invalid`, `changed_shape`) or null.

#### Scenario: A source that has never failed
- **WHEN** every attempt on a source in the last 30 days succeeded
- **THEN** its `success_rate_30d` is 1, and `failing_since`, `last_error_class` and `last_error` are null

#### Scenario: The error is in plain words
- **WHEN** a source's last attempt failed
- **THEN** `last_error` is the message of its error class, with no address query string, token or raw response

### Requirement: Connector kinds are described as data
The facets SHALL include the table `catalog_connector` with one row for each registered connector kind: `kind`, `summary`, `is_filled`, `not_filled_reason`, `has_contract_test` and `options_schema`, the JSON Schema of the kind's `Options` model. It SHALL be generated from the connector registry.

#### Scenario: A new kind documents itself
- **WHEN** a connector kind is registered with an `Options` model and a first docstring line
- **THEN** `catalog_connector` and `docs.json` gain its row with no other edit

### Requirement: Options that mean the same are spelled the same
An option that more than one connector kind has SHALL have one name and one type across kinds, declared once in a shared base of the `Options` models: `page_size`, `format`, `where`, `order_by`. A kind SHALL add only the options that are its own. What a source is made of keeps each protocol's own word (`layers`, `collections`, `type_name`): they differ in shape, and the current pipeline reads `layers` by name.

#### Scenario: Page size
- **WHEN** a catalogue entry of any paged kind sets how many records a request asks for
- **THEN** the key is `page_size`

