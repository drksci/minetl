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
