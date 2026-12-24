# landing Specification

## Purpose

Defines how a source is checked and fetched, how its responses are stored exactly as served, and when they are decoded
into its own tables, so that every later step works from stored bytes and never from the publisher.

## Requirements

### Requirement: Raw before snapshot
A snapshot SHALL be written last, after every body it names is stored, and a fetch that fails SHALL leave the previous snapshot current. Bodies SHALL wait in scratch until the fetch, or a collection's batch, is complete; a crash while storing them leaves at most files no snapshot names. Pages already received MAY be kept in the work folder for the next attempt.

#### Scenario: Failure part-way through
- **WHEN** a fetch stops after some of its pages
- **THEN** the store has no new snapshot, and the next attempt does not ask again for the pages kept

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
A page of a table source SHALL be keyed by its table, part and place in the listing, and a file of a collection by the publisher's file id. Listing an unchanged source twice SHALL give the same keys in the same order. Records added at the end SHALL change at most two existing pages, unless the publisher states its total in every page, which changes them all; records added elsewhere, or a page halved after a failure, MAY change every later page.

#### Scenario: Records are added at the end
- **WHEN** a source whose pages do not state its total is landed again with records added at its end
- **THEN** every earlier key remains and at most two of the earlier pages have new content

### Requirement: Polite and bounded fetching
The requests of one source to a host SHALL be a pause apart, and one run SHALL fetch one source at a time from a host. A transient failure SHALL be retried with backoff. A refusal SHALL NOT be retried: the access ladder of D83 is followed. A block stands unless the owner decided otherwise for that source (D175).

#### Scenario: Transient failure
- **WHEN** a request returns 503, then 504, then 200
- **THEN** the body is returned once, after a longer wait each time

#### Scenario: Refusal
- **WHEN** a request returns 401, 403 or 451
- **THEN** the same request is not sent again

### Requirement: Large bodies are streamed
A file download SHALL be hashed and stored in pieces and never held whole in memory, and SHALL fail with a `resource` error when the source's scratch cap would be passed. A page of a paged source MAY be held in memory.

#### Scenario: A large body
- **WHEN** a file larger than the read size is downloaded
- **THEN** it is read in pieces and its hash is that of the whole

#### Scenario: Over the scratch cap
- **WHEN** a source's bodies would pass its scratch cap
- **THEN** the fetch fails as `resource` and no snapshot is written

### Requirement: Unchanged tables are not decoded again
A run over a source whose snapshot, catalogue entry and decoder version are unchanged SHALL decode nothing and write no table. When a source fetched whole has a new snapshot, its tables SHALL, once decoded, hold the rows of that snapshot only, and the earlier snapshots and their bodies SHALL be kept. Units in quarantine MAY be tried again.

#### Scenario: Second run
- **WHEN** `run` is started twice over an unchanged source
- **THEN** the second run calls no decoder, also when the engine's state was deleted between them

### Requirement: One contract for every kind
Every registered connector kind SHALL list what exists with a change marker, fetch one unit, and decode stored units into tables with no request. `check`, the error classes, the snapshot record and the state and health columns SHALL be the same code for all kinds. Registering a class that lacks a part of the contract SHALL fail and name the part.

#### Scenario: A kind without a parse
- **WHEN** a class with no `parse` is registered as a kind
- **THEN** registration fails and the message names the kind and `parse`

#### Scenario: A collection is checked like any source
- **WHEN** `check` is run on an entry of kind `ckan_files` whose listing source is stored
- **THEN** it answers with a verdict in the same form as for every other kind

### Requirement: A kind keeps nothing between calls
A connector kind SHALL keep nothing on itself from one call to the next: what a request needs is in the unit it is given, and fetching a unit SHALL return its bodies as served and the unit that follows it, if there is one. A kind SHALL NOT read the storage mode or write to the store.

#### Scenario: A new instance for every call
- **WHEN** a source is listed, fetched and parsed with a new instance of its kind for each call
- **THEN** the units, the stored bytes and the tables are the same as with one instance

#### Scenario: A page that had to be halved
- **WHEN** a page fails and is answered at half the size
- **THEN** the unit that follows asks for the smaller size

### Requirement: Common settings are declared once
The settings every entry has (`kind`, `url`, `storage`, `cadence`, `crs`, `backoff`, `limits`) SHALL be declared in one model and validated the same way for all kinds. A kind's `Options` SHALL hold only what its protocol needs and the shared options it honours, each field with a one-line description that `catalog_connector` publishes in `options_schema`.

#### Scenario: A bad common setting
- **WHEN** an entry of any kind has a `storage` or a `backoff` key that does not exist
- **THEN** loading the entry fails and names the entry and the key

