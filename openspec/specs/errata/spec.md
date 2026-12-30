# errata Specification

## Purpose

Defines the public list of corrections minetl makes to publishers' data: what an entry of it says, how the list is
checked, and how a writer sees what would become of it before anything is built from it. No table is built from the
list yet (`unify-layer` applies errata when a table is mapped): an erratum that is "used" here is one whose state is `applied`.

## Requirements

### Requirement: A correction is our statement
Errata SHALL be kept in one list, apart from every source's stored bytes and tables, and SHALL point to what they correct. No erratum SHALL change a stored body, a snapshot or a table of the source it is about.

#### Scenario: The source stays as served
- **WHEN** an erratum for a source is added and `run` is started
- **THEN** every stored body and table of that source is byte for byte the same

### Requirement: One shape for every correction
An erratum SHALL state its id, the source and table, the operation, a reason, evidence, its author and its date, and a guard: a column of the record and the publisher's value of it when the erratum was written. It SHALL name one record by a publisher's column and value. The operation SHALL be one of `replace`, `clear`, `exclude`, `link`, `unlink` and `note`.

#### Scenario: An unknown operation
- **WHEN** a row has an operation that is not in the enumeration
- **THEN** the list is refused, and the message names the row's id and the column

#### Scenario: No record
- **WHEN** a row names no key
- **THEN** the list is refused, and the message names the row's id

#### Scenario: No guard
- **WHEN** an `exclude` names a record and no column to compare
- **THEN** the list is refused, and the message names the row's id

### Requirement: A correction needs no release
A change to the list SHALL be picked up by the next `run`, with no change to code or catalogue.

#### Scenario: Two corrections in a day
- **WHEN** the list is changed an hour after a run that read it, and `run` is started
- **THEN** the new list is landed

### Requirement: The list is taken whole or not at all
A list that cannot be decoded, that has any row that breaks its schema, or that has a repeated id SHALL NOT come into use. The last good list SHALL stay in use, and `run` and `status` SHALL say why the newer one was refused and SHALL exit as for a thing that needs a person, from the first time. An id SHALL be printable and without spaces, and a reason and an author SHALL be more than blanks.

#### Scenario: A file that is not a list
- **WHEN** the new list is not UTF-8 text, or has a row with too few cells
- **THEN** the last good list stays in use, and `run` and `status` say so with the reason and exit 1

#### Scenario: One bad row
- **WHEN** a list of ten errata is landed and one has no reason
- **THEN** the errata in use are those of the list before it, and none of the ten new rows is used

#### Scenario: The list cannot be reached
- **WHEN** the dataset does not answer
- **THEN** the last good list stays in use and `status` shows the source as failing

### Requirement: An erratum applies only to what it was written against
The guard SHALL be compared with the publisher's value as decoded, and never with a value another erratum gave. An erratum whose key finds no record, or more than one, SHALL be `unmatched` and SHALL NOT be used. One whose guard does not fit SHALL be `stale`, or `adopted` when the publisher's value is now the corrected one, and SHALL NOT be used.

#### Scenario: The publisher changes the value
- **WHEN** a guard says `2015` and the publisher now serves `205`
- **THEN** the erratum is `stale`

#### Scenario: A key that is not unique
- **WHEN** an erratum's key finds two records
- **THEN** it is `unmatched`, and neither record is corrected

#### Scenario: The publisher makes the correction
- **WHEN** an erratum replaces `2015` with `20.15` and the publisher now serves `20.15`
- **THEN** the erratum is `adopted`

### Requirement: Every erratum has a state
A guard, a key and a value SHALL be compared in the column's own type. An erratum that cannot be compared SHALL be `unmatched` with a reason, and SHALL NOT end the command or keep another from its state.

#### Scenario: A date against a time
- **WHEN** a guard says `2099-01-01` and the column holds midnight of that day, in UTC
- **THEN** the guard fits

#### Scenario: A table that cannot be read
- **WHEN** the table one erratum names cannot be read
- **THEN** that erratum is `unmatched` with a reason, and every other has its own state

### Requirement: Conflicts do not depend on order
For one column of one record at most one erratum SHALL be used. Two SHALL both be `conflict`, and neither SHALL be used. A `link` or `unlink` names a pair and not a cell: for one relation of one record and one `value`, at most one SHALL be used. An `exclude` SHALL conflict with any other erratum on its record but a `note`. The order of rows in the list SHALL have no effect.

#### Scenario: A note beside a correction
- **WHEN** a record has a `replace` and a `note` on the same column
- **THEN** the `replace` is used

#### Scenario: Two documents that are not about one site
- **WHEN** two `unlink`s name the same record and relation and different values
- **THEN** neither is a `conflict`

#### Scenario: Two for one cell
- **WHEN** two errata name the same record and column and both guards fit
- **THEN** both are `conflict`, whichever comes first in the list

### Requirement: A dry run
The command `errata` SHALL say, for the list in use or for a file given to it, the state of each erratum and how many records its key finds. It SHALL write nothing and SHALL print no publisher's value. It SHALL exit 1 when an erratum is neither `applied` nor `recorded`.

#### Scenario: Before committing
- **WHEN** `errata --file <path>` is run on a changed list
- **THEN** each erratum's id, state and number of records found is printed, and the store is the same as before

### Requirement: Errata are reported
`run` and `status` SHALL count the errata of the list in use by state, SHALL name each that is neither `applied` nor `recorded`, and SHALL then say by their exit code that something needs a person.

#### Scenario: A stale erratum
- **WHEN** an erratum in use is `stale` and `run` or `status` is started
- **THEN** its id and state are printed, and the command exits 1

### Requirement: Withdrawal
An erratum SHALL be withdrawn by removing its row, and SHALL then have no effect from the next run that lands the list. A list that is much smaller than the one before it is held as any source is: `status` SHALL show the hold and the command that releases it. The landed snapshots SHALL keep the list as it was.

#### Scenario: A row is removed
- **WHEN** a row is removed from the list and `run` is started
- **THEN** the erratum is not in use, and the earlier snapshot still holds it

#### Scenario: The list becomes much smaller
- **WHEN** a long row is removed and the new list is less than half the size of the last
- **THEN** the last list stays in use, and `status` names the hold and `run --accept xx_minetl_errata`
