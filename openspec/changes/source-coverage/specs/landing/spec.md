# Spec Delta

## Purpose

Defines the one contract every connector kind meets, how an entry says what is kept of its source, and what an entry
that cannot work has to say.

## ADDED Requirements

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
An entry that is never fetched SHALL have a `not_filled` reason from one list: `blocked`, `terms`, `login`, `no dataset`, `down`, `covered`, `undecided`. An entry that only waits SHALL say for what in `waits_for`, and its state is `waiting`. Either SHALL say in its note the date and what was looked at, and one that is `covered` SHALL name in `covered_by` an entry that is read.

#### Scenario: A web page
- **WHEN** an entry points at a publisher's web page and no dataset was found behind it
- **THEN** it has `not_filled: no dataset`, and its note gives the date and what was looked at

#### Scenario: Only the owner can settle it
- **WHEN** a source could be read, but only by a choice that is the owner's, such as an exception to a rule
- **THEN** it has `not_filled: undecided`, and its note says what has to be decided

#### Scenario: Only waiting
- **WHEN** an entry says `waits_for: "its regions"`
- **THEN** `run` does not fetch it, and its state is `waiting` with that reason

### Requirement: The live pipeline's entries stay as they are
Until the cutover, the entry hash and the request hash of every entry the live pipeline reads SHALL be those recorded when the rebuild began, so that no publisher is asked again because the rebuild changed.

#### Scenario: A live entry is edited
- **WHEN** any key of such an entry changes, or a change to a connector alters the requests it is asked with
- **THEN** a test fails and names the source