#### Scenario: An option without a description
- **WHEN** a kind declares an option with no description
- **THEN** a test fails and names the kind and the option

### Requirement: An entry says what is kept of its source
Every entry SHALL have a storage mode: `keep` stores the bytes as served and decodes them; `reference` stores only the listing; `never` stores nothing. An entry that states none SHALL have its kind's first supported mode, which is `keep` for every kind that supports it. A mode the kind does not support SHALL be refused. `catalog_source` SHALL show each entry's mode and `catalog_connector` the modes of each kind.

#### Scenario: An unsupported mode
- **WHEN** an entry of kind `wmts` asks for `keep`
- **THEN** it is refused as `invalid`, naming the modes `wmts` supports

#### Scenario: The setting adds no work
- **WHEN** `storage` is built and no entry's mode changes
- **THEN** no stored source is fetched again

### Requirement: A reference source stores its listing
For an entry in mode `reference`, landing SHALL store the listing as the publisher serves it and decode it into tables in which every item has its address, and SHALL NOT request the items.

#### Scenario: One large file by reference
- **WHEN** an entry of kind `file` has `storage: reference`
- **THEN** its table has one row with the address, size and change marker the server states, and the file is not downloaded

### Requirement: A pass-through source keeps nothing
For an entry in mode `never`, nothing of the source SHALL be written to the store or published, `run` SHALL NOT fetch it, and `status` SHALL say that it is read on demand. `check` SHALL read and decode a sample of it. No command reads it whole.

#### Scenario: Read on demand
- **WHEN** `check` is run on an entry with `storage: never`
- **THEN** it answers `ok` with a row count, and the store has the same files as before

#### Scenario: Kept before, not kept now
- **WHEN** a stored source's entry changes to `storage: never` and `run` is started
- **THEN** the source is not fetched, and nothing of it is added to a published dataset

### Requirement: Map and tile services are read by their capabilities
The kinds `wms` and `wmts` SHALL store the service's capabilities document as served and decode it into a table of layers (name, title, extent, coordinate systems, formats and the address or template of each) and, for `wmts`, a table of tile matrix sets. An option SHALL limit an entry to named layers. No map or tile SHALL be requested.

#### Scenario: A tile service
- **WHEN** a WMTS capabilities document with one layer and one tile matrix set is landed
- **THEN** the layer's row has its tile address template, and the tile matrix table has a row for each zoom level

#### Scenario: The layer is gone
- **WHEN** an entry names a layer that the capabilities no longer list
- **THEN** `check` answers `changed_shape` and names the layer

### Requirement: Raster sources list their items
The kinds `arcgis_image` and `cog_grid` SHALL store and decode the publisher's own listing: the service description and, where the service has one, its catalogue of items with footprint, dates and resolution; or the publisher's list of files. No pixel SHALL be requested. The windows the frozen pipeline captures through these kinds SHALL be the same as before.

#### Scenario: A service without a catalogue
- **WHEN** an image service answers no catalogue query
- **THEN** its table has one row, the service, with its address, extent, cell size and pixel type

#### Scenario: A grid of files
- **WHEN** the publisher's list of files names 100 cells
- **THEN** the table has 100 rows, each with the address of its file and its footprint

### Requirement: STAC catalogues are listed
The kind `stac` SHALL follow a STAC catalogue from the entry's address, through the children the entry names, to its items, store each document as served, and decode a table with a row for each item: id, footprint, dates, properties and the address of each asset. An entry SHALL be able to follow the child the publisher marks as latest.

#### Scenario: A new release
- **WHEN** the publisher adds a release and marks it latest
- **THEN** the next fetch lists the new release's items with no change to the entry

### Requirement: File formats of whole documents
The kind `file` SHALL read Parquet with the types the file declares, and XML whose records have nested elements without losing or joining any: a nested element's column is named by the path of element names that leads to it, and a repeated one is a list.

#### Scenario: Nested records
- **WHEN** a record holds two `Contaminant` elements that each have a `Name` and a `Media`
- **THEN** its row has two values in each of `Contaminant.Name` and `Contaminant.Media`, in the order served

### Requirement: A feature without an id is read
The kind `wfs` SHALL read a service whose GeoJSON features carry no id: `feature_id` is null, nothing is numbered, and the table has no row key.

#### Scenario: No ids
- **WHEN** every feature of a page has no `id`
- **THEN** each becomes a row with a null `feature_id`, in the order served

### Requirement: An entry says whether it is read
Every catalogue entry without `waits_for` or `not_filled` SHALL have a registered kind and say either `verified: true` with, in `verified_on`, the day a check or fetch of it passed, or `verified: false` with, in `verify_note`, the day of the last try and what it got. The day of an entry of the live pipeline, which cannot be edited before the cutover, is kept beside its hashes in the test.

