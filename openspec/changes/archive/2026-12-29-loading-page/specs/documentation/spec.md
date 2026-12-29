## ADDED Requirements

### Requirement: The guide explains loading by example
The guide SHALL have one page that follows a request for data from an application down to the publisher and back, and explains sync, backfill, listing, on demand and gap filling by worked examples with drawings. It SHALL say why each exists, what stops the same work being done twice, what a change makes again, and how the cost of a run is known beforehand. Of each part it SHALL say whether it is built.

#### Scenario: A reader asks what happens when a value is missing
- **WHEN** a reader looks for what an application gets for a value that nobody has loaded
- **THEN** the page shows that it gets the reason for the gap, that reading starts no work, and which rule or run would fill it

#### Scenario: A part that is only designed
- **WHEN** an example uses a part that is not built
- **THEN** the example is marked as designed
