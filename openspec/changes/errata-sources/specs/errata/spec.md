# Delta: errata

## ADDED Requirements

### Requirement: Errata are a shadow of their source
The errata of a source SHALL be kept in a source of their own, named as the source with `_errata` at its end. It SHALL be landed, stored, published and shown in `status` as any source is. It SHALL need no catalogue entry written by hand, and SHALL exist from the first erratum on. An erratum that links records of two sources SHALL be kept with the source of the record it names first.

#### Scenario: The first correction
- **WHEN** an erratum is added for a source that has none
- **THEN** its shadow is made with one row, and the snapshots and tables of the source are byte for byte the same

#### Scenario: One source's corrections change
- **WHEN** an erratum is added for one source and `run` is started
- **THEN** no other source is mapped again

#### Scenario: The source is withdrawn
- **WHEN** a source is withdrawn
- **THEN** its shadow is withdrawn with it

### Requirement: A row is checked when it is added
The command `errata add` SHALL check each row against the schema before anything is stored, and SHALL store all of the rows given to it or none.

#### Scenario: A row without a reason
- **WHEN** a row without a reason is added
- **THEN** nothing is stored, and the message names the row and the column

## REMOVED Requirements

### Requirement: The list is taken whole or not at all
**Reason**: there is no longer one list that a person edits. A row is checked when it is added, so a bad one never lands.
**Migration**: "A row is checked when it is added".
