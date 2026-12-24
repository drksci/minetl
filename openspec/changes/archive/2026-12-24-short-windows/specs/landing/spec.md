# landing

## ADDED Requirements

### Requirement: A short answer of an ArcGIS server is asked for in halves
A page of an ArcGIS layer that holds fewer rows than were asked for and does not say that there are more SHALL be asked for at half the size, down to `min_page_size`. The halves of a geometry window that lack a row SHALL be asked for on their own, down to one row. An answer that holds every row SHALL cost no further request. The frozen pipeline SHALL send the requests it always did.

#### Scenario: An answer cut short in silence
- **WHEN** a server gives at most three rows an answer and does not say that there are more
- **THEN** every row arrives, each with its geometry

#### Scenario: A healthy layer
- **WHEN** every page and window holds the rows asked for
- **THEN** the requests are those sent before this requirement

### Requirement: Rows that never come are named
A fetch of an ArcGIS layer that ends short of the count SHALL fail as any short fetch, and its message SHALL name the first object ids that did not come and how many more there are. ArcGIS rows SHALL be counted by object id: one that came twice counts once.

#### Scenario: One row is missing
- **WHEN** 20 of 21 rows arrive and the row with object id 5 does not come at any size
- **THEN** the fetch fails, the message names 5, and the last table stays

### Requirement: Geometry a server leaves out is counted
For an entry that says its server gives some rows no geometry (`gappy`), each such row SHALL be kept with a null geometry, and `status` and `catalog_source` SHALL say how many of the stored rows have none.

#### Scenario: Three rows without geometry
- **WHEN** 3 of 21 rows come without geometry when each is asked for alone
- **THEN** the table has 21 rows, and `status` and `catalog_source` say that 3 of the 21 have no geometry
