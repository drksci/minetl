# cards Specification

## Purpose

Defines how sources, facets and properties are described once in the catalogue, published as tables, and
rendered into cards, so that documentation cannot drift from the data.

## Requirements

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
The facets SHALL include the table `catalog_connector` with one row for each registered connector kind: `kind`, `summary`, `storage_modes` and `options_schema`, the JSON Schema of the kind's `Options` model with a description of every option. It SHALL be generated from the connector registry.

#### Scenario: A new kind documents itself
- **WHEN** a connector kind is registered with an `Options` model and a first docstring line
- **THEN** `catalog_connector` and `docs.json` gain its row with no other edit

#### Scenario: No column says the same of every kind
- **WHEN** every registered kind gives rows, the raster kinds and collections included
- **THEN** the table has no column saying whether a kind is filled

### Requirement: Options that mean the same are spelled the same
An option that more than one connector kind has SHALL have one name and one type, declared once in a shared base of the `Options` models: `page_size`, `format`, `where`, `order_by`. What a source is made of keeps its protocol's word (`layers`, `collections`, `type_name`). Until the cutover, `wfs` keeps `sort_by`, `output_format` and `cql_filter`, which the current pipeline reads.

#### Scenario: Page size
- **WHEN** a catalogue entry of any paged kind sets how many records a request asks for
- **THEN** the key is `page_size`

### Requirement: A source's card says how to read each table
For each table the card of a source SHALL show its CRS, its key column and whether that is stated or found, and beside each column the publisher's own label where there is one. What is not known SHALL be said to be not known. The columns that minetl adds SHALL be shown apart from the publisher's.

#### Scenario: A table with a found key
- **WHEN** the card of a source is made whose table has the key `SITE_CODE`, found
- **THEN** the card names it and says that minetl found it distinct and the publisher does not state it

#### Scenario: No CRS is known
- **WHEN** a table has geometry and no known CRS
- **THEN** the card says that its CRS is not known
