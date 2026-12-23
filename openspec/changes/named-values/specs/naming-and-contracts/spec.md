# Spec Delta

## Purpose

Defines every name, path, key, hash, enumeration and record of the rebuild in one pure module, with
conformance vectors that any implementation in any language must pass.

## ADDED Requirements

### Requirement: A value with a meaning has one name
In the rebuild's packages, a value that an enumeration or constant declares SHALL be compared, matched and passed by its name and never as a bare string, and `runner` MUST NOT tell connector kinds apart by name. A string that is right as it stands SHALL be listed in the test with its reason.

#### Scenario: A bare string is planted
- **WHEN** a module of these packages compares, matches or passes by keyword a string literal that a declared enumeration or constant holds
- **THEN** the fast test fails and names the place

#### Scenario: A listed string is no longer needed
- **WHEN** a string listed with its reason is no longer in the code
- **THEN** the fast test fails and names it

#### Scenario: A value is given its name
- **WHEN** a bare string is replaced by the name of the same value
- **THEN** every published file has the same bytes as before
