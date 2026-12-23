# Spec Delta

## ADDED Requirements

### Requirement: The network links of a KML document are read
When a KML document links to other KML or KMZ files of the same host, the source's tables SHALL hold the records of the linked files. Each linked file SHALL be stored as served and asked for once.

#### Scenario: A document that only links
- **WHEN** a KML document holds no placemark and links to two files that hold three each
- **THEN** the table has six rows

#### Scenario: A link to another host
- **WHEN** a link names another host
- **THEN** the source fails as `changed_shape` and the message names the host
