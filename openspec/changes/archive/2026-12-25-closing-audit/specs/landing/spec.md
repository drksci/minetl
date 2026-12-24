# landing

## MODIFIED Requirements

### Requirement: A short answer of an ArcGIS server is asked for in halves
A page of an ArcGIS layer read by offset or by object id order that holds fewer rows than were asked for and does not say that there are more SHALL be asked for at half the size, down to `min_page_size`. The halves of a geometry window that lack a row SHALL be asked for on their own, down to one row. An answer that holds every row SHALL cost no further request, and the frozen pipeline SHALL send the requests it always did.

#### Scenario: An answer cut short in silence
- **WHEN** a server gives at most three rows an answer and does not say that there are more
- **THEN** every row arrives, each with its geometry

#### Scenario: A healthy layer
- **WHEN** every page and window holds the rows asked for
- **THEN** the requests are those sent before this requirement

### Requirement: The network links of a KML document are read
Where a KML document links to KML or KMZ files, one table SHALL hold the placemarks of all of them, and each row SHALL name its file. A linked file SHALL be stored as served and be a unit of its own: one that is gone or cannot be read costs itself only and is counted. Links to another host MUST be refused, and the depth and number of links SHALL be bounded.

#### Scenario: A document that only links
- **WHEN** a KML document holds no placemark and links to two files that hold three each
- **THEN** the table has six rows, each with the address of its file

#### Scenario: A link to another host
- **WHEN** a link names another host
- **THEN** the source fails as `changed_shape` and the message names the host

#### Scenario: A fetch killed halfway
- **WHEN** a fetch is killed, or reaches its time cap, with half of the files received
- **THEN** the next one asks only for the others

#### Scenario: Files that cannot be read
- **WHEN** one linked file is cut short, damaged, locked with a password or in an encoding that cannot be read
- **THEN** the rows of the other files are stored, and that file is counted as failed and asked for by a later run

### Requirement: Where the paging of a WFS ends
A page that holds the features of the page before it SHALL be a changed shape, and the service SHALL NOT be asked for another. An entry MAY say `is_paged: false` for a service that gives every feature in one answer: it SHALL be asked once, and an answer that holds fewer features than matched, or as many as asked for and no total, SHALL be a changed shape. An answer with no body SHALL end the paging only after a page with fewer features than the first, and while no total says that more are owed.

#### Scenario: A service that ignores where a page starts
- **WHEN** the second page holds the same features as the first and only its time differs
- **THEN** the fetch ends as a changed shape after two requests, and the reason names `is_paged`

#### Scenario: An entry that says so
- **WHEN** the entry says `is_paged: false`
- **THEN** one page is asked for and the table holds its features

#### Scenario: No body past the last feature
- **WHEN** the first page holds 1,000 features, a later one 184, and the next answer has no body
- **THEN** the fetch ends and the table holds the features of the pages

#### Scenario: No body after a full page
- **WHEN** an answer has no body and the page before it was as long as the first
- **THEN** the fetch fails and the last good snapshot stays

## ADDED Requirements

### Requirement: A list of object ids that comes short fails
A layer read by lists of object ids, which is a study area or a server that cannot page, SHALL NOT be asked for in halves. An answer that lacks a row of its list SHALL fail the fetch, and the last table SHALL stay.

#### Scenario: A list cut short
- **WHEN** a server gives 3 rows for a list of 21 object ids
- **THEN** the fetch fails and nothing of it is stored as the table

### Requirement: One answer cut at a smaller size is refused
Where an entry says `is_paged: false` and its request is sent again for fewer features, the answer SHALL be compared with the number that request asked for.

#### Scenario: A service that times out at the full size
- **WHEN** the request for 4 features times out, and the one for 2 is answered with 2 and no total
- **THEN** the fetch ends as a changed shape and nothing is stored

### Requirement: What a count cannot show
A table of a WFS or an OGC API in which a publisher's own id comes twice SHALL be refused. Where such a service gives its records no id, a record sent twice SHALL be counted twice: it can stand for one that was left out, and the fetch SHALL be whole.

#### Scenario: A repeated record
- **WHEN** a WFS counts 5 features, and its pages hold 5 of which one came twice
- **THEN** the table is refused when the features have ids, and is stored when they have none
