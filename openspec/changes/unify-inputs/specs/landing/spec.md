# Spec Delta

## ADDED Requirements

### Requirement: Every kind passes on what a publisher says of a column
Where a stored answer of a publisher gives a column a label, a description or coded values, the column of the decoded table SHALL carry them as served, whatever the protocol.

#### Scenario: A described column that is not of ArcGIS
- **WHEN** the stored answers of a source of another protocol describe a column
- **THEN** the decoded table carries the description, and no request is made for it

### Requirement: A file and where it is offered
Each content SHALL be one row of `blob`, and each place a publisher offers a file SHALL be one row of `blob_origin`, with the SHA-256 of its content once it has been fetched.

#### Scenario: One file under two listings
- **WHEN** two listings offer the same bytes and both have been fetched
- **THEN** there is one `blob` row and two `blob_origin` rows that name it

#### Scenario: A file not fetched
- **WHEN** a listing offers a file that has not been fetched
- **THEN** it has a `blob_origin` row with no SHA-256 and no `blob` row
