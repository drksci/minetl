# Spec Delta

## ADDED Requirements

### Requirement: A run can stop before publishing
`run --no-publish` SHALL fetch what is due, store it and decode it, and SHALL build no facet. It MUST NOT read or change a published dataset, SHALL need no token, and SHALL say in its summary that nothing was published. The next ordinary run SHALL publish what waits, as if every run had been an ordinary one, and SHALL NOT fetch it again.

#### Scenario: Stored and not published
- **WHEN** a source is due and `run --no-publish` is started without a token
- **THEN** its bodies, snapshot and tables are in the store, no facet is built, and no dataset is asked for anything

#### Scenario: The next ordinary run
- **WHEN** an ordinary run follows
- **THEN** both datasets hold what they would hold after ordinary runs alone, and the source is not requested again

#### Scenario: A source that could not be published before
- **WHEN** the last publishing of a source failed and `run --no-publish` is started
- **THEN** `status` goes on saying that it failed

#### Scenario: A collection ordered by a facet
- **WHEN** a collection is ordered by a facet that has not been built
- **THEN** it waits, and is fetched by an ordinary run
