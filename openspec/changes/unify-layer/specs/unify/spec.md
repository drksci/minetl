# Spec Delta

## ADDED Requirements

### Requirement: One vocabulary
The kinds, properties, relations and terms of the unify layer SHALL be stated in one file, and every column name, type, unit, range and enumeration the layer uses SHALL be generated from it.

#### Scenario: A property is added
- **WHEN** a property is added to the vocabulary file
- **THEN** its column, its check and its card entry exist after the next build, with no other file edited

#### Scenario: The vocabulary of a commit
- **WHEN** a consumer pins a published commit
- **THEN** that commit holds the vocabulary it was built with, as a file and as tables

### Requirement: Every column has a mapping row
For every column of every stored table of a mapped source there SHALL be a mapping row that gives it a meaning, sets it aside with a reason, or says that it is not understood.

#### Scenario: A column nobody mapped
- **WHEN** a table gains a column and no row names it
- **THEN** a row says it is not understood, the coverage of the source counts it, and no value of it is published as a statement

#### Scenario: An unknown key
- **WHEN** a mapping file has a key the loader does not read
- **THEN** loading fails and names the file and the key

### Requirement: A statement leads back
Every statement SHALL name its record, its property, the mapping row or question that made it, its origin, its confidence, and the publisher's own text or the file, page and place it was read from.

#### Scenario: From a shown value to the source
- **WHEN** a reader takes a value of a site's row
- **THEN** `cell` names one statement, and that statement names the source table, key and column, or the file and page

#### Scenario: A unit is converted
- **WHEN** a column in feet is mapped to a property in metres
- **THEN** the statement holds the value in metres and the publisher's number as it was served

### Requirement: Proposals are tried before they are used
A mapping row or term proposed by a rule or a model SHALL be used only when a trial build with it passes the stated checks, and SHALL only add.

#### Scenario: A proposal that would change a shown value
- **WHEN** a proposed row would change shown values beyond the stated bound
- **THEN** it is not used, and the column is listed as not understood with the reason

#### Scenario: A rebuild with no model
- **WHEN** the layer is rebuilt with no network
- **THEN** every row accepted before is used again from its recorded answer, and nothing is asked

#### Scenario: A judgement term
- **WHEN** a model proposes a term marked as a judgement of access or safety
- **THEN** the row is refused

#### Scenario: A correction
- **WHEN** an erratum names a column whose row was proposed
- **THEN** the erratum's meaning is used on the next run, with no release

### Requirement: One record a thing, by stated rules
Records SHALL be joined into things by declared rules applied in a total order; every pair considered SHALL be kept with its method, confidence, evidence and whether it was used.

#### Scenario: The order of work
- **WHEN** the same pairs are joined in two different orders
- **THEN** the members of every thing are the same

#### Scenario: Two records of one publisher
- **WHEN** place and name would join two records of one key space
- **THEN** they are not joined, and the pair is kept with the reason

#### Scenario: An id after a merge
- **WHEN** two sites become one
- **THEN** `member` leads from every record of both to the one site, and no table of old ids exists

### Requirement: One order chooses
The value shown for a property SHALL be chosen from all statements by one order generated from the vocabulary; statements not chosen SHALL be kept.

#### Scenario: Two depths
- **WHEN** two sources state different depths for a site and the property takes the largest
- **THEN** the larger is shown, and `cell` counts two statements and two values

#### Scenario: A gap
- **WHEN** a property has no statement
- **THEN** its `_missing` column holds one reason of the enumeration

### Requirement: Documents are in the same tables
A document SHALL be a thing mapped from its publisher's record; a file SHALL be named by its SHA-256; what is read from a file SHALL be a statement or a link with the file, page and place.

#### Scenario: One file in two reports
- **WHEN** two documents hold the same bytes
- **THEN** the file's pieces exist once

#### Scenario: A depth read from a page
- **WHEN** a depth is read from page 12 of a report about a site that a register also describes
- **THEN** both are statements of the site, and the order chooses between them

### Requirement: Reading never starts work
Nothing that reads the published tables SHALL be able to start a fill; work SHALL be the difference between what the rules want and what is published, worked out on every run.

#### Scenario: A killed run
- **WHEN** a run is killed while filling
- **THEN** the next run does what is left, and nothing is done twice for the same inputs

#### Scenario: A limit
- **WHEN** a rule's limit is reached
- **THEN** the remaining cells stay `pending`, and the run row says how many

### Requirement: A run publishes whole or not at all
A run of the layer SHALL publish its changed files in one commit, and work whose inputs have not changed SHALL not be done again.

#### Scenario: Nothing changed
- **WHEN** the layer is run twice on the same stored tables and catalogue
- **THEN** the second run maps no table, chooses no area and makes no commit

#### Scenario: One table fails
- **WHEN** one table's mapping fails
- **THEN** its last statements stay, the other tables are published, and the run row names the table

### Requirement: No judgement of access or safety
Nothing the layer writes in its own words SHALL say or imply that a mine is open, safe or accessible.

#### Scenario: A status on a card
- **WHEN** a card shows a status
- **THEN** it is the vocabulary's term for the publisher's word, and no sentence about access is generated
