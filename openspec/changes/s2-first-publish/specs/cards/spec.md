# Spec Delta

## Purpose

Defines how sources, facets and properties are described once in the catalogue, published as tables, and
rendered into cards, so that documentation cannot drift from the data.

## ADDED Requirements

### Requirement: One authored definition
Descriptive text for sources, facets and properties SHALL be authored only in the catalogue, and a property SHALL be defined once and referenced by every facet that has it.

#### Scenario: A published facet without a description
- **WHEN** the catalogue is loaded and the published facet `site` has no summary
- **THEN** loading fails and the error names the facet

#### Scenario: A source without a licence
- **WHEN** a published source has no licence
- **THEN** loading fails and the error names the source

### Requirement: Metadata is data
The catalogue SHALL be available as the tables `catalog_source`, `catalog_resource`, `catalog_facet`, `catalog_property` and `catalog_mapping`, and measured statistics as `catalog_stat`; authored and measured values MUST NOT share a column.

#### Scenario: Statistics come from the data
- **WHEN** a facet's row count changes and cards are rendered again
- **THEN** the card shows the new count with no catalogue edit

### Requirement: Cards are rendered, never written
Source and facet cards SHALL be rendered from the catalogue tables and statistics only, with properties shown as rows of the facet card's property table.

#### Scenario: Rendering the first cards
- **WHEN** the `au_qld_minocc` pin is run
- **THEN** a source card for `au_qld_minocc` and a facet card for `site` are written, each with licence, row count, fill rate per property and a runnable DuckDB query

### Requirement: Naming rules are enforced
The catalogue loader SHALL reject a source, facet or property whose name breaks the mechanical rules of NAMING.md section 1.

#### Scenario: A camel-case property
- **WHEN** a facet declares a property named `siteName`
- **THEN** loading fails and the error names the property and the rule
