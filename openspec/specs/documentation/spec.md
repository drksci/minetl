# documentation Specification

## Purpose

How minetl explains itself: a guide with a page and a drawing for each part, whose reference pages are written from the
code and the catalogue.

## Requirements

### Requirement: Each part of the source layer has a page
The repository SHALL hold a guide with a page, with at least one drawing, for the source layer, the connectors, a run, the data model, adding a source and corrections, and a page that lists the sources. The front page SHALL lead to it.

#### Scenario: A reader looks for a state
- **WHEN** `status` can give a source a state
- **THEN** the page on a run says what that state means and what moves the source on

#### Scenario: A page has moved
- **WHEN** a page of the guide links to a file or heading of the repository that is not there
- **THEN** a test fails and names the link

### Requirement: What the code knows is not written by hand
The reference of the connectors and the list of sources SHALL be written by a command from the connector registry and the catalogue, and a test SHALL fail when a page differs from what the command would write.

#### Scenario: An option is added to a connector
- **WHEN** a connector gains an option and the guide is not written again
- **THEN** the test fails and names the command to run

#### Scenario: A source that is not read
- **WHEN** a catalogue entry says why it is not read
- **THEN** the list of sources has it, with that reason
