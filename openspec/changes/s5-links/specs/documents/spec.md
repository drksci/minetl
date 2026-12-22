# Spec Delta

## ADDED Requirements

### Requirement: Mentions then resolution
Coordinates, map sheets and place names SHALL be extracted once per chunk into mention facets, and linking them to sites and places SHALL be a separate producer that reads facets only.

#### Scenario: A new site appears
- **WHEN** a site is added near a previously extracted coordinate
- **THEN** only the resolution producer runs and a new `document_site` link appears

### Requirement: Evidence on every mention and link
Every mention and link row SHALL carry evidence naming the document and character span from which it was read, and the page, element and bbox when the text tier supplied them.

#### Scenario: A coordinate mention
- **WHEN** a coordinate is read from a chunk
- **THEN** its row gives the span, and the page when the chunk has one, and the text at that span is the coordinate as written

### Requirement: Coordinates keep what was written
A coordinate mention SHALL record the reference system as written, and MUST NOT be converted when the datum is not stated.

#### Scenario: A grid reference with no datum
- **WHEN** an easting and northing are read with no datum named in the document
- **THEN** the mention records the datum as not stated and any link made from it has lower confidence than one with a stated datum

### Requirement: Licence of derived place data stays contained
Rows derived from OpenStreetMap SHALL be written only to facet files stamped with its licence, and no other facet file SHALL carry that licence.

#### Scenario: Stamping
- **WHEN** the pinned reports are run
- **THEN** the `place`, `mention_place` and `document_place` files carry `ODbL-1.0` and no other facet file does
