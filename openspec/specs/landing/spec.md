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
The requests of one source to a host SHALL be a pause apart, and one run SHALL fetch one source at a time from a host. A transient failure SHALL be retried with backoff. A refusal SHALL NOT be retried: the access ladder of D83 is followed. A block stands unless the owner decided otherwise for that source (D175). Each wait for the server's next bytes SHALL be bounded; the total time of one answer is not.

#### Scenario: Transient failure
- **WHEN** a request returns 503, then 504, then 200
- **THEN** the body is returned once, after a longer wait each time

#### Scenario: Refusal
- **WHEN** a request returns 401, 403 or 451
- **THEN** the same request is not sent again

#### Scenario: A silent server
- **WHEN** a server sends nothing for the read timeout, 120 seconds unless the entry says otherwise
- **THEN** the request ends as `transient`, and is not retried after the source's time cap

#### Scenario: A slow and steady answer
- **WHEN** an answer keeps arriving, however slowly, and the source's time cap passes
- **THEN** it is received to its end, and its host is held until then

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
A body SHALL be stored with the bytes served, under their SHA-256, and reading it SHALL check that hash. One of 8 MB or more is a file named by its hash; smaller ones are rows of the snapshot's pack. A body an earlier snapshot holds SHALL NOT be stored again, and a stored file SHALL NOT be overwritten, except that one found not to match its hash MAY be replaced by bytes that do. A local copy MAY be removed once the published dataset is confirmed to hold it.

#### Scenario: The same body arrives twice
- **WHEN** two units return identical bytes
- **THEN** one body is stored and both unit records point to it

#### Scenario: A damaged stored body
- **WHEN** a byte of a stored body changed, a reader found it, and the next fetch is served the same bytes
- **THEN** its file, or its pack, is again what it was byte for byte, no other file is written, and the snapshot is the same

#### Scenario: A pack that cannot be made again
- **WHEN** a body of a damaged pack is no longer served
- **THEN** the others are stored in the next snapshot's pack, and a reader of the earlier snapshot is given them from there

#### Scenario: A healthy store
- **WHEN** a fetch is served the bytes that are stored, and no reader found damage
- **THEN** no stored file is written, and none is read to look for damage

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

### Requirement: Units are fetched by memoised components
Each unit of a source SHALL be fetched by one CocoIndex component, keyed by a stable path and a version. A unit whose version is unchanged and whose body is waiting or stored MUST NOT be requested again.

#### Scenario: One layer of two changes
- **WHEN** a source of two layers with edit dates is fetched again and one edit date has changed
- **THEN** pages of that layer are requested and no page of the other is

#### Scenario: A weak marker
- **WHEN** a source has only a row count, its last fetch was whole, and it is due again
- **THEN** every page is requested

#### Scenario: Our code changes
- **WHEN** the code that fetches is edited and the requests it sends are the same
- **THEN** no unit is requested because of the edit

### Requirement: The engine never deletes what is stored
The files CocoIndex tracks SHALL be in the work folder only. A stored body, snapshot or pack MUST NOT be changed or removed because a publisher dropped a unit, a listing was partial, or a component was not mounted.

#### Scenario: A layer shrinks
- **WHEN** a layer that had ten pages is fetched again and has eight
- **THEN** the new snapshot lists eight, and all ten earlier bodies are still in the store

#### Scenario: The listing fails
- **WHEN** listing raises an error
- **THEN** no snapshot is written, no record of an earlier unit is removed, and the store is unchanged

### Requirement: An empty listing removes nothing
A listing of no units, for a source whose last whole snapshot had some, SHALL fail before anything is mounted, unless a person has accepted the drop. No record and no waiting body SHALL be removed by it. A listing that is shorter and not empty SHALL be fetched, and whether its snapshot is taken is decided as for any whole fetch.

#### Scenario: Nothing listed
- **WHEN** a publisher answers a listing with no items and no error, and the last fetch had items
- **THEN** the source fails, no record and no waiting body is removed, and the previous snapshot stays current

#### Scenario: Fewer items
- **WHEN** the listing has some of the units of the last one
- **THEN** the units listed are fetched and the records of the others are removed from the work folder

### Requirement: A record without its body is not trusted
Before a snapshot is written, every unit of the fetch SHALL have a readable record that lists its bodies, none included, and each of them SHALL be waiting or stored. A unit whose record is missing or cannot be read, or whose body is missing, SHALL be fetched again, and no other unit for that reason.

#### Scenario: A body removed by hand
- **WHEN** a waiting body is deleted between two runs
- **THEN** the next run requests its unit and no other, and writes a snapshot in which every body can be read

#### Scenario: A record removed by hand
- **WHEN** a unit's record is deleted and its version is unchanged
- **THEN** the next run requests that unit and no other, and no snapshot is written without it

#### Scenario: The record is spoiled
- **WHEN** the record of a finished unit is JSON but one of its values is not what it should be, such as its time
- **THEN** that unit is fetched again and no other

### Requirement: A killed fetch goes on
A run killed at any point SHALL cost, of the pages of a table and the files of a collection, at most those that CocoIndex had not committed: the ones in flight, and one that had just arrived. Those committed before it are not requested again by the next run, for a source whose marker has not changed. Units of an unfinished fetch without a strong marker SHALL be used until 12 hours after the last of them was finished.

#### Scenario: Killed in the fourth page of five
- **WHEN** a run is killed while it fetches the fourth page and is started again
- **THEN** only the fourth and fifth pages are requested

#### Scenario: Killed as a page is committed
- **WHEN** a run is killed after its third page arrived and before CocoIndex committed that page
- **THEN** the next run requests the third page and the later ones, and neither of the first two

