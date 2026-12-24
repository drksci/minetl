# naming-and-contracts Specification

## Purpose

Defines the names, paths, keys, hashes and enumerations of the rebuild in one pure module, with conformance vectors
that an implementation in any language must pass.

## Requirements

### Requirement: Single origin of names
A path in a folder of the store or of a published dataset SHALL be built by a function or constant of `minetl.contracts`. No module of `store`, `landing`, `producers`, `engine`, `harness` or `runner` SHALL contain a string literal that starts with `raw/`, `blobs/`, `tables/`, `facets/`, `snapshots/` or `staging/`.

#### Scenario: A literal path is planted
- **WHEN** a module of these packages contains the literal `"facets/site"`
- **THEN** the contracts test fails and names the file and line

### Requirement: Deterministic keys
`input_hash`, `row_hash`, `params_hash` and `snapshot_id` SHALL be SHA-256 over canonical JSON (RFC 8785), as lower-case hex or, for `snapshot_id`, unpadded lower-case base32. They MUST NOT depend on time, run, machine or input order. `snapshot_id` SHALL include its parent. A `unit_id` is readable text, not a hash.

#### Scenario: Input order changes
- **WHEN** `input_hash` is computed twice with the same named inputs in different orders
- **THEN** both results are equal

### Requirement: Conformance vectors
Every function that `minetl.contracts` exports with a name ending in `_path`, `_id` or `_hash`, and `jcs`, SHALL have a named input and expected output in `contracts/vectors`, and the test suite SHALL run every vector.

#### Scenario: A rule changes without its vector
- **WHEN** a path function's output changes and its vector does not
- **THEN** the vector test fails

### Requirement: A value with a meaning has one name
In `connectors`, `contracts`, `store`, `landing`, `producers`, `engine`, `runner` and `harness`, a value that an enumeration or one-word constant declares SHALL NOT be compared, matched or passed by keyword as a bare string, and `runner` MUST NOT name a connector kind. A string that is right as it stands SHALL be listed in the test with its reason. Column names, facet names and option keys are not covered.

#### Scenario: A bare string is planted
- **WHEN** a module of these packages compares, matches or passes by keyword a declared value as a string
- **THEN** the fast test fails and names the place

#### Scenario: A listed string is no longer needed
- **WHEN** a string listed with its reason is no longer in the code
- **THEN** the fast test fails and names it

### Requirement: A publisher's column is never displaced
When a publisher has a column of a name a reader adds, the table SHALL keep the publisher's column under its own name
with its values, and SHALL write the reader's column as `minetl_<name>`, prefixed again while that name is taken. A
connector's row key SHALL be the name the reader's identity column really has.

#### Scenario: A property named like the feature id
- **WHEN** a feature has properties named `feature_id` and `geometry_wkb`
- **THEN** both are columns with the values served, and the feature's own id and geometry are `minetl_feature_id` and
  `minetl_geometry_wkb`

### Requirement: Canonical JSON passes the standard's own cases
The vectors of canonical JSON SHALL include the examples RFC 8785 publishes: its key order by UTF-16 code units, its strings and the number samples of its appendix B, less those outside what the rebuild accepts, each listed with the reason. Each type of cell that a row hash accepts SHALL have a vector.

#### Scenario: The standard's examples
- **WHEN** the vectors are run
- **THEN** the bytes for each published example equal those the RFC gives

#### Scenario: A cell type without a vector
- **WHEN** the vector of a cell's canonical value is taken out
- **THEN** the coverage test fails and names the function

### Requirement: Resources and file formats are named in the runner
In `runner`, the name of a resource and the format of a file SHALL NOT be a bare string in a call's argument or a dictionary's value. A string that is right as it stands SHALL be listed in the test with its reason.

#### Scenario: A resource or a format is planted
- **WHEN** a module of `runner` passes `"documents"` to a call, or has `{"format": "csv"}`
- **THEN** the fast test fails and names the place
