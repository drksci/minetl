# harness Specification

## Purpose

Defines how every connector kind is proven from recorded answers of a real publisher, through the production code path
and with no network.

## Requirements

### Requirement: A pin is recorded from a real source
A pin SHALL be the answers that one `check` of a real source received, as served, recorded by `check --record` through the production client, with the entry's settings and what the tables came to. It SHALL be in `tests/pins/<kind>/` and at most 1 MB.

#### Scenario: Recording a pin
- **WHEN** `check <source> --record <folder>` is run on a source that works
- **THEN** the folder holds the answers and `pin.json`, and only counts are printed

#### Scenario: A source that fails
- **WHEN** the check fails
- **THEN** no pin is written

### Requirement: Replay without a network
The adapter contract suite SHALL run every registered kind on its pin: listing, landing, decoding and `check`, through the production code with a transport that answers only from the pin. A request that is not in the pin SHALL fail the test and name the host. A collection has no pin, because it is listed from another source's stored tables, which a pin does not hold: the suite SHALL run it on a written listing and a written file, and `check --record` SHALL say so and write nothing.

#### Scenario: Code attempts a request during replay
- **WHEN** a connector makes a request the pin does not hold
- **THEN** the replay fails and names the host

#### Scenario: A kind without a pin
- **WHEN** a kind is registered and `tests/pins` has no folder for it
- **THEN** the suite fails and names the kind, unless the kind is listed with the reason no publisher could be recorded, in which case the suite runs it on a written body

#### Scenario: A pin of a collection
- **WHEN** `check --record` is run on an entry of kind `ckan_files`
- **THEN** it says that a collection has no pin, and no folder is written

### Requirement: Expectations are not edited to pass
A pin SHALL state the tables it decodes to: each table's columns and types, its row count and a hash of its content, from every body the pin holds. They SHALL change only by recording again, in a pull request that says why the output changed.

#### Scenario: Output drifts
- **WHEN** a code change alters a table decoded from a pin
- **THEN** the replay test fails and names the table and what differs

### Requirement: The suite runs the formats and copies that sources are read from
The adapter contract suite SHALL run the `file` kind on a body of XML and of a SPARQL result, and the `arcgis` kind on pinned copies from the staging store.

#### Scenario: A document in one of those formats
- **WHEN** the suite runs a `file` source whose format is `xml` or `sparql_json`
- **THEN** it is listed, stored, decoded and checked as a source of any other format is

#### Scenario: Pinned copies
- **WHEN** the suite runs an `arcgis` source whose layers are pinned copies, over a client that fails every request
- **THEN** its tables hold every feature of the copies, decoded from the store alone, and no request was made

#### Scenario: A pinned copy that is not in the staging store
- **WHEN** a pinned file is missing
- **THEN** the source fails, and no snapshot is written
