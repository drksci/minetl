# Delta: documentation

## ADDED Requirements

### Requirement: The guide explains itself with one sample
The guide SHALL explain every stage with one made-up sample, and SHALL say that it is made up. It SHALL NOT use records of published datasets as examples, or state how many sources, rows or tables are published. The sample SHALL be plain files that a reader can change and run.

#### Scenario: A reader changes the sample
- **WHEN** a reader changes a number in one office's file and runs the program again
- **THEN** only that office's list is downloaded, as the quickstart shows, and a test runs the same steps

#### Scenario: A connector is shown
- **WHEN** the reference shows how a connector is set up
- **THEN** the entry is made up, and a test checks that the program accepts it

### Requirement: A story is drawn through its stages
Each story SHALL be drawn from what an office publishes to what an application is given, one stage at a time, with what goes in, what comes out and one sentence on why. The page of a stage SHALL show that stage of every story that has it. A stage that is designed and not built SHALL look different from one that is built.

#### Scenario: A reader opens the page of a stage
- **WHEN** a reader opens the page on matching
- **THEN** its first figure shows where matching stands among the stages, and what it does to the sample

### Requirement: A page says when it was last changed
Each page of the site SHALL give the date of the last change to its text.

#### Scenario: A page is changed
- **WHEN** a change to a page is merged
- **THEN** the site gives the date of that change on the page

## MODIFIED Requirements

### Requirement: Each part of the source layer has a page
The repository SHALL hold a guide with a page, with at least one drawing, for the source layer, the connectors, a run, the data model, adding a source and corrections. It SHALL lead to the live page for what is published, and SHALL NOT list the sources itself. The front page SHALL lead to it.

#### Scenario: A reader looks for a state
- **WHEN** `status` can give a source a state
- **THEN** the page on a run says what that state means and what moves the source on

#### Scenario: A page has moved
- **WHEN** a page of the guide links to a file or heading of the repository that is not there
- **THEN** a test fails and names the link
