# landing

## REMOVED Requirements

### Requirement: A WFS fetch holds what the service counted
**Reason**: it held for one kind of four that have a count.
**Migration**: the requirement "A fetch holds what the publisher counted" takes its place.

## ADDED Requirements

### Requirement: A fetch holds what the publisher counted
A whole fetch of a kind that asks the publisher for a count (`arcgis`, `ogc_api`, `ckan`, `wfs`) SHALL fail as a changed shape when it ends with fewer records than that count. The count SHALL be asked for once more before it fails, and the later one decides. The last snapshot SHALL stay current, and the next try SHALL ask for every page again. A count lower than what arrived is no fault, since some services cap it. A sample is not compared.

#### Scenario: A page that wrongly says it is the last
- **WHEN** the service counts 62,409 features and a page says that 23,999 matched and ends there
- **THEN** the fetch fails, its row says how many of how many arrived, and the last good snapshot stays

#### Scenario: A table that shrank while it was read
- **WHEN** fewer records arrived than were counted at the start, and the count asked for again is no more than arrived
- **THEN** the fetch is whole

#### Scenario: A capped count
- **WHEN** the service counts 1,000 and its pages go on past that
- **THEN** the paging goes on to its own end, and the fetch is whole

#### Scenario: The try after a short fetch
- **WHEN** a fetch came short and the publisher's change marker is still the same
- **THEN** the next try asks for every page again

### Requirement: No check without a sound count
Nothing SHALL be compared where the publisher gives no number (`numberMatched` missing or `unknown`), where a source has no count of its own (a staged file), or where an ArcGIS layer's features have no object ids. A page that cannot be read SHALL be left for the parse to refuse, and a fetch with one SHALL NOT be compared.

#### Scenario: An unknown count
- **WHEN** a WFS answers `numberMatched="unknown"`
- **THEN** the fetch ends where its pages end and is whole

#### Scenario: Features without object ids
- **WHEN** the features of an ArcGIS page have no value for the object id
- **THEN** the fetch is not compared with the count
