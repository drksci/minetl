# Spec Delta

## ADDED Requirements

### Requirement: A table says its coordinate system
A table file with a geometry column SHALL name the CRS of its geometry in its metadata as `minetl.crs`, and carry the GeoParquet entry `geo` that says the same. The CRS is the one the publisher's answer states, else the catalogue entry's, else the one the protocol fixes. GeoJSON of which no page states one is in WGS 84. Where none is known, or each row states its own, `minetl.crs` SHALL be absent and `geo` SHALL say that the CRS is unknown. Geometry SHALL be ISO WKB.

#### Scenario: A reader that knows GeoParquet
- **WHEN** DuckDB reads a table of a source in EPSG:4283
- **THEN** the geometry column has the type GEOMETRY with that CRS

#### Scenario: The answer is in another CRS
- **WHEN** an ArcGIS or WFS page states another CRS than the catalogue entry
- **THEN** the source fails as `changed_shape`, the message names both, and its last table stays

#### Scenario: GeoJSON that states no CRS
- **WHEN** a WFS serves GeoJSON without a `crs`, and the catalogue entry names a projected one
- **THEN** the source fails as `changed_shape`

#### Scenario: Shapes with a height
- **WHEN** a publisher serves points with a height
- **THEN** the geometry has the same coordinates, as ISO WKB

### Requirement: A table's shapes can lie in the CRS it says
A table SHALL be refused as `changed_shape` when not one of its shapes can lie in its CRS: every coordinate of a projected CRS is a number of degrees, or none of a geographic one is. A shape at 0, 0 tells nothing, and one shape that can lie there is enough.

#### Scenario: Degrees under an entry in metres
- **WHEN** a layer that states no CRS serves only longitudes and latitudes, and its entry names EPSG:28355
- **THEN** the source fails, and its last table stays

### Requirement: A table names its key and how it is known
Every table file SHALL say in `minetl.key_from` one of `stated`, `found` and `none`. Unless it is `none`, `minetl.key_column` SHALL name one column that has a value on every row and repeats none. `stated` means that the service or its protocol guarantees it. An id that a server makes up at each request MUST NOT be called stated.

#### Scenario: A service with an object id
- **WHEN** an ArcGIS layer is decoded
- **THEN** its table names the object id field, `stated`

#### Scenario: A stated key that repeats
- **WHEN** two rows have the same object id
- **THEN** the table does not name that column as its key

### Requirement: A key that nobody states is looked for
Where no key is stated, a table of 20 rows or more in one file SHALL name as `found` the first of the publisher's columns, of text or whole numbers, that is filled and distinct on every row. A text column MUST NOT be named when a value has a space or more than 64 characters, when all are numbers and one has a decimal part, or when all are dates. A key that no longer qualifies MUST NOT stop the source.

#### Scenario: A register served as a file
- **WHEN** a CSV of 50 rows has a column `SITE_CODE` that is filled and distinct on every row, and none before it is
- **THEN** its table names `SITE_CODE`, `found`

#### Scenario: A measure, a date or a name
- **WHEN** the only columns distinct on every row hold decimal numbers, dates or names of several words
- **THEN** `minetl.key_from` is `none`

#### Scenario: A found key stops being distinct
- **WHEN** a later fetch repeats a value of the only column that qualified
- **THEN** `minetl.key_from` is `none`, and the table is published

#### Scenario: No column is distinct
- **WHEN** a CSV of 50 rows has no column that is filled and distinct on every row
- **THEN** `minetl.key_from` is `none` and no key column is named

### Requirement: The publisher's words for a column go with it
Where the stored answers give a column a label, a description or a list of coded values, the table file SHALL carry them as metadata of that column, as served. No request is added for them.

#### Scenario: Coded values
- **WHEN** an ArcGIS layer's field has an alias and a coded-value domain
- **THEN** the column of the table file has the alias and each code with its label

### Requirement: Rows keep the order they were served in
The rows of a table read from a file or a database SHALL be in the order in which the publisher served them. A table that is sorted instead SHALL be one whose service gives its records an id, sorted by that id.

#### Scenario: A text cut across rows
- **WHEN** a table of an Access database is decoded
- **THEN** row n of the file is row n of the publisher's table

### Requirement: A table that says the same is not written or uploaded again
A decoded table SHALL replace the stored and the published one only when its columns, types, rows, CRS, key, decoder version or the publisher's words for its columns differ. Which fetch it came from MUST NOT count as a difference.

#### Scenario: The same rows from a new fetch
- **WHEN** a publisher serves new bytes that hold the same rows
- **THEN** no table file is uploaded

#### Scenario: Only a label changed
- **WHEN** a publisher changes the alias of a field and no row
- **THEN** that table is uploaded once, and the next run uploads nothing
