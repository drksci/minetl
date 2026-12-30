# Spec Delta

## ADDED Requirements

### Requirement: The lookups and their tables have one name each
The kinds of lookup, the columns of `clue` and of `vector`, and the reason for a link that only a similarity found SHALL each be a name in `minetl.contracts`, covered by a conformance vector. No code SHALL compare or write one as a bare string.

#### Scenario: A lookup is renamed
- **WHEN** a kind of lookup is renamed in `contracts`
- **THEN** the type checker names every place that used it, and the conformance vector of its name fails until it is updated

#### Scenario: A row of `clue`
- **WHEN** a row of `clue` is written
- **THEN** its `id` is the statement's id and the lookup, and its other columns are those that `contracts` lists