#### Scenario: Never read
- **WHEN** no check or fetch of a source has passed
- **THEN** its entry says `verified: false`, the day of the last try and the class of its failure

#### Scenario: A kind nobody reads
- **WHEN** an entry has a kind that is not registered and no reason
- **THEN** a test fails and names the entry

### Requirement: An entry that is not read says why
An entry that is never fetched SHALL have a `not_filled` reason from one list: `blocked`, `terms`, `login`, `no dataset`, `down`, `covered`, `undecided`. An entry that only waits SHALL say for what in `waits_for`, and its state is `waiting`. Either SHALL say in its note the date and what was looked at, and one that is `covered` SHALL name in `covered_by` an entry that is read or waiting, never one that has a `not_filled` reason.

#### Scenario: A web page
- **WHEN** an entry points at a publisher's web page and no dataset was found behind it
- **THEN** it has `not_filled: no dataset`, and its note gives the date and what was looked at

#### Scenario: Only the owner can settle it
- **WHEN** a source could be read, but only by a choice that is the owner's, such as an exception to a rule
- **THEN** it has `not_filled: undecided`, and its note says what has to be decided

#### Scenario: Only waiting
- **WHEN** an entry says `waits_for: "its regions"`
- **THEN** `run` does not fetch it, and its state is `waiting` with that reason

#### Scenario: Covered by an entry that is not filled
- **WHEN** an entry names in `covered_by` one that has a `not_filled` reason
- **THEN** a test fails and names the entry

### Requirement: The live pipeline's entries stay as they are
Until the cutover, the entry hash and the request hash of every entry the live pipeline reads SHALL be those recorded when the rebuild began, so that no publisher is asked again because the rebuild changed.

#### Scenario: A live entry is edited
- **WHEN** any key of such an entry changes, or a change to a connector alters the requests it is asked with
- **THEN** a test fails and names the source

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

### Requirement: Bodies are stored once, as served
A body SHALL be stored with the bytes served and recorded under their SHA-256, and reading it SHALL check that hash. A body of 8 MB or more is a file named by its hash; smaller ones are rows of the snapshot's pack. A body an earlier snapshot holds SHALL NOT be stored again, and a stored file SHALL NOT be overwritten. A local copy MAY be removed once the published dataset is confirmed to hold it.

#### Scenario: The same body arrives twice
- **WHEN** two units return identical bytes
- **THEN** one body is stored and both unit records point to it

### Requirement: A refused source is left for the rest of the run
When no step of the access ladder answers for a source, no snapshot SHALL be written, the run SHALL record the source as `refused`, and it SHALL NOT be asked again in that run. Its stored bodies and tables SHALL stay as they were.

#### Scenario: Refused at every step
- **WHEN** the plain request and the browser are both refused
- **THEN** no snapshot is written and the run records the source as `refused`

### Requirement: A host's pause holds for the whole command
Any two requests of one command to one host SHALL be at least the interval apart that `fetch.yaml` gives that host, or its default interval, whichever sources they are for and whether the plain client or the browser sends them. Two commands running at once do not share the pause.

#### Scenario: Two sources on one host
- **WHEN** a run fetches a source and then another from the same host
- **THEN** the first request of the second waits for the host's interval after the last request of the first

#### Scenario: Two clients compared
- **WHEN** `probe --compare` has asked a host with our client
- **THEN** the browser asks it no sooner than the host's interval later

### Requirement: An attempt counts its requests
The run history SHALL hold, for each attempt on a source, the requests sent and how many of them were retries, for an attempt that failed as for one that did not.

#### Scenario: One retry
- **WHEN** a source is fetched and one of its requests answers 503 once
- **THEN** its row counts every request sent, that one included, and one retry

### Requirement: A setting does what it says
A key that `backoff` or `limits` of a catalogue entry accepts SHALL change what the system does, and any other key SHALL be refused by name. `check`, `land` and `run` SHALL follow the same settings. `backoff.attempts` SHALL be the most times one request is sent.

#### Scenario: Attempts
- **WHEN** an entry sets `attempts` to 3 and its host always answers 503
- **THEN** a request is sent at most three times

#### Scenario: A cap in a check
- **WHEN** an entry's scratch cap is smaller than its first body
- **THEN** `check`, `land` and `run` each fail as `resource`

#### Scenario: A key that does nothing
- **WHEN** an entry sets `backoff.pause_s`
- **THEN** it is refused and the message names the key

