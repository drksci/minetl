# Spec Delta

## ADDED Requirements

### Requirement: Every row of a source table has a stable hash
Every table decoded from a source SHALL have, as its last column, `minetl_row_hash`: `row_hash` of the row's filled cells, the publisher's columns and the reader's, under their names. It MUST NOT depend on an empty cell, on the other rows, on their order or on when the row was fetched. The table's content hash SHALL be computable from this column and the other columns' names and types.

#### Scenario: An empty column appears
- **WHEN** a publisher adds a column in which only one row has a value
- **THEN** that row's hash changes and every other row's stays

#### Scenario: A shape that cannot be read
- **WHEN** one row of a new fetch gets a `geometry_error`, and no row had one before
- **THEN** the hashes of the other rows stay

### Requirement: What minetl adds to a source table stands apart
A publisher's column SHALL keep its name, place, type and values when the row hash is added. A table in which the publisher has a column named `minetl_row_hash` SHALL be refused. Each column that a reader adds SHALL be marked `minetl.added` in the metadata of its field, by the reader that adds it.

#### Scenario: A publisher's column with a name of ours
- **WHEN** a publisher serves a column named `feature_id`
- **THEN** it is not marked as added, the card shows it as the publisher's, and it can be the key

#### Scenario: The publisher's columns alone
- **WHEN** a source table is read without `minetl_row_hash`
- **THEN** its columns and rows are those the connector read, in the same order
