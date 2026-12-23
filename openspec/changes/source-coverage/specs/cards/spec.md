# Spec Delta

## Purpose

Defines how sources, facets and properties are described once in the catalogue, published as tables, and
rendered into cards, so that documentation cannot drift from the data.

## MODIFIED Requirements

### Requirement: Connector kinds are described as data
The facets SHALL include the table `catalog_connector` with one row for each registered connector kind: `kind`, `summary`, `storage_modes`, `has_contract_test` and `options_schema`, the JSON Schema of the kind's `Options` model with a description of every option. It SHALL be generated from the connector registry.

#### Scenario: A new kind documents itself
- **WHEN** a connector kind is registered with an `Options` model and a first docstring line
- **THEN** `catalog_connector` and `docs.json` gain its row with no other edit

#### Scenario: No column says the same of every kind
- **WHEN** every registered kind gives rows, the raster kinds and collections included
- **THEN** the table has no column saying whether a kind is filled
