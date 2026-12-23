# Spec Delta

## ADDED Requirements

### Requirement: Cell state
A cell SHALL carry exactly one of a value or a missing reason, with a origin when it has a value, using the enumerations of NAMING.md.

#### Scenario: Both value and missing reason
- **WHEN** a cell is constructed with a value and a missing reason
- **THEN** construction fails with a contract error
