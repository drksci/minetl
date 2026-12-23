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