#### Scenario: Killed before the commit
- **WHEN** a run is killed after the last page was finished and before the snapshot was written
- **THEN** the next run writes the snapshot and requests no page

#### Scenario: Killed in the first decode
- **WHEN** the first run of a source is killed after its snapshot was written and before its row in the run history
- **THEN** the next run requests no page

#### Scenario: Pages that are too old
- **WHEN** a source has a weak marker and the last page of its unfinished fetch was finished more than 12 hours ago
- **THEN** the next run requests every page

#### Scenario: A fetch longer than twelve hours
- **WHEN** a source has a weak marker, each run fetches some more of its pages, and the first is older than 12 hours
- **THEN** no finished page is requested again, and the fetch ends

#### Scenario: A file without a marker
- **WHEN** a file of a collection has no marker, waits to be committed, and was finished more than 12 hours ago
- **THEN** it is requested again

### Requirement: A single file is known by downloading it
A `file` source whose marker is the hash of its body SHALL be downloaded to read the marker, so a first fetch of one killed before its snapshot MAY download it again. Once a whole fetch with a validator is in the run history, the request SHALL be conditional.

#### Scenario: Killed in the first fetch
- **WHEN** a file with no whole fetch in the history was downloaded and the run is killed before the snapshot
- **THEN** the next run downloads it again and writes one snapshot

#### Scenario: Fetched before
- **WHEN** a file with a validator was fetched whole and is due again
- **THEN** it is asked for with a conditional request

### Requirement: The time cap ends a fetch from inside
A source's time cap SHALL be applied to every request of the source, that of its marker and listing included, in one place, and an update MUST NOT be ended by cancelling it. Whether time is left SHALL be asked after the host's pause, just before a request is sent; the first request of a source is always sent. After the cap no further unit SHALL be requested, and finished units SHALL be kept for the next run.

#### Scenario: A hanging server
- **WHEN** a request is still waiting when the source's cap is reached
- **THEN** the update ends by itself as `transient`, no other unit of the source is requested, and other hosts are not held up

#### Scenario: The cap passes in the pause
- **WHEN** the cap passes while a request waits for its host's pause to end
- **THEN** the request is not sent

### Requirement: No unit is asked for twice at once
A source's engine state SHALL NOT be opened again, and its host SHALL NOT be given to another source, while a request of the source is in flight, that of its marker and listing included. This SHALL hold after the time cap and after a cancelled run.

#### Scenario: Opened again after a cancel
- **WHEN** a fetch is cancelled during a request and the source is started again in the same process
- **THEN** the publisher never has two requests of that source at the same time

#### Scenario: Cancelled during the marker
- **WHEN** a fetch is cancelled while its change marker is asked for
- **THEN** it ends only when that request has ended

### Requirement: Whole sources and collections fail differently
A source of tables SHALL give no snapshot unless every unit arrived. In a collection a file that fails SHALL be left out
and recorded with its error class. A run that got none of the files it asked for SHALL have failed, unless the
collection holds files and all it asked for are gone (404 or 410). A run that has not failed SHALL carry the class and
the files it missed. A host that keeps refusing or failing SHALL be asked for nothing more in that run.

#### Scenario: A page fails
- **WHEN** the third page of a table fails after its retries
- **THEN** no later page is requested, no snapshot is written, and the run row has the error class

#### Scenario: A file fails
- **WHEN** one file of a batch is gone at the publisher
- **THEN** the other files are committed and the run row names the one that failed

#### Scenario: The host refuses
- **WHEN** three files in a row are refused
- **THEN** no further request is made to that host in that run, and what was fetched is committed

#### Scenario: Every file fails
- **WHEN** a run of a collection that holds nothing asks for two files, and both are gone at the publisher
- **THEN** its row is `failed` with the class of that failure, and the source is tried less and less often

#### Scenario: Some files fail
- **WHEN** one of the two arrives
- **THEN** the row is `ok`, has the class of the other's failure, and `status` says that one file failed

#### Scenario: Only gone files are left
- **WHEN** a collection holds files, and the publisher answers 404 or 410 for every other one it lists
- **THEN** its row is `ok` with their count and class, `status` shows the count, no person is needed, and it is asked again at its cadence

### Requirement: Fetching memory is bounded
Page bodies SHALL be written to disk as they arrive, and at most one page SHALL be read into memory at a time in a run, however many hosts are asked. Waiting for a publisher MUST NOT hold up the reading of another's page.

#### Scenario: Ten times the sources
- **WHEN** ten paged sources of one size are fetched in place of one, with hosts asked side by side
- **THEN** peak memory grows by less than 20 percent

#### Scenario: A slow host
- **WHEN** one host does not answer while another serves its pages
- **THEN** the second source is fetched to its end

### Requirement: A source that is not stored leaves no engine state
For an entry with `storage: never` the engine SHALL keep nothing: no work folder, no record and no memo entry that holds a body or a row of the source.

#### Scenario: Checked and run
- **WHEN** `check` and then `run` are started on an entry with `storage: never`
- **THEN** there is no fetch folder for the source, and no byte of a served body is in the work folder

### Requirement: A damaged body is never stored
Each waiting body SHALL be hashed as it is stored. When its bytes are not those that were received, nothing of the snapshot SHALL be written, the body SHALL be removed, and its unit alone SHALL be fetched again.

#### Scenario: One byte changed before the commit
- **WHEN** a run is ended before its commit, one byte of a waiting body changes, and the source is run again
- **THEN** that unit and no other is requested, and every body of the snapshot has the hash that is recorded

#### Scenario: A file of a collection
- **WHEN** the damaged body is a file of a collection
- **THEN** the other files of its batch are committed, and that file is fetched again in the same run

