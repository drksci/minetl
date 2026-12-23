# Spec Delta

## Purpose

Defines how errata take effect when source tables are read into the shared model, and how a reader finds out which
published values were corrected, from what, and why. It belongs to the mapping layer.

## ADDED Requirements

### Requirement: Errata take effect in the shared model
Errata SHALL be applied to what is read from a source's tables, before the mapping reads it, and nowhere else. `link` and `unlink` SHALL be applied where the relation they name is built.

#### Scenario: A corrected depth
- **WHEN** an erratum replaces a record's depth and the facets are built
- **THEN** the statement has the corrected depth, and the source's table has the publisher's

#### Scenario: Two records that are not one site
- **WHEN** an `unlink` of `same_as` names two records that the name and distance rule would join
- **THEN** they are two sites

### Requirement: Every use is published
Each use of an erratum on a record SHALL be a row of a published table that gives the erratum, the record, the column, the value served, the value used, the state, and the snapshots of the list and of the source. Errata that were not used SHALL be in it with their state.

#### Scenario: From a value to its source
- **WHEN** a reader takes a corrected value of a site
- **THEN** the published tables lead from it to the statement, the erratum, its reason and evidence, and the value the publisher served

#### Scenario: A stale erratum
- **WHEN** an erratum is `stale`
- **THEN** the facets have the publisher's value, and the table has the erratum as `stale`

### Requirement: A corrected value is not called the publisher's
A statement whose value came from an erratum SHALL name that erratum and SHALL NOT have the origin `source`.

#### Scenario: The origin of a correction
- **WHEN** a statement's value was replaced by an erratum
- **THEN** its origin is not `source` and it has the erratum's id

### Requirement: Only what an erratum touches is rebuilt
A change to the errata of one source SHALL NOT cause another source's statements to be produced again.

#### Scenario: One source's erratum changes
- **WHEN** an erratum for one of two mapped sources is changed and the facets are built
- **THEN** the statements of the other source are not produced again

### Requirement: Nothing is published half corrected
When a source has an erratum in the state `conflict` or `over_limit`, that source's facets SHALL NOT be replaced. When no good list of errata is stored, no facet that reads errata SHALL be replaced. In each case the last good facets SHALL stay and `run` SHALL say why.

#### Scenario: A conflict
- **WHEN** two errata of a source conflict and `run` is started
- **THEN** the source's published statements stay as they were, and the run names both errata

#### Scenario: No list
- **WHEN** no list of errata has been landed
- **THEN** no facet that reads errata is built, and the run says that the list is missing

#### Scenario: An empty list
- **WHEN** the list has its header and no rows
- **THEN** the facets are built from the publishers' values
