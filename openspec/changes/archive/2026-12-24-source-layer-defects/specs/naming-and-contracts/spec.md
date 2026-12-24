# Spec Delta

## ADDED Requirements

### Requirement: Canonical JSON passes the standard's own cases
The vectors of canonical JSON SHALL include the examples RFC 8785 publishes: its key order by UTF-16 code units, its strings and the number samples of its appendix B, less those outside what the rebuild accepts, each listed with the reason. Each type of cell that a row hash accepts SHALL have a vector.

#### Scenario: The standard's examples
- **WHEN** the vectors are run
- **THEN** the bytes for each published example equal those the RFC gives

#### Scenario: A cell type without a vector
- **WHEN** the vector of a cell's canonical value is taken out
- **THEN** the coverage test fails and names the function

## MODIFIED Requirements

### Requirement: A value with a meaning has one name
In `connectors`, `contracts`, `store`, `landing`, `producers`, `engine`, `runner` and `harness`, a value that an enumeration or one-word constant declares SHALL NOT be compared, matched or passed by keyword as a bare string, and `runner` MUST NOT name a connector kind. A string that is right as it stands SHALL be listed in the test with its reason. Column names, facet names and option keys are not covered.

#### Scenario: A bare string is planted
- **WHEN** a module of these packages compares, matches or passes by keyword a declared value as a string
- **THEN** the fast test fails and names the place

#### Scenario: A listed string is no longer needed
- **WHEN** a string listed with its reason is no longer in the code
- **THEN** the fast test fails and names it
