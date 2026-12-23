# Spec Delta

## Purpose

Defines every name, path, key, hash, enumeration and record of the rebuild in one pure module, with
conformance vectors that any implementation in any language must pass.

## ADDED Requirements

### Requirement: A value with a meaning has one name
In `contracts`, `store`, `landing`, `producers`, `engine`, `runner` and `harness`, a value that an enumeration or one-word constant declares SHALL NOT be compared, matched or passed by keyword as a bare string, and `runner` MUST NOT name a connector kind. A string that is right as it stands SHALL be listed in the test with its reason. Column names, facet names and option keys are not covered.

#### Scenario: A bare string is planted
- **WHEN** a module of these packages compares, matches or passes by keyword a declared value as a string
- **THEN** the fast test fails and names the place

#### Scenario: A listed string is no longer needed
- **WHEN** a string listed with its reason is no longer in the code
- **THEN** the fast test fails and names it