### Requirement: Only the current fetch waits in scratch
Before a source is fetched, every waiting body that no record of this fetch names SHALL be removed. What an earlier fetch left MUST NOT count against the scratch cap.

#### Scenario: The publisher's data changed between two failed fetches
- **WHEN** a fetch fails before its commit, the change marker changes, and the source is fetched again with a cap that holds one fetch
- **THEN** the second fetch is not refused for want of scratch

### Requirement: A state that cannot be used costs its own source
Engine state that a killed process had open SHALL be tried in another process before it is used. It SHALL be discarded when that process does not end in order, when LMDB reports damage, or when two processes in a row ended while they had it open and nothing was finished in between. It SHALL NOT be discarded for a kill alone.

#### Scenario: A real kill
- **WHEN** a run is killed during a fetch and started again
- **THEN** the finished units are not requested again

#### Scenario: Overwritten pages
- **WHEN** the pages of one source's state were overwritten and a process was ended by them
- **THEN** the next run fetches that source again, asks for nothing of the other sources, and ends in order

#### Scenario: A spoiled page that the trial does not see
- **WHEN** a state is damaged between two runs in a page that the trial cannot read
- **THEN** at most two runs are ended by it, and the third discards the state and fetches the source again

#### Scenario: Killed again and again with progress
- **WHEN** each of several runs is killed after it finished one more page
- **THEN** no finished page is requested again

### Requirement: Landing by hand and a run exclude each other
`land` SHALL take the lock of the store that `run` takes, and SHALL ask for nothing while another holds it.

#### Scenario: A run is working
- **WHEN** `land` is started while `run` works on the store
- **THEN** it says so, and sends no request

### Requirement: A run can stop before publishing
`run --no-publish` SHALL fetch what is due, store it and decode it, and SHALL build no facet. It MUST NOT change a published dataset, and SHALL read one only for a stored file that was cleared here. It SHALL need no token, and SHALL say in its summary that nothing was published. The next ordinary run SHALL publish what waits, as if every run had been an ordinary one, and SHALL NOT fetch it again.

#### Scenario: Stored and not published
- **WHEN** a source is due and `run --no-publish` is started without a token
- **THEN** its bodies, snapshot and tables are in the store, no facet is built, and no dataset is asked for anything

#### Scenario: The next ordinary run
- **WHEN** an ordinary run follows
- **THEN** both datasets hold what they would hold after ordinary runs alone, and the source is not requested again

#### Scenario: A source that could not be published before
- **WHEN** the last publishing of a source failed and `run --no-publish` is started
- **THEN** `status` goes on saying that it failed

#### Scenario: A collection ordered by a facet
- **WHEN** a collection is ordered by a facet that has not been built
- **THEN** it waits, and is fetched by an ordinary run

#### Scenario: A held source
- **WHEN** a source is held because a column that a facet reads is gone, and `run --no-publish --accept` names it
- **THEN** it stays held, until an ordinary run accepts it

#### Scenario: A damaged file
- **WHEN** a stored file of a collection is damaged and `run --no-publish` is started
- **THEN** `status` goes on saying that the source needs a person

### Requirement: An entry may state the shape of its rows
A catalogue entry MAY name a JSON Schema that each row of its tables has to meet. A body with a row that does not SHALL be treated as one that cannot be read: it is stored as served and set aside, and the last readable body stays current. An entry that names none SHALL be decoded as before.

#### Scenario: A row that does not fit
- **WHEN** an entry names a schema and a new body has a row that breaks it
- **THEN** the source's tables are those of the last readable body, and the run names the column

#### Scenario: No schema
- **WHEN** this is built and an entry names no schema
- **THEN** its source is not fetched or decoded again because of it

### Requirement: A source may be asked on every run
An entry with the cadence `always` SHALL be due whenever `run` is started, subject to the wait that follows repeated failures.

#### Scenario: Unchanged since the last run
- **WHEN** `run` is started twice in a minute and the file has not changed
- **THEN** the second run asks once, receives no body and writes no snapshot

### Requirement: A spoiled line or file costs itself
The run history and the log of probes SHALL be read a line at a time: a line that is not a row SHALL be left out, and
`status` and `run` SHALL say how many of the history's were. A source whose snapshot, entry or listing cannot be read
SHALL be shown as needing a person, and every other source SHALL be shown as if nothing were wrong.

#### Scenario: A line is spoiled
- **WHEN** a line of the run history is cut, is not text or has a time that is none
- **THEN** a run and `status` work from the other lines, and say that one was left out

#### Scenario: A snapshot is cut
- **WHEN** `status` or `run --dry-run` meets a snapshot that cannot be read
- **THEN** that source needs a person, and the lines of the others are as before

### Requirement: A damaged file of a collection is left out
A stored file of a collection that is damaged, and that no other place holds whole, SHALL be left out when its batch is
decoded, and the other files SHALL keep their rows. The source SHALL need a person, by the file's name, until the file
is fetched again or put back. The rows of a file that is whole again SHALL come back with no other step.

#### Scenario: The publisher no longer lists it
- **WHEN** one of three stored files is damaged and is not listed any more
- **THEN** the rows of the other two are there, and `status` names the third as needing a person

#### Scenario: It is put back
- **WHEN** a person puts the published copy of the file in its place
- **THEN** the next run decodes all three, and nobody is needed

### Requirement: An image states the entry's CRS
An image asked of a map service SHALL be stored only when the CRS its header states is the entry's.

#### Scenario: Another CRS
- **WHEN** an image has the size, bands and edges that were asked for, in another CRS
- **THEN** it is not stored, and that window alone has failed

