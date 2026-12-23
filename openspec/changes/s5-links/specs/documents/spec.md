# Spec Delta

## ADDED Requirements

### Requirement: Mentions then resolution
Coordinates, map sheets and place names SHALL be extracted once per chunk into mention facets, and linking them to sites and places SHALL be a separate producer that reads facets only.

#### Scenario: A new site appears
- **WHEN** a site is added near a previously extracted coordinate
- **THEN** only the resolution producer runs and a new `site_document` link appears

### Requirement: Evidence on every mention and link
Every mention and link row SHALL carry evidence naming the document and what it was read from: the character span, with the page, element and bbox when the text tier supplied them, or for a stated extent the publisher's field.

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
- **WHEN** the fixtures are run
- **THEN** the `place`, `mention_place` and `document_place` files carry `ODbL-1.0` and no other facet file does

### Requirement: Stated extents are kept as stated
An extent a publisher states for a record SHALL be a `document_extent` row with `origin` = source and the field it came from, and an inferred extent MUST NOT replace it.

#### Scenario: Search before text analysis
- **WHEN** a document has a stated extent and no text has been read
- **THEN** a search by area finds it and returns the extent and `stated_in`

#### Scenario: A site that only lies in the extent
- **WHEN** a site lies inside a report's stated extent and nothing else ties the report to it
- **THEN** no `site_document` link is made, and the extent is still searchable in `document_extent`

### Requirement: Links from what the publisher states
A report SHALL be linked to sites from its title and tenements before any text is read, each link naming its method, confidence and the publisher's fields it rests on. A name in a title SHALL NOT link on its own unless the title speaks of it as a mine. The stated extent SHALL decide which site of a name is meant and SHALL NOT link a site on its own.

#### Scenario: A name outside the stated extent
- **WHEN** a title names a site that lies outside the report's stated extent and the report is not filed under the site's tenement
- **THEN** no link is made from the name

#### Scenario: The publisher names the mine
- **WHEN** the publisher's record of a report names the site it is about
- **THEN** a link is made with method `stated`, and it ranks above every inferred link for that report and site

#### Scenario: The named mine is not found
- **WHEN** the publisher names a mine for a report and no one site is it
- **THEN** the link is kept with no `site_id` and no confidence, keeps what was written, and says why it is unresolved

### Requirement: Required relations are checked
A relation property SHALL declare its target and whether it is required, and a row whose required relation is missing or points to no published row SHALL be left out of the current files and counted.

#### Scenario: A site that is gone
- **WHEN** a link names a site id that the published sites no longer hold
- **THEN** the link is absent from the current files and the count of rows left out is shown by `status`
