# Spec Delta

## Purpose

Defines every name, path, key, hash, enumeration and record of the rebuild in one pure module, with
conformance vectors that any implementation in any language must pass.

## ADDED Requirements

### Requirement: A publisher's column is never displaced
When a publisher has a column of a name a reader adds, the table SHALL keep the publisher's column under its own name
with its values, and SHALL write the reader's column as `minetl_<name>`, prefixed again while that name is taken. A
connector's row key SHALL be the name the reader's identity column really has.

#### Scenario: A property named like the feature id
- **WHEN** a feature has properties named `feature_id` and `geometry_wkb`
- **THEN** both are columns with the values served, and the feature's own id and geometry are `minetl_feature_id` and
  `minetl_geometry_wkb`