### Requirement: Each cadence has its own period
A source SHALL be asked again after the period its entry's cadence names: every run, a day, a week, 30 days, half a year
or a year. One that is `one-off` or `frozen` SHALL be asked again only when a person names it in `run --accept`, or when
its entry asks the publisher for something else than its last fetch did. A cadence with no known period SHALL be asked
weekly.

#### Scenario: A yearly source
- **WHEN** a source whose cadence is `annual` was fetched 364 days ago
- **THEN** `run` asks its publisher for nothing, and a day later it is due

#### Scenario: A source that was published once
- **WHEN** the options of a `one-off` source that was fetched years ago are changed
- **THEN** the next run fetches it once, and a changed title alone fetches nothing

### Requirement: An entry has only the keys that are known
The rebuild SHALL refuse an entry with a key that is neither a setting nor one of the descriptive keys it lists, and
SHALL name the key and the one that may have been meant. The other entries SHALL be read as before.

#### Scenario: A misspelt setting
- **WHEN** an entry says `cadance: daily`
- **THEN** it is refused as having no such key, `cadence` is suggested, and no default is used in its place

### Requirement: A supplied certificate serves its listed host alone
Where a server omits its intermediate certificate, the client SHALL complete the chain from the one listed for that host by name. A connection to any other host, by a redirect too, MUST NOT trust it. The chain SHALL end at a public root, and verification and the check of the host's name MUST NOT be turned off.

#### Scenario: A listed host
- **WHEN** a listed host sends its own certificate alone
- **THEN** the request verifies, and the same request to an unlisted host fails

#### Scenario: A redirect to another host
- **WHEN** a listed host redirects to an unlisted one that sends its own certificate alone
- **THEN** the request fails, and nothing is read

#### Scenario: A wrong certificate
- **WHEN** a listed host sends a certificate that has expired, names another host or was signed by another intermediate
- **THEN** the request fails

### Requirement: The network links of a KML document are read
Where a KML document links to KML or KMZ files, one table SHALL hold the placemarks of all of them, and each row SHALL name its file. A linked file SHALL be stored as served and be a unit of its own: one that is gone or cannot be read costs itself only and is counted. Links to another host MUST be refused, and the depth and number of links SHALL be bounded.

#### Scenario: A document that only links
- **WHEN** a KML document holds no placemark and links to two files that hold three each
- **THEN** the table has six rows, each with the address of its file

#### Scenario: A link to another host
- **WHEN** a link names another host
- **THEN** the source fails as `changed_shape` and the message names the host

#### Scenario: A fetch killed halfway
- **WHEN** a fetch is killed, or reaches its time cap, with half of the files received
- **THEN** the next one asks only for the others

#### Scenario: Files that cannot be read
- **WHEN** one linked file is cut short, damaged, locked with a password or in an encoding that cannot be read
- **THEN** the rows of the other files are stored, and that file is counted as failed and asked for by a later run

### Requirement: A file of a collection is asked for again with its validator
Where a kind keeps the server's validators, a file of a collection that is due again SHALL be asked for with the ETag it was last served with, and a 304 SHALL stand for the stored body. A file that is unchanged MUST NOT repeat its rows in the table.

#### Scenario: One file of four has changed
- **WHEN** four files are due again and the server answers 304 for three
- **THEN** one body is received, and only its rows are added

#### Scenario: A server without validators
- **WHEN** the server gives no ETag and the files are unchanged
- **THEN** each is received again and no row is added

### Requirement: Where the paging of a WFS ends
A page that holds the features of the page before it SHALL be a changed shape, and the service SHALL NOT be asked for another. An entry MAY say `is_paged: false` for a service that gives every feature in one answer: it SHALL be asked once, and an answer that holds fewer features than matched, or as many as asked for and no total, SHALL be a changed shape. An answer with no body SHALL end the paging only after a page with fewer features than the first, and while no total says that more are owed.

#### Scenario: A service that ignores where a page starts
- **WHEN** the second page holds the same features as the first and only its time differs
- **THEN** the fetch ends as a changed shape after two requests, and the reason names `is_paged`

#### Scenario: An entry that says so
- **WHEN** the entry says `is_paged: false`
- **THEN** one page is asked for and the table holds its features

#### Scenario: No body past the last feature
- **WHEN** the first page holds 1,000 features, a later one 184, and the next answer has no body
- **THEN** the fetch ends and the table holds the features of the pages

#### Scenario: No body after a full page
- **WHEN** an answer has no body and the page before it was as long as the first
- **THEN** the fetch fails and the last good snapshot stays

### Requirement: The Hub cannot be reached
A connection to the Hub that fails or times out SHALL be `transient`, for a read and for a write, and SHALL NOT be taken for the fault of one source, unless a later commit of the same run gets through. A run SHALL go on without it: the publishers that are due are asked, what is stored waits, and one row SHALL say why nothing was sent.

#### Scenario: No connection while publishing
- **WHEN** the Hub cannot be reached
- **THEN** the row's error class is `transient`, and the next run tries again

#### Scenario: Away for a day
- **WHEN** two sources are live, and the Hub gives no answer or a server error to every run for over a day
- **THEN** neither source is said to fail, and `status` says that publishing waits and needs a person

#### Scenario: Commits fail while reads work
- **WHEN** every commit of a run is answered with a server error or not at all
- **THEN** the sources wait and none is said to fail

### Requirement: A fetch holds what the publisher counted
A whole fetch of a kind that asks the publisher for a count (`arcgis`, `ogc_api`, `ckan`, `wfs`) SHALL fail as a changed shape when it ends with fewer records than that count. The count SHALL be asked for once more before it fails, and the later one decides. The last snapshot SHALL stay current, and the next try SHALL ask for every page again. A count lower than what arrived is no fault, since some services cap it. A sample is not compared.

