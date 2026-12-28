# Spec Delta

## ADDED Requirements

### Requirement: One layout for every card
Every card of a source, facet or catalogue table, in either dataset, SHALL have the same parts in the same order: front matter in the names of Hugging Face's dataset card specification, title, id, the safety warning, `At a glance`, `Columns`, what its layer adds, `Reading it`, `Citation`. A card MAY leave out a part that it has nothing to say in, and MUST NOT move one.

#### Scenario: Cards of both datasets
- **WHEN** a run publishes a source and the facets made from it
- **THEN** every card opens with `At a glance`, ends with `Citation`, and names its layer

#### Scenario: A table of the catalogue
- **WHEN** `catalog_source` is published
- **THEN** it has a card with its columns, as any facet has

### Requirement: Each published source has a card beside its data
The source dataset SHALL hold `cards/sources/<source>.md` for each source it has a snapshot of, with publisher, licence, attribution, last fetch, state, and for each table its rows and every column, the publisher's and those that reading adds, with its type and the share of rows that hold a value. These SHALL be measured from the published files' footers, and a share that they do not give MUST be shown as not measured.

#### Scenario: A table in two parts
- **WHEN** a column is empty in one part of a table and half full in the other, of equal length
- **THEN** its share on the card is 25%

#### Scenario: Almost every row
- **WHEN** 998 of 999 rows hold a value
- **THEN** the share is shown as `>99%`, and 100% is shown only when every row does

#### Scenario: An entry that left the catalogue
- **WHEN** a published source is no longer in the catalogue
- **THEN** its card stays, and none says that the publisher's terms rule anything out

#### Scenario: Other tables here
- **WHEN** the tables of a source in the store are not those the dataset holds
- **THEN** its card stays as it is until they are published

#### Scenario: Only the record is published
- **WHEN** a publisher's terms rule out redistribution
- **THEN** the source's card says so and describes no table

#### Scenario: From the shared tables to the source
- **WHEN** the facets dataset has a card of a catalogue entry
- **THEN** it links to that source's card in the source dataset only when that card is already there

#### Scenario: Nothing changed
- **WHEN** a run finds nothing new
- **THEN** no card is sent

#### Scenario: A source that this machine lacks
- **WHEN** the dataset holds a source that the store does not
- **THEN** its card stays as it is

### Requirement: Every published table can be loaded by name
The source dataset's `README.md` SHALL name every published table as `<source>.<resource>`, with no limit of our own.

#### Scenario: More tables than a page shows
- **WHEN** 60 tables are published
- **THEN** 60 are named
