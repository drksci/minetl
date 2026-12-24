# harness

## ADDED Requirements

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