#### Scenario: A page that wrongly says it is the last
- **WHEN** the service counts 62,409 features and a page says that 23,999 matched and ends there
- **THEN** the fetch fails, its row says how many of how many arrived, and the last good snapshot stays

#### Scenario: A table that shrank while it was read
- **WHEN** fewer records arrived than were counted at the start, and the count asked for again is no more than arrived
- **THEN** the fetch is whole

#### Scenario: A capped count
- **WHEN** the service counts 1,000 and its pages go on past that
- **THEN** the paging goes on to its own end, and the fetch is whole

#### Scenario: The try after a short fetch
- **WHEN** a fetch came short and the publisher's change marker is still the same
- **THEN** the next try asks for every page again

### Requirement: No check without a sound count
Nothing SHALL be compared where the publisher gives no number (`numberMatched` missing or `unknown`), where a source has no count of its own (a staged file), or where an ArcGIS layer's features have no object ids. A page that cannot be read SHALL be left for the parse to refuse, and a fetch with one SHALL NOT be compared.

#### Scenario: An unknown count
- **WHEN** a WFS answers `numberMatched="unknown"`
- **THEN** the fetch ends where its pages end and is whole

#### Scenario: Features without object ids
- **WHEN** the features of an ArcGIS page have no value for the object id
- **THEN** the fetch is not compared with the count

### Requirement: A short answer of an ArcGIS server is asked for in halves
A page of an ArcGIS layer read by offset or by object id order that holds fewer rows than were asked for and does not say that there are more SHALL be asked for at half the size, down to `min_page_size`. The halves of a geometry window that lack a row SHALL be asked for on their own, down to one row. An answer that holds every row SHALL cost no further request, and the frozen pipeline SHALL send the requests it always did.

#### Scenario: An answer cut short in silence
- **WHEN** a server gives at most three rows an answer and does not say that there are more
- **THEN** every row arrives, each with its geometry

#### Scenario: A healthy layer
- **WHEN** every page and window holds the rows asked for
- **THEN** the requests are those sent before this requirement

### Requirement: Rows that never come are named
A fetch of an ArcGIS layer that ends short of the count SHALL fail as any short fetch, and its message SHALL name the first object ids that did not come and how many more there are. ArcGIS rows SHALL be counted by object id: one that came twice counts once.

#### Scenario: One row is missing
- **WHEN** 20 of 21 rows arrive and the row with object id 5 does not come at any size
- **THEN** the fetch fails, the message names 5, and the last table stays

### Requirement: Geometry a server leaves out is counted
For an entry that says its server gives some rows no geometry (`gappy`), each such row SHALL be kept with a null geometry, and `status` and `catalog_source` SHALL say how many of the stored rows have none.

#### Scenario: Three rows without geometry
- **WHEN** 3 of 21 rows come without geometry when each is asked for alone
- **THEN** the table has 21 rows, and `status` and `catalog_source` say that 3 of the 21 have no geometry

### Requirement: Windows of an image service are fetched for written envelopes
An entry of kind `arcgis_image_windows` SHALL give, for each envelope it names and each item in its listing source's stored table whose footprint covers the centre of that envelope, the image the service draws of the envelope, stored as served. The envelopes SHALL be those written in the entry or of the study area it names, and an entry that has none is `invalid`. An envelope with no such item SHALL give no window, and SHALL NOT stop the others.

#### Scenario: Two dated surfaces
- **WHEN** an entry names one envelope, and two of the three listed items have a footprint that covers its centre
- **THEN** two images are stored, each requested for one item alone and at that item's resolution

#### Scenario: Nothing at one envelope
- **WHEN** an entry names two envelopes, and a listed item covers the centre of only one
- **THEN** one image is stored, and the run reports one unit listed and none failed

#### Scenario: No envelope
- **WHEN** an entry names neither envelopes nor a study area
- **THEN** its check answers `invalid`, and nothing is asked of the publisher

### Requirement: A window over the service's limit is a grid of images
A window larger than the service's own pixel limit, as its stored description states it, SHALL be fetched as a square grid of equal images that meet edge to edge.

#### Scenario: A window over the limit
- **WHEN** an envelope is 3,000 pixels a side and the limit is 2,048
- **THEN** four images of 1,500 pixels a side are stored, which cover the window and share their edges

### Requirement: A window is drawn at the item's own resolution
An image SHALL be requested at the item's own resolution, or the service's when it has no items, unless the entry names a cell size. An item that states no resolution SHALL be drawn at the service's own. An entry MAY bound the items by resolution and MAY ask for the finest alone.

#### Scenario: The finest alone
- **WHEN** an entry asks for the finest item at 1 m or finer, and items of 0.2 m, 0.5 m and 2 m cover the centre
- **THEN** the item of 0.2 m is requested and no other

#### Scenario: A cell size in the entry
- **WHEN** an entry names a cell size of 5 for a service whose own is 0.5
- **THEN** a window of 1,920 units a side is requested as 384 pixels a side

### Requirement: Only listed images are drawn
An image SHALL be requested for an item of the stored listing. The service's own mosaic SHALL be requested only for an entry that says the service has no catalogue. An item that the service marks as satellite SHALL be drawn only for an entry that says so.

#### Scenario: A catalogue that lists nothing
- **WHEN** the listing of a service that should have items holds only the service itself
- **THEN** the source fails as `changed_shape` and no image is requested

#### Scenario: A satellite item in the listing
- **WHEN** a listing's filter let in a satellite item of 0.2 m, and an aerial item of 0.5 m covers the same centre
- **THEN** an entry that asks for the finest gets the aerial item, and the satellite item is not requested

