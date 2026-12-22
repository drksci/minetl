# Spec Delta

## Purpose

Defines how facets are produced from landed data by memoised producers and written as sorted Parquet,
such that unchanged inputs cost nothing and removed inputs disappear.

## ADDED Requirements

### Requirement: Producers are plain functions
A producer SHALL be a registered pure function with an id and an integer version that maps one input to rows of the facets it declares, and MUST NOT import the engine or perform network I/O.

#### Scenario: A producer imports the engine
- **WHEN** a module under `minetl.producers` imports `cocoindex`
- **THEN** the architecture test fails

### Requirement: No work for unchanged inputs
A run over inputs, catalogue and producer versions that are all unchanged SHALL call no producer.

#### Scenario: Second run of the pin
- **WHEN** `minetl run --pin tests/pins/au_qld_minocc` is run twice
- **THEN** the second run reports zero producer calls

### Requirement: Content is kept
When a unit leaves the current snapshot or a producer version is superseded, the affected rows SHALL leave the current files and SHALL be appended to the partition's history file with row status `withdrawn` or `superseded`. Content MUST NOT be deleted except by an explicit withdrawal.

#### Scenario: A unit is withdrawn
- **WHEN** one unit is removed from the snapshot and the pipeline runs
- **THEN** no current row has that `unit_id`, and the history file holds those rows with row status `withdrawn`

### Requirement: Reuse from published rows
Before running a producer that is not free, the system SHALL look for published rows with the same producer, producer version and input hash, and SHALL reuse them instead of computing.

#### Scenario: Engine state is lost
- **WHEN** the engine state directory is deleted and the pipeline runs over unchanged inputs
- **THEN** no producer marked `cpu` or `paid` is called and the output is unchanged

### Requirement: Base facets follow the ontology
A base facet SHALL have the columns of its kind in `catalog/model`, plus the common columns of NAMING.md section 4, and SHALL equal the current pipeline's output on shared columns for the same input rows.

#### Scenario: Side-by-side comparison
- **WHEN** the same pinned bodies are run through the current pipeline and the rebuild
- **THEN** the `site` rows are equal by id on every shared column

### Requirement: Deterministic compaction
Compaction SHALL write each facet partition sorted by fine H3 then id, with a bbox column and the licence and source in file metadata, as a function of the staging file set only.

#### Scenario: Reading file metadata
- **WHEN** the compacted `site` file for `au_qld_minocc` is opened
- **THEN** its metadata gives the source's licence and its rows are in sorted order
