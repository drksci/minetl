# Spec Delta

## ADDED Requirements

### Requirement: The network links of a KML document are read
Where a KML document links to KML or KMZ files, one table SHALL hold the placemarks of all of them, and each row SHALL name its file. A linked file SHALL be stored as served and be a unit of its own: one that is gone or broken costs itself only and is counted. Links to another host MUST be refused, and the depth and number of links SHALL be bounded.

#### Scenario: A document that only links
- **WHEN** a KML document holds no placemark and links to two files that hold three each
- **THEN** the table has six rows, each with the address of its file

#### Scenario: A link to another host
- **WHEN** a link names another host
- **THEN** the source fails as `changed_shape` and the message names the host

#### Scenario: A fetch killed halfway
- **WHEN** a fetch is killed, or reaches its time cap, with half of the files received
- **THEN** the next one asks only for the others

### Requirement: A file of a collection is asked for again with its validator
Where a kind keeps the server's validators, a file of a collection that is due again SHALL be asked for with the ETag it was last served with, and a 304 SHALL stand for the stored body. A file that is unchanged MUST NOT repeat its rows in the table.

#### Scenario: One file of four has changed
- **WHEN** four files are due again and the server answers 304 for three
- **THEN** one body is received, and only its rows are added

#### Scenario: A server without validators
- **WHEN** the server gives no ETag and the files are unchanged
- **THEN** each is received again and no row is added
