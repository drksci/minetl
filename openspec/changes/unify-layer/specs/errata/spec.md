# Spec Delta

## MODIFIED Requirements

### Requirement: One shape for every correction
An erratum SHALL state its id, the source and table, the operation, a reason, evidence, its author and its date. It SHALL name one record by a publisher's column and value, with a guard: a column of the record and the publisher's value of it when the erratum was written; or it SHALL name no record and one column, and is then about what that column means. The operation SHALL be one of `replace`, `clear`, `exclude`, `link`, `unlink` and `note`.

#### Scenario: An unknown operation
- **WHEN** a row has an operation that is not in the enumeration
- **THEN** the list is refused, and the message names the row's id and the column

#### Scenario: No record and no column
- **WHEN** a row names no key and no column
- **THEN** the list is refused, and the message names the row's id

#### Scenario: No guard
- **WHEN** an `exclude` names a record and no column to compare
- **THEN** the list is refused, and the message names the row's id

#### Scenario: About a column
- **WHEN** a `replace` names a column and no key, and its value is a property of the vocabulary
- **THEN** it is accepted as the meaning of that column

## ADDED Requirements

### Requirement: Errata are applied when a table is mapped
An erratum that fits SHALL be laid over a copy of the stored table before it is mapped; the stored table SHALL NOT change, and every statement that an erratum changed SHALL name it.

#### Scenario: A replaced value
- **WHEN** a `replace` fits a record
- **THEN** the statement has the erratum's value, origin `curated`, the erratum's id, and the publisher's value beside it

#### Scenario: The publisher changed the record
- **WHEN** the guard no longer matches
- **THEN** the erratum is `stale`, is not used, and is reported