### Requirement: Only a whole raster of the thing asked for is stored
A body of a raster source SHALL be stored only when it is a GeoTIFF of which every pixel can be read. An image of a window SHALL also have the size, the extent and the number of bands that were asked for. A body that fails this SHALL be a failure of that unit alone, and a later run SHALL ask for it again. No body SHALL be altered.

#### Scenario: An error page in place of a grid file
- **WHEN** a server answers one of two files with status 200 and an HTML page, and the other with the file
- **THEN** one file is stored, one is recorded as failed, and the next run asks for that one again

#### Scenario: Half an image
- **WHEN** a window is answered with a GeoTIFF whose second half is missing
- **THEN** it is not stored, and a later run asks for it again

#### Scenario: Another window's image
- **WHEN** a window is answered with an image of the right size whose extent is elsewhere
- **THEN** it is not stored

### Requirement: Files of a raster grid are fetched for written envelopes
An entry of kind `cog_grid_files` SHALL fetch, whole and as served, each file in its listing source's stored table whose footprint touches an envelope of the entry, and no other file.

#### Scenario: One cell of a hundred
- **WHEN** the listing has 100 cells and the entry's one envelope lies inside one of them
- **THEN** one file is requested and stored

#### Scenario: Across a boundary
- **WHEN** the envelope lies across the edge between two cells
- **THEN** both files are stored

### Requirement: A stored raster is described and not altered
Each stored image or grid file SHALL have one row in the table `raster` with the address of the listed thing it came from, its hash and size, and the coordinate system, extent, pixel dimensions, bands, pixel type and no-data value its header states. No value SHALL be worked out from its pixels.

#### Scenario: An elevation window
- **WHEN** a one-band GeoTIFF of 187 by 187 pixels is stored
- **THEN** its row has those dimensions, one band, and the hash of the bytes served

#### Scenario: A header that cannot be read
- **WHEN** a stored file is empty or cut short, so that its header cannot be read
- **THEN** its row has the hash and size and nulls for what the header would state, and the other rows are there

#### Scenario: An error in place of an image
- **WHEN** the service answers a window with an error document
- **THEN** that window is recorded as failed and not stored, and a later run asks for it again

### Requirement: A unit of a collection is asked for again when it may have changed
A stored unit of a collection whose listing gives a change marker SHALL be requested again only when the marker changes. One whose listing gives none SHALL be requested again only once its last fetch is older than the entry's cadence. Neither SHALL depend on what else the entry lists. A refetch that is interrupted SHALL go on from the units it had finished.

#### Scenario: A longer list
- **WHEN** an entry whose windows are held gets one more envelope
- **THEN** only the windows of that envelope are requested

#### Scenario: Nothing new
- **WHEN** a raster collection that is held whole is landed again within its cadence
- **THEN** no request is sent

#### Scenario: No marker, and a month gone by
- **WHEN** a window of a service that states no change marker was fetched 31 days ago and the cadence is monthly
- **THEN** it is requested again

#### Scenario: A refetch is stopped
- **WHEN** two windows are due again and the run is killed after the first
- **THEN** the next run requests the second and not the first

#### Scenario: A grid file that is still listed
- **WHEN** a grid file is held and the listing still has it at the same address
- **THEN** it is not requested, however long ago it was fetched

### Requirement: A listing of raster items is read in smaller pages when a page fails
A page of an image service's items that keeps failing for a passing cause SHALL be asked for again at half the size, down to a smallest page of ten items. The pages after it SHALL keep the size that was answered, also when the fetch is killed and started again. Footprints SHALL be stored as served at every size.

#### Scenario: A page too large to be answered in time
- **WHEN** a service lists 150 items and times out on any page of more than 30
- **THEN** all 150 are listed, in pages of 25, each with the footprint the service gives

#### Scenario: Killed after the size was reached
- **WHEN** that fetch is killed at its third page of 25 and run again
- **THEN** the first request for items is that page, of 25

### Requirement: Pinned copies are stored whole
A layer read from pinned copies SHALL be stored with its description beside its rows, as a layer read from its server is, so that its table can be built again from the store alone.

#### Scenario: The staging folder is lost
- **WHEN** the stored bodies of a pinned layer are decoded and the staging store is empty
- **THEN** the table is the same as when it was fetched

### Requirement: A list of object ids that comes short fails
A layer read by lists of object ids, which is a study area or a server that cannot page, SHALL NOT be asked for in halves. An answer that lacks a row of its list SHALL fail the fetch, and the last table SHALL stay.

#### Scenario: A list cut short
- **WHEN** a server gives 3 rows for a list of 21 object ids
- **THEN** the fetch fails and nothing of it is stored as the table

### Requirement: One answer cut at a smaller size is refused
Where an entry says `is_paged: false` and its request is sent again for fewer features, the answer SHALL be compared with the number that request asked for.

#### Scenario: A service that times out at the full size
- **WHEN** the request for 4 features times out, and the one for 2 is answered with 2 and no total
- **THEN** the fetch ends as a changed shape and nothing is stored

### Requirement: What a count cannot show
A table of a WFS or an OGC API in which a publisher's own id comes twice SHALL be refused. Where such a service gives its records no id, a record sent twice SHALL be counted twice: it can stand for one that was left out, and the fetch SHALL be whole.

#### Scenario: A repeated record
- **WHEN** a WFS counts 5 features, and its pages hold 5 of which one came twice
- **THEN** the table is refused when the features have ids, and is stored when they have none

### Requirement: A source that the Hub never takes
When a commit gets no answer or a server error, the run SHALL try the next one. When a later commit gets through, the failure SHALL be put down to the sources of the failed one; when the next fails too, the Hub SHALL be taken to be away. A row that says that sources wait SHALL name them when they are three or fewer.

