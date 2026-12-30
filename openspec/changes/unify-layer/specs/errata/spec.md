# Spec Delta

## MODIFIED Requirements

### Requirement: One shape for every correction
An erratum SHALL state its id, the source and table, the operation, a reason, evidence, its author and its date. It SHALL name one record by a publisher's column and value, with a guard: a column of the record and the publisher's value of it when the erratum was written; or it SHALL name no record and one column, and is then about what that column means. The operation SHALL be one of `replace`, `clear`, `exclude`, `link`, `unlink` and `note`.

#### Scenario: An unknown operation
- **WHEN** a row has an operation that is not in the enumeration
- **THEN** the list is refused, and the message names the row's id and the column

#### Scenario: No record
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
An erratum that fits SHALL be laid over a copy of the stored table before it is mapped; the stored table SHALL NOT change, and every statement that an erratum changed SHALL name it. `link` and `unlink` SHALL be applied where the relation they name is built.

#### Scenario: A replaced value
- **WHEN** a `replace` fits a record
- **THEN** the statement has the erratum's value, origin `curated`, the erratum's id, and the publisher's value beside it

#### Scenario: The publisher changed the record
- **WHEN** the guard no longer matches
- **THEN** the erratum is `stale`, is not used, and is reported

#### Scenario: Two records that are not one site
- **WHEN** an `unlink` names two records that the rule of name and distance would join
- **THEN** they are two sites, and the refused pair is kept with the erratum as its reason

### Requirement: Every use is published
Each use of an erratum on a record or a column SHALL be a row of the published table `erratum_use` that gives the erratum, the record, the column, the value served, the value used, the state, and the snapshots of the shadow and of the source. Errata that were not used SHALL be in it with their state.

#### Scenario: From a value to its source
- **WHEN** a reader takes a corrected value of a site
- **THEN** the published tables lead from it to the statement, the erratum, its reason and evidence, and the value the publisher served

#### Scenario: A stale erratum
- **WHEN** an erratum is `stale`
- **THEN** the statement has the publisher's value, and `erratum_use` has the erratum as `stale`

### Requirement: Only what an erratum touches is rebuilt
A change to the errata of one table SHALL NOT cause another table's statements to be produced again.

#### Scenario: One table's erratum changes
- **WHEN** an erratum for one of two mapped tables is changed and the layer is run
- **THEN** the statements of the other table are not produced again

### Requirement: Nothing is published half corrected
When a table has an erratum in the state `conflict`, that table's statements SHALL NOT be replaced. A source that has no shadow SHALL be mapped from the publisher's values. A shadow that cannot be read SHALL hold the tables of its own source and no other. Where a table is held, its last good statements SHALL stay and `run` SHALL say why.

#### Scenario: A conflict
- **WHEN** two errata on one cell conflict and the layer is run
- **THEN** that table's published statements stay as they were, the other tables are published, and the run names both errata

#### Scenario: No shadow
- **WHEN** a source has no shadow
- **THEN** its tables are mapped from the publisher's values

#### Scenario: A shadow that cannot be read
- **WHEN** the stored table of one source's shadow cannot be read
- **THEN** the statements of that source stay as they were, every other source is mapped, and the run names the shadow
