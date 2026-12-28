# Spec Delta

## ADDED Requirements

### Requirement: A source's card says how to read each table
For each table the card of a source SHALL show its CRS, its key column and whether that is stated or found, and beside each column the publisher's own label where there is one. What is not known SHALL be said to be not known. The columns that minetl adds SHALL be shown apart from the publisher's.

#### Scenario: A table with a found key
- **WHEN** the card of a source is made whose table has the key `SITE_CODE`, found
- **THEN** the card names it and says that minetl found it distinct and the publisher does not state it

#### Scenario: No CRS is known
- **WHEN** a table has geometry and no known CRS
- **THEN** the card says that its CRS is not known