#### Scenario: One of six
- **WHEN** six sources go in a commit each, and the Hub never answers the commit of the first
- **THEN** the other five and the facets are published, and what is said names the first

### Requirement: A fetch that gets nothing is failing
A fetch that reaches the time cap SHALL go on in the next run when it received anything. When it received nothing it SHALL be a failed attempt: it is waited for as any failure is, and `status` SHALL say so.

#### Scenario: A server that hangs
- **WHEN** a server gives no answer before the time cap in four runs, a day apart
- **THEN** `status` says that the source is failing and needs a person

### Requirement: A wrong clock stops no source
A source whose last run row is from a time that has not come SHALL be due.

#### Scenario: The clock was ten years ahead
- **WHEN** a source was fetched while the clock was ten years ahead, and the clock is right again
- **THEN** the next run asks for it

### Requirement: A sample has the number of pages asked for
For a source that is not a collection, `land <source> --units N` SHALL read the first N pages, or all of them where there are fewer. A page is as large as the entry's `page_size` says, or as the connector's own where the entry sets none.

#### Scenario: The entry sets no page size
- **WHEN** `land` is run with `--units 3` on a paged source whose entry sets no `page_size`
- **THEN** three pages are fetched

### Requirement: An answer cut short is never taken for the whole
Where a publisher states the length of an answer, a body that ends before that length SHALL be a transient failure, however it is read: whole, under a size cap, as a byte range or into a file. It SHALL be retried as any transient failure and MUST NOT be stored or decoded.

#### Scenario: A capped answer stops part-way
- **WHEN** a body is asked for under a size cap, the publisher states 1,200 bytes, and the connection ends after 400
- **THEN** the request is sent again, and when every try ends the same way the fetch fails as transient and nothing is stored

#### Scenario: A capped answer arrives whole
- **WHEN** a body is asked for under a size cap and every byte the publisher stated arrives
- **THEN** it is returned as served

### Requirement: Stored bodies are judged without holding them all
When the stored bodies of a source are judged after a decode failed, a readable body of rows SHALL be kept in memory only where the source has a part that is judged beside its rows. A source of rows alone SHALL hold no more than the body being judged and the one before it.

#### Scenario: Many pages of rows
- **WHEN** a source of six pages of rows and no other part is judged
- **THEN** at most two of its bodies are in memory at once, and what is set aside is the same as before

### Requirement: A changed licence text is held
A whole fetch SHALL be held when the publisher's own answers state a licence text that says something the texts last heard of the source did not. Its last snapshot SHALL stay published until a person runs `run --accept <source>`, which takes what comes and records the new text. `status` SHALL quote both texts. White space, capitals, dates, times and the years of a copyright notice SHALL NOT count, and no request SHALL be made for the text.

#### Scenario: The terms change
- **WHEN** an ArcGIS layer's `copyrightText` changes from one licence to another
- **THEN** the source is `held`, what is published stays as it was, and `status` shows both texts and `run --accept <source>`

#### Scenario: The data did not change
- **WHEN** the change marker is the one of the last fetch and the licence text is another
- **THEN** the source is held, and no page is asked for

#### Scenario: A text is heard for the first time
- **WHEN** a publisher's answers state a licence text and none is recorded for the source
- **THEN** the text is recorded and nothing is held

#### Scenario: Accepted
- **WHEN** `run --accept <source>` was run on a held licence text and the same text is served at the next run
- **THEN** the source is not held

#### Scenario: A new year or day
- **WHEN** a copyright notice differs from the last only in its year, or a text only in a date or a time
- **THEN** nothing is held

#### Scenario: Terms named by a year
- **WHEN** "Terms 2019" becomes "Terms 2024"
- **THEN** the source is held

#### Scenario: A text that is gone
- **WHEN** a publisher's answers no longer state a licence, and later state another than the last one heard
- **THEN** the first holds nothing and the second is held

#### Scenario: No text to watch
- **WHEN** a publisher's answers state no licence
- **THEN** none is recorded, no request is added and nothing is held

#### Scenario: The publisher's words stay here
- **WHEN** a source is held for its licence text and the facets are published
- **THEN** no published file has the new text

### Requirement: A first licence text that may forbid something is shown
When a publisher's answers state a licence text for the first time and it has the words of a restriction, `status` SHALL quote it for 30 days and SHALL hold nothing.

#### Scenario: All rights reserved
- **WHEN** a source with no recorded licence text states "All rights reserved"
- **THEN** its new data is published, and `status` has a line that quotes the text and asks for nothing

### Requirement: Only a hold that was shown is released
`run --accept <source>` SHALL release only what the source's last hold found, comparing licence texts whole. Anything else SHALL hold the source again, and `status` SHALL then show every reason. What was accepted SHALL stay accepted until a fetch succeeds, also when the attempt fails or is cut at the time cap.

#### Scenario: A licence and a drop
- **WHEN** a hold for a licence text is accepted and the fetch is then found far smaller than the last
- **THEN** the source is held again, what is published stays as it was, and `status` shows both reasons

#### Scenario: A column after a licence
- **WHEN** a hold for a licence text is accepted and a column that the shared tables use is then found gone
- **THEN** the source is held for the column

#### Scenario: Another text
- **WHEN** the licence text changed again after it was shown
- **THEN** accepting holds the source again and shows the later text

#### Scenario: A second text that differs
- **WHEN** a hold was for two new texts and one of them is another when it is accepted
- **THEN** the source is held again

#### Scenario: The network fails
- **WHEN** a hold is accepted and the fetch then fails or is cut at the time cap
- **THEN** the next attempt takes the accepted text and does not hold it

