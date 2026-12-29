# documentation

## MODIFIED Requirements

### Requirement: What the code knows is not written by hand
The reference of the connectors, and the reasons for which a source is not read, SHALL be written by a command from the code, and a test SHALL fail when a page differs from what the command would write.

#### Scenario: An option is added to a connector
- **WHEN** a connector gains an option and the guide is not written again
- **THEN** the test fails and names the command to run

#### Scenario: A source that is not read
- **WHEN** a reader wants to know why a catalogue entry is not read
- **THEN** the guide says what the entry's reason means

### Requirement: The guide says what decides loading
The guide SHALL have one page on what decides which data is taken from publishers, when, how much and in what order, and one on what decides which records get a missing value filled. Each SHALL say what is built.

#### Scenario: A part that is only designed
- **WHEN** a reader looks for how to fill a value for some sites only
- **THEN** the page says how a rule will express it, and that it is not built

### Requirement: The guide explains loading by example
The guide SHALL explain sync, backfill, listing, on demand and gap filling, the first two and the last by worked examples with drawings. It SHALL follow a request for a missing value from an application to the run that fills it, and say what stops the same work being done twice, what a change makes again, and how the cost of a run is known beforehand. Of each part it SHALL say whether it is built.

#### Scenario: A reader asks what happens when a value is missing
- **WHEN** a reader looks for what an application gets for a value that nobody has loaded
- **THEN** the page shows that it gets the reason for the gap at once, when a read leaves a request, and which rule or run would fill it

#### Scenario: A part that is only designed
- **WHEN** an example uses a part that is not built
- **THEN** the example is marked as designed

## ADDED Requirements

### Requirement: A topic has one page
The guide SHALL be grouped by the path the data takes, and each topic SHALL be explained on one page only; any other page that needs it SHALL link there.

#### Scenario: A reader looks for what happens on a failure
- **WHEN** a reader looks for the classes of failure, holds or how to diagnose a source
- **THEN** all of it is on the page about runs

### Requirement: The guide holds no copy of the current data
The guide SHALL explain how the model, the sources and the tables work, and SHALL lead to the live page for what is in them today.

#### Scenario: A property is added to the ontology
- **WHEN** a run adds a property or a source
- **THEN** no page of the guide has to change

## REMOVED Requirements

### Requirement: A source can be looked up
**Reason**: The list was a copy of data that changes by itself, and the live page has a search of the published sources.
**Migration**: The live page for what is published; `catalog/sources` for every entry, with the reason of each that is not read.
