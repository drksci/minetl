# Spec Delta

## Purpose

Defines how a source is checked and fetched and how its responses are stored exactly as served, so that
every later step works from immutable local bytes and never from the publisher.

## ADDED Requirements

### Requirement: Raw before snapshot
The system SHALL make every unit's bytes durable before writing the snapshot that names them, and MUST NOT keep any other record of fetch progress.

#### Scenario: Failure part-way through
- **WHEN** fetching fails on the fifth of eight units
- **THEN** four unit bodies are in the raw store, the previous snapshot remains the latest, and the next run fetches only the remaining four

### Requirement: Content-addressed and append-only
Unit bodies SHALL be stored under the SHA-256 of their bytes as served, and landing MUST NOT delete or overwrite a stored body.

#### Scenario: The same body arrives twice
- **WHEN** two units return identical bytes
- **THEN** one body is stored and both unit records point to it

### Requirement: Unchanged sources are not fetched
`land` SHALL keep the latest whole snapshot without fetching when the publisher's watermark is strong (an ETag or
content hash, or the publisher's own edit stamp), equals the watermark of the last whole fetch, and that fetch asked
for the same thing, as the run history records it. A weak watermark, such as a row count or an answer with no stamp,
SHALL NOT skip a fetch, and neither SHALL a fetch 30 days old or more.

#### Scenario: Unchanged edit date
- **WHEN** a source is landed again and its strong watermark is unchanged
- **THEN** no unit is requested and the snapshot is the same

#### Scenario: Stuck watermark
- **WHEN** the last whole fetch is 30 days old and the watermark is unchanged
- **THEN** the source is fetched in full, and runs that skipped have not renewed that age

#### Scenario: History lost
- **WHEN** the run history holds no whole fetch of the source
- **THEN** the source is fetched in full and the run does not fail

### Requirement: Stable unit keys
A fetch unit SHALL have a key derived from what it covers, not from its position in a listing.

#### Scenario: Rows are inserted upstream
- **WHEN** the publisher adds rows in the middle of a key range
- **THEN** only the units whose key range contains those rows receive new content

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

### Requirement: Polite and bounded fetching
Fetching SHALL respect a per-host rate and concurrency from the catalogue, SHALL retry transient failures with backoff, and MUST treat a refusal by following the access ladder of D83; a block stands unless the owner has decided otherwise for that source (D175).

#### Scenario: Transient failure
- **WHEN** a unit request returns 503 twice and then 200
- **THEN** the unit is landed once and the attempts are recorded

#### Scenario: Refusal
- **WHEN** a unit request returns 403
- **THEN** no snapshot is written, no further request is made to that source in that run, and the run reports the source as refused

### Requirement: Quarantine of unreadable units
A unit whose body cannot be parsed SHALL be recorded as `quarantined`, and the last readable body for that unit key SHALL remain current.

#### Scenario: A malformed body
- **WHEN** a unit returns a body that fails to parse
- **THEN** its record has status `quarantined` and facets still contain the rows of the previous body

### Requirement: Async ports
Every port that performs I/O SHALL be asynchronous with no synchronous twin, and unit bodies SHALL be hashed while streamed.

#### Scenario: A large body
- **WHEN** a unit body larger than the in-memory threshold is fetched
- **THEN** it is hashed and stored without being held whole in memory
