# Spec Delta

## ADDED Requirements

### Requirement: Windows of an image service are fetched for written envelopes
An entry of kind `arcgis_image_windows` SHALL give, for each envelope it names and each item in its listing source's stored table whose footprint covers the centre of that envelope, the image the service draws of the envelope, stored as served. The envelopes SHALL be those written in the entry or of the study area it names, and an entry that has none is `invalid`. An envelope with no such item SHALL give no window, and SHALL NOT stop the others.

#### Scenario: Two dated surfaces
- **WHEN** an entry names one envelope, and two of the three listed items have a footprint that covers its centre
- **THEN** two images are stored, each requested for one item alone and at that item's resolution

#### Scenario: Nothing at one envelope
- **WHEN** an entry names two envelopes, and a listed item covers the centre of only one
- **THEN** one image is stored, and the run reports one unit listed and none failed

#### Scenario: No envelope
- **WHEN** an entry names neither envelopes nor a study area
- **THEN** its check answers `invalid`, and nothing is asked of the publisher

### Requirement: A window over the service's limit is a grid of images
A window larger than the service's own pixel limit, as its stored description states it, SHALL be fetched as a square grid of equal images that meet edge to edge.

#### Scenario: A window over the limit
- **WHEN** an envelope is 3,000 pixels a side and the limit is 2,048
- **THEN** four images of 1,500 pixels a side are stored, which cover the window and share their edges

### Requirement: A window is drawn at the item's own resolution
An image SHALL be requested at the item's own resolution, or the service's when it has no items, unless the entry names a cell size. An item that states no resolution SHALL be drawn at the service's own. An entry MAY bound the items by resolution and MAY ask for the finest alone.

#### Scenario: The finest alone
- **WHEN** an entry asks for the finest item at 1 m or finer, and items of 0.2 m, 0.5 m and 2 m cover the centre
- **THEN** the item of 0.2 m is requested and no other

#### Scenario: A cell size in the entry
- **WHEN** an entry names a cell size of 5 for a service whose own is 0.5
- **THEN** a window of 1,920 units a side is requested as 384 pixels a side

### Requirement: Only listed images are drawn
An image SHALL be requested for an item of the stored listing. The service's own mosaic SHALL be requested only for an entry that says the service has no catalogue. An item that the service marks as satellite SHALL be drawn only for an entry that says so.

#### Scenario: A catalogue that lists nothing
- **WHEN** the listing of a service that should have items holds only the service itself
- **THEN** the source fails as `changed_shape` and no image is requested

#### Scenario: A satellite item in the listing
- **WHEN** a listing's filter let in a satellite item of 0.2 m, and an aerial item of 0.5 m covers the same centre
- **THEN** an entry that asks for the finest gets the aerial item, and the satellite item is not requested

### Requirement: Only a whole raster of the thing asked for is stored
A body of a raster source SHALL be stored only when it is a GeoTIFF of which every pixel can be read. An image of a window SHALL also have the size, the extent and the number of bands that were asked for. A body that fails this SHALL be a failure of that unit alone, and a later run SHALL ask for it again. No body SHALL be altered.

#### Scenario: An error page in place of a grid file
- **WHEN** a server answers one of two files with status 200 and an HTML page, and the other with the file
- **THEN** one file is stored, one is recorded as failed, and the next run asks for that one again

#### Scenario: Half an image
- **WHEN** a window is answered with a GeoTIFF whose second half is missing
- **THEN** it is not stored, and a later run asks for it again

#### Scenario: Another window's image
- **WHEN** a window is answered with an image of the right size whose extent is elsewhere
- **THEN** it is not stored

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
- **WHEN** a stored file is empty or cut short, so that its header cannot be read
- **THEN** its row has the hash and size and nulls for what the header would state, and the other rows are there

#### Scenario: An error in place of an image
- **WHEN** the service answers a window with an error document
- **THEN** that window is recorded as failed and not stored, and a later run asks for it again

### Requirement: A unit of a collection is asked for again when it may have changed
A stored unit of a collection whose listing gives a change marker SHALL be requested again only when the marker changes. One whose listing gives none SHALL be requested again only once its last fetch is older than the entry's cadence. Neither SHALL depend on what else the entry lists. A refetch that is interrupted SHALL go on from the units it had finished.

#### Scenario: A longer list
- **WHEN** an entry whose windows are held gets one more envelope
- **THEN** only the windows of that envelope are requested

#### Scenario: Nothing new
- **WHEN** a raster collection that is held whole is landed again within its cadence
- **THEN** no request is sent

#### Scenario: No marker, and a month gone by
- **WHEN** a window of a service that states no change marker was fetched 31 days ago and the cadence is monthly
- **THEN** it is requested again

#### Scenario: A refetch is stopped
- **WHEN** two windows are due again and the run is killed after the first
- **THEN** the next run requests the second and not the first

#### Scenario: A grid file that is still listed
- **WHEN** a grid file is held and the listing still has it at the same address
- **THEN** it is not requested, however long ago it was fetched

### Requirement: A listing of raster items is read in smaller pages when a page fails
A page of an image service's items that keeps failing for a passing cause SHALL be asked for again at half the size, down to a smallest page of ten items. The pages after it SHALL keep the size that was answered, also when the fetch is killed and started again. Footprints SHALL be stored as served at every size.

#### Scenario: A page too large to be answered in time
- **WHEN** a service lists 150 items and times out on any page of more than 30
- **THEN** all 150 are listed, in pages of 25, each with the footprint the service gives

#### Scenario: Killed after the size was reached
- **WHEN** that fetch is killed at its third page of 25 and run again
- **THEN** the first request for items is that page, of 25
