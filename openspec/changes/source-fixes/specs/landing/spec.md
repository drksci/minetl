# Spec Delta

## Purpose

Defines how a source is checked and fetched and how its responses are stored exactly as served, so that
every later step works from immutable local bytes and never from the publisher.

## ADDED Requirements

### Requirement: A column that cannot be held is named, not fatal
A field of a type the reader has no column type for SHALL be left out of the table, a value served for it SHALL be
ignored, and the other fields SHALL be kept as served. The snapshot SHALL name each such field and its publisher's type,
by table, without asking the publisher for anything more. The names MUST NOT change what counts as the same request.

#### Scenario: A raster field
- **WHEN** a layer has a raster field beside its text fields
- **THEN** its table has the other fields and the snapshot names the raster field

#### Scenario: The latest snapshot does not name it yet
- **WHEN** a source is fetched, its bodies are unchanged and its latest snapshot names no left-out field
- **THEN** a snapshot that names it is written, and the fetch after that writes none

### Requirement: A long CSV field is read
A CSV reader SHALL read a field of any length the body holds.

#### Scenario: A field longer than the reader's default limit
- **WHEN** a row holds a field of 200,000 characters
- **THEN** the table holds it whole

### Requirement: Quarantine of unreadable units
A unit whose body cannot be parsed SHALL be recorded as `quarantined`, and the last readable body for that unit key SHALL remain current. Bodies SHALL be judged from the store, after a decode fails. A failure that quarantine does not explain SHALL leave the source failed and its tables as they were.

#### Scenario: A malformed body
- **WHEN** a unit returns a body that fails to parse
- **THEN** its record has status `quarantined` and facets still contain the rows of the previous body

#### Scenario: The same bad bytes again
- **WHEN** the publisher serves a quarantined body again, unchanged
- **THEN** no new snapshot is written and the unit stays quarantined

#### Scenario: A mended reader
- **WHEN** a stored quarantined body can now be parsed
- **THEN** it is recorded as landed without being fetched and its rows are in the tables

#### Scenario: Nothing can be read
- **WHEN** every body of rows a source serves fails to parse
- **THEN** the bodies are recorded as quarantined, the run fails, and no table is changed or published empty

#### Scenario: Each body reads alone
- **WHEN** a decode fails although every body parses alone
- **THEN** nothing is quarantined and the run fails

#### Scenario: A held unit with no readable body
- **WHEN** a unit held before has no body, old or new, that parses
- **THEN** the run fails and its published rows are not dropped

#### Scenario: A limit of this machine
- **WHEN** the decode fails for want of memory or disk, or the catalogue entry is refused
- **THEN** nothing is quarantined

### Requirement: A check reads a short source to its end
A check of a paged source SHALL read one page past its sample and no more.

#### Scenario: A last page the reader cannot take
- **WHEN** a source that fits in one page answers the next request with a body that is no page
- **THEN** the check fails

### Requirement: WFS paging and output format
A WFS GeoJSON collection with no `features` list SHALL end the paging, unless `numberMatched` says features are still owed, which SHALL be a changed shape. When an entry names no `output_format`, the system SHALL ask for the JSON format the server's capabilities list for `GetFeature`, `application/json` first, and for `application/json` when they list none or cannot be read.

#### Scenario: An empty last page
- **WHEN** the page after the last feature is a collection with no `features` list
- **THEN** the fetch ends and the table holds the features of the pages before it

#### Scenario: Another name for JSON
- **WHEN** the capabilities list only `application/json; subtype=geojson`
- **THEN** pages are asked for in that format and read