### Requirement: A check costs its sample
A check SHALL ask a publisher for the change marker, what the kind must know before its first page, the pages of its sample and one page past it, for every kind, and SHALL NOT read the rest of a listing.

#### Scenario: A long listing
- **WHEN** `check` is run on a portal of thousands of packages whose first page holds the whole sample
- **THEN** it asks for the marker and two pages

### Requirement: A source without a change marker is checked
A source whose service states no count, date or version SHALL pass a check when it is listed, read and decoded, and the verdict SHALL say that it gives no marker. A marker request that fails SHALL fail the check.

#### Scenario: No count
- **WHEN** a WFS answers its features and states no count
- **THEN** `check` answers `ok` and says there is no change marker

### Requirement: A fault of an entry is a verdict
An entry that cannot be loaded SHALL give `check` a verdict of class `invalid` that names the entry and the key at fault.

#### Scenario: A storage mode the kind does not have
- **WHEN** an entry of kind `wmts` says `storage: keep`
- **THEN** `check` answers `invalid` and names the modes `wmts` has

### Requirement: Every command remembers a failing host
`check`, `land`, `add` and `discover` SHALL NOT ask a host that has failed three times in a day with no answer between, and SHALL record whether it answered; a silence or a refusal is a failure. `add` and `discover` count any error while they list as one, and the check of a draft as `check` does. The four and `probe` share the record. `run` keeps its own count for each source, in the run history.

#### Scenario: Two sources of one host
- **WHEN** three checks of sources on one host have ended because it did not answer, and another source of that host is checked
- **THEN** it sends no request and says why

#### Scenario: The host answers again
- **WHEN** a host answers after two failures
- **THEN** the count starts again

#### Scenario: Only the check of a draft fails
- **WHEN** a host serves its listing to `add` or `discover` and refuses the page that the draft's check asks for
- **THEN** the refusal is recorded as the host's last answer

#### Scenario: A draft that nothing was sent for
- **WHEN** a draft cannot be built, or its client has stopped asking the host
- **THEN** nothing is recorded of the host

### Requirement: A listing stays on its host
`ogc_api` and `stac` SHALL refuse a page, child or item that is on another host than the entry's address, and name the host.

#### Scenario: A child elsewhere
- **WHEN** a STAC catalogue links to a child on another host
- **THEN** that host is not asked, and the check fails and names it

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

### Requirement: A blocked source has been tested beside a browser
An entry marked `not_filled: blocked` SHALL give in its note the date of a `probe --compare`, that its control site passed, and what our client and a headless browser each got; `probe --compare` SHALL print each of these. An entry whose data is on a host that refused both SHALL be marked `blocked` unless the owner decided otherwise (D175). One whose data's host answers SHALL NOT be; a web page that answers and only links to a refusing host is still blocked.

#### Scenario: Refused to both
- **WHEN** a host refuses our client and the headless browser, and the control site passes
- **THEN** the entry's note gives the date, both answers and that the control site passed, and the entry is `not_filled: blocked`

#### Scenario: The control is not mentioned
- **WHEN** a blocked entry's note gives both refusals and says nothing of the control site
- **THEN** a test fails and names the entry

#### Scenario: The browser passes
- **WHEN** a host refuses our client and serves the source's data to the headless browser
- **THEN** the entry is not marked blocked and the source is fetched through the browser step

### Requirement: A collection is landed by hand as a run lands it
`land <source> --units N` SHALL work for every kind. For a collection it SHALL fetch those of the first N listed files that are not held with the same change marker, and record them as `run` does, so that no file is asked for again because of it. It SHALL fail when a file fails.

#### Scenario: One file of a collection
- **WHEN** `land` is run with `--units 1` on an entry of kind `ckan_files` whose listing source is stored
- **THEN** one file is fetched and stored

#### Scenario: Files already held
- **WHEN** a collection is held whole, `land --units 1` is run on it, and then `run`
- **THEN** neither asks for a file

### Requirement: A fetch far smaller than the last is held
A whole fetch SHALL fail and be held when the bodies that carry its records have less than half the bytes of those of the last whole snapshot, fetched with the same parameters. The last snapshot SHALL stay current until a person runs `run --accept <source>`, which fetches the source again and takes what comes. Layer metadata and quarantined bodies are not counted. A sample and a collection's batch are never held.

#### Scenario: Most of the data is gone
- **WHEN** a publisher answers without an error and with less than half the bytes of the last whole fetch
- **THEN** no snapshot is written, what is published stays, and `status` shows the source as held, with the command that accepts it

#### Scenario: The drop is accepted
- **WHEN** `run --accept <source>` is run and the publisher still serves the smaller data
- **THEN** a snapshot of it is written, whose parent is the one that was current