### Requirement: A table says its coordinate system
A table file with a geometry column SHALL name the CRS of its geometry in its metadata as `minetl.crs`, and carry the GeoParquet entry `geo` that says the same. The CRS is the one the publisher's answer states, else the catalogue entry's, else the one the protocol fixes. GeoJSON of which no page states one is in WGS 84. Where none is known, or each row states its own, `minetl.crs` SHALL be absent and `geo` SHALL say that the CRS is unknown. Geometry SHALL be ISO WKB.

#### Scenario: A reader that knows GeoParquet
- **WHEN** DuckDB reads a table of a source in EPSG:4283
- **THEN** the geometry column has the type GEOMETRY with that CRS

#### Scenario: The answer is in another CRS
- **WHEN** an ArcGIS or WFS page states another CRS than the catalogue entry
- **THEN** the source fails as `changed_shape`, the message names both, and its last table stays

#### Scenario: GeoJSON that states no CRS
- **WHEN** a WFS serves GeoJSON without a `crs`, and the catalogue entry names a projected one
- **THEN** the source fails as `changed_shape`

#### Scenario: Shapes with a height
- **WHEN** a publisher serves points with a height
- **THEN** the geometry has the same coordinates, as ISO WKB

### Requirement: A table's shapes can lie in the CRS it says
A table SHALL be refused as `changed_shape` when not one of its shapes can lie in its CRS: every coordinate of a projected CRS is a number of degrees, or none of a geographic one is. A shape at 0, 0 tells nothing, and one shape that can lie there is enough.

#### Scenario: Degrees under an entry in metres
- **WHEN** a layer that states no CRS serves only longitudes and latitudes, and its entry names EPSG:28355
- **THEN** the source fails, and its last table stays

### Requirement: A table names its key and how it is known
Every table file SHALL say in `minetl.key_from` one of `stated`, `found` and `none`. Unless it is `none`, `minetl.key_column` SHALL name one column that has a value on every row and repeats none. `stated` means that the service or its protocol guarantees it. An id that a server makes up at each request MUST NOT be called stated.

#### Scenario: A service with an object id
- **WHEN** an ArcGIS layer is decoded
- **THEN** its table names the object id field, `stated`

#### Scenario: A stated key that repeats
- **WHEN** two rows have the same object id
- **THEN** the table does not name that column as its key

### Requirement: A key that nobody states is looked for
Where no key is stated, a table of 20 rows or more in one file SHALL name as `found` the first of the publisher's columns, of text or whole numbers, that is filled and distinct on every row. A text column MUST NOT be named when a value has a space or more than 64 characters, when all are numbers and one has a decimal part, or when all are dates. A key that no longer qualifies MUST NOT stop the source.

#### Scenario: A register served as a file
- **WHEN** a CSV of 50 rows has a column `SITE_CODE` that is filled and distinct on every row, and none before it is
- **THEN** its table names `SITE_CODE`, `found`

#### Scenario: A measure, a date or a name
- **WHEN** the only columns distinct on every row hold decimal numbers, dates or names of several words
- **THEN** `minetl.key_from` is `none`

#### Scenario: A found key stops being distinct
- **WHEN** a later fetch repeats a value of the only column that qualified
- **THEN** `minetl.key_from` is `none`, and the table is published

#### Scenario: No column is distinct
- **WHEN** a CSV of 50 rows has no column that is filled and distinct on every row
- **THEN** `minetl.key_from` is `none` and no key column is named

### Requirement: The publisher's words for a column go with it
Where the stored answers give a column a label, a description or a list of coded values, the table file SHALL carry them as metadata of that column, as served. No request is added for them.

#### Scenario: Coded values
- **WHEN** an ArcGIS layer's field has an alias and a coded-value domain
- **THEN** the column of the table file has the alias and each code with its label

### Requirement: Rows keep the order they were served in
The rows of a table read from a file or a database SHALL be in the order in which the publisher served them. A table that is sorted instead SHALL be one whose service gives its records an id, sorted by that id.

#### Scenario: A text cut across rows
- **WHEN** a table of an Access database is decoded
- **THEN** row n of the file is row n of the publisher's table

### Requirement: A table that says the same is not written or uploaded again
A decoded table SHALL replace the stored and the published one only when its columns, types, rows, CRS, key, decoder version or the publisher's words for its columns differ. Which fetch it came from MUST NOT count as a difference.

#### Scenario: The same rows from a new fetch
- **WHEN** a publisher serves new bytes that hold the same rows
- **THEN** no table file is uploaded

#### Scenario: Only a label changed
- **WHEN** a publisher changes the alias of a field and no row
- **THEN** that table is uploaded once, and the next run uploads nothing

### Requirement: Every kind passes on what a publisher says of a column
Where a stored answer of a publisher gives a column a label, a description or coded values, the column of the decoded table SHALL carry them as served, whatever the protocol.

#### Scenario: A described column that is not of ArcGIS
- **WHEN** the stored answers of a source of another protocol describe a column
- **THEN** the decoded table carries the description, and no request is made for it

### Requirement: A file and where it is offered
Each content of a file found through a listing SHALL be one row of `blob`, and each address at which a listing offers a file SHALL be one row of `blob_origin`. The first address of a file SHALL have the SHA-256 of its content once it has been fetched; an alternate address is not fetched and has none. A single file that a source downloads by its own address, and the assets of a STAC item, SHALL have neither until something needs them.

#### Scenario: One file under two listings
- **WHEN** two listings offer the same bytes and both have been fetched
- **THEN** there is one `blob` row and two `blob_origin` rows that name it

#### Scenario: A file not fetched
- **WHEN** a listing offers a file that has not been fetched
- **THEN** it has a `blob_origin` row with no SHA-256 and no `blob` row
