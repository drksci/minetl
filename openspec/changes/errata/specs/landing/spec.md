# Spec Delta

## ADDED Requirements

### Requirement: An entry may state the shape of its rows
A catalogue entry MAY name a JSON Schema that each row of its tables has to meet. A body with a row that does not SHALL be treated as one that cannot be read: it is stored as served and set aside, and the last readable body stays current. An entry that names none SHALL be decoded as before.

#### Scenario: A row that does not fit
- **WHEN** an entry names a schema and a new body has a row that breaks it
- **THEN** the source's tables are those of the last readable body, and the run names the column

#### Scenario: No schema
- **WHEN** this is built and an entry names no schema
- **THEN** its source is not fetched or decoded again because of it

### Requirement: A source may be asked on every run
An entry with the cadence `always` SHALL be due whenever `run` is started, subject to the wait that follows repeated failures.

#### Scenario: Unchanged since the last run
- **WHEN** `run` is started twice in a minute and the file has not changed
- **THEN** the second run asks once, receives no body and writes no snapshot
