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

### Requirement: The browser step
When the plain request is refused, `check`, `land`, `run`, `add` and `discover` SHALL ask a headless browser, which
identifies itself as it is, for the whole address, query included. It MUST NOT solve a CAPTCHA, log in or use
credentials, and a challenge it does not pass by itself is a refusal. `probe` MUST NOT have this step behind its plain
request. Without the browser on the machine the step is a refusal that says so, and the run goes on.

#### Scenario: Refused, then answered
- **WHEN** a host refuses the plain request and serves the browser
- **THEN** the units are landed

#### Scenario: No browser here
- **WHEN** node, playwright-core or Chrome is missing
- **THEN** the source is refused with that reason and the other sources are fetched

### Requirement: The browser keeps the body as served
The browser step SHALL keep the bytes as served, whether the browser would download or show them, and MUST NOT keep a
rendered page. A web page in place of a file is a refusal. A body over the size limit is not kept.

#### Scenario: A web page instead of a file
- **WHEN** the browser is shown an HTML page and nothing else follows it
- **THEN** nothing is stored and the source is refused

### Requirement: The snapshot names the step
A snapshot SHALL name the steps other than the plain request that answered. The names MUST NOT change its id or make a
new snapshot.

#### Scenario: A browsed source
- **WHEN** units are landed by the browser
- **THEN** the snapshot names the browser step

#### Scenario: The same bytes by another step
- **WHEN** a source landed by the plain request is later landed by the browser, unchanged
- **THEN** no new snapshot is written

### Requirement: One browser session for each host
A command SHALL use one browser for its whole run, with one in-memory session for each host, so that a site's check runs
once. After the browser has answered for a host, later fetches from it SHALL go to the session, one at a time with the
host's pause; hosts MUST NOT wait for one another.

#### Scenario: Ten downloads
- **WHEN** ten files are fetched from a host that sets a cookie by a check on its first page
- **THEN** the check runs once and the plain request is asked once

### Requirement: Nothing of the session is kept
Cookies MUST NOT leave the browser session: they are not copied to another client, stored or logged, and no profile is
kept on disk. The browser SHALL be gone when the command ends, however it ends.

#### Scenario: After a run
- **WHEN** a run that used a host's cookie ends
- **THEN** no cookie value is in the store, the snapshots or the log

#### Scenario: The command is interrupted
- **WHEN** a command is interrupted while the browser is waiting for a host
- **THEN** no browser process is left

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

### Requirement: Async ports
Every port that performs I/O SHALL be asynchronous with no synchronous twin, and unit bodies SHALL be hashed while streamed.

#### Scenario: A large body
- **WHEN** a unit body larger than the in-memory threshold is fetched
- **THEN** it is hashed and stored without being held whole in memory
