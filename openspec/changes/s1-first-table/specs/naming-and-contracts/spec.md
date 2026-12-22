# Spec Delta

## Purpose

Defines every name, path, key, hash, enumeration and record of the rebuild in one pure module, with
conformance vectors that any implementation in any language must pass.

## ADDED Requirements

### Requirement: Single origin of names
Every dataset path and key used by the rebuild SHALL be produced by a function of `minetl.contracts`, and no other module SHALL contain a dataset path literal.

#### Scenario: A literal path is planted
- **WHEN** a module outside `minetl.contracts` contains the string literal `"facets/site/v1"`
- **THEN** the contracts test suite fails and names the file

### Requirement: Deterministic keys
Keys and hashes SHALL be SHA-256 over RFC 8785 canonical JSON, encoded as lower-case hex or unpadded lower-case base32, and MUST NOT depend on time, run, machine, schema version or input order.

#### Scenario: Input order changes
- **WHEN** `input_hash` is computed twice with the same input hashes in different orders
- **THEN** both results are equal

#### Scenario: Canonical JSON link cases
- **WHEN** the RFC 8785 appendix inputs are canonicalised
- **THEN** the output bytes equal the RFC's expected output

### Requirement: Conformance vectors
Each contract function SHALL have a JSON vector file of named input and expected output pairs, and the Python test suite SHALL run every vector.

#### Scenario: A rule changes without its vector
- **WHEN** a path builder's output changes and its vector file is not updated
- **THEN** the vector test fails

### Requirement: Record schemas
Snapshot, blob row, edition, current, lease, inference call and claim SHALL each have a JSON Schema, and every record written by the rebuild MUST validate against its schema before it is written.

#### Scenario: An invalid record
- **WHEN** a snapshot lacking `params` is passed to the writer
- **THEN** the write is refused with a contract error and nothing is written

### Requirement: Cell state
A cell SHALL carry exactly one of a value or a missing reason, with a origin when it has a value, using the enumerations of NAMING.md.

#### Scenario: Both value and missing reason
- **WHEN** a cell is constructed with a value and a missing reason
- **THEN** construction fails with a contract error
