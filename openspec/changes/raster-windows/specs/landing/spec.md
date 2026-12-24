# Spec Delta

## ADDED Requirements

### Requirement: Windows of an image service are fetched for written envelopes
An entry of kind `arcgis_image_windows` SHALL give, for each envelope it names and each item in its listing source's stored table whose footprint touches that envelope, the image the service draws at the entry's cell size, stored as served. The envelopes SHALL be those written in the entry or of the study area it names, and an entry that has none is `invalid`. A window larger than the entry's pixel limit SHALL be fetched as several images that meet edge to edge.

#### Scenario: Two dated surfaces
- **WHEN** an entry names one envelope, and two of the three listed items have a footprint that touches it
- **THEN** two images are stored, each requested for one item alone

#### Scenario: A window over the limit
- **WHEN** an envelope is 3,000 by 1,000 pixels and the limit is 2,048
- **THEN** two images are stored whose shared edge is the same and which cover the window

#### Scenario: No envelope
- **WHEN** an entry names neither envelopes nor a study area
- **THEN** its check answers `invalid`, and nothing is asked of the publisher

### Requirement: Only listed images are drawn
An image SHALL be requested for an item of the stored listing. The service's own mosaic SHALL be requested only for an entry that says the service has no catalogue.

#### Scenario: A catalogue that lists nothing
- **WHEN** the listing of a service that should have items holds only the service itself
- **THEN** the source fails as `changed_shape` and no image is requested

### Requirement: Files of a raster grid are fetched for written envelopes
An entry of kind `cog_grid_files` SHALL fetch, whole and as served, each file in its listing source's stored table whose footprint touches an envelope of the entry, and no other file.

#### Scenario: One cell of a hundred
- **WHEN** the listing has 100 cells and the entry's one envelope lies inside one of them
- **THEN** one file is requested and stored

#### Scenario: Across a boundary
- **WHEN** the envelope lies across the edge between two cells
- **THEN** both files are stored

### Requirement: A stored raster is described and not altered
Each stored image or grid file SHALL have one row in the table `raster` with the address of the listed thing it came from, its hash and size, and the coordinate system, extent, pixel dimensions, bands, pixel type and no-data value its header states. No value SHALL be worked out from its pixels.

#### Scenario: An elevation window
- **WHEN** a one-band GeoTIFF of 187 by 187 pixels is stored
- **THEN** its row has those dimensions, one band, and the hash of the bytes served

#### Scenario: A header that cannot be read
- **WHEN** a stored file is cut short so that its header cannot be read
- **THEN** its row has the hash and size and nulls for what the header would state, and the other rows are there

#### Scenario: An error in place of an image
- **WHEN** the service answers a window with an error document
- **THEN** that window is recorded as failed and not stored, and a later run asks for it again

### Requirement: A window held is not asked for again
A window or file already stored SHALL NOT be requested again while its listed footprint is the same, whatever other envelopes the entry gains or loses.

#### Scenario: A longer list
- **WHEN** an entry whose windows are held gets one more envelope
- **THEN** only the windows of that envelope are requested

#### Scenario: Nothing new
- **WHEN** a raster collection that is held whole is landed again
- **THEN** no request is sent
