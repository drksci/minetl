# Spec Delta

## Purpose

Defines how the tables the app reads are built by the rebuild, so that the old pipeline can be switched off.

## ADDED Requirements

### Requirement: An app table is a declared producer
Each table the app reads SHALL be built by a producer declared in the registry, which calls the existing rule unchanged over the published tables in the shape the rule reads, and `run` SHALL build, publish and describe it with no change to the runner.

#### Scenario: The first table
- **WHEN** `site_neighbours` is declared and `run` is started
- **THEN** it is built after the sites, published in the facets commit and given a card, and `run.py` and `publish_facets.py` are unchanged

#### Scenario: Nothing changed
- **WHEN** `run` is started again and nothing the producer reads has changed
- **THEN** the producer is not called

### Requirement: Proven equal before the app reads it
A table built by the rebuild SHALL be compared with the same table of the frozen edition, and the app's reader SHALL NOT be pointed at it until every difference is zero or written down as intended.

#### Scenario: The comparison
- **WHEN** the slow test compares `site_neighbours` with edition 2026-12-22.13
- **THEN** it reports zero differences by key on every old column, or names each column that differs
