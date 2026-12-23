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
- **WHEN** a declared producer fails
- **THEN** the producers that read it are not built, every other producer is built and published, and the failure is in `status`
