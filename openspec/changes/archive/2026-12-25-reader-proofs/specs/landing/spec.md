# landing

## ADDED Requirements

### Requirement: Pinned copies are stored whole
A layer read from pinned copies SHALL be stored with its description beside its rows, as a layer read from its server is, so that its table can be built again from the store alone.

#### Scenario: The staging folder is lost
- **WHEN** the stored bodies of a pinned layer are decoded and the staging store is empty
- **THEN** the table is the same as when it was fetched
