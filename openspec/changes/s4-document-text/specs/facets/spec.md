# Spec Delta

## ADDED Requirements

### Requirement: Producers join the cycle by declaration
A producer SHALL be added to `run` by declaring it once, with the producers it reads, and `run` SHALL then build, publish and describe its facets with no other change to the runner.

#### Scenario: A new producer
- **WHEN** a producer is declared and `run` is started
- **THEN** its facets are built after those it reads, published in the facets commit and given a card

#### Scenario: Nothing changed
- **WHEN** `run` is started again and no file a declared producer reads has changed
- **THEN** that producer is not called

#### Scenario: One producer fails
- **WHEN** a declared producer fails and builds nothing
- **THEN** the producers that read it are not built, every other producer is built and published, and the failure is in `status`

#### Scenario: Many parts
- **WHEN** a declared producer has a step for each of many parts
- **THEN** the engine loads, computes and writes one step before it loads the next, and no producer's module holds a lock of its own

#### Scenario: One partition fails
- **WHEN** a declared producer fails for some of its partitions or parts and builds the others
- **THEN** each failed one keeps its last published file, the producers that read it are built from what is published, and the failure is in `status`
