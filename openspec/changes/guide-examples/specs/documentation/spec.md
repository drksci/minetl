# Delta: documentation

## ADDED Requirements

### Requirement: An example can be run
Each program in `examples/` SHALL have a page in the guide that shows its code, the command that runs it and what it printed, all three taken from the repository when the site is built, with the date of the output. A program that reads published data SHALL need no account and no copy of the repository.

#### Scenario: A reader tries one
- **WHEN** a reader copies the command of an example that reads published data
- **THEN** it runs with nothing installed but `uv`

#### Scenario: An example has no page
- **WHEN** a program is added to `examples/` without a page, an output or a place in the gallery
- **THEN** a test fails

#### Scenario: The pipeline changes what a run does
- **WHEN** a change makes a second run fetch again what did not change
- **THEN** the example of a sync no longer prints what its page shows, and a test fails

### Requirement: A worked example is real where real data shows it
A worked example in the guide SHALL use real records where minetl holds some that show the point. A made-up one SHALL say so.

#### Scenario: A mine is used to explain matching
- **WHEN** a page shows two records that become one site
- **THEN** both are real records, with the identifiers their publishers gave them

## MODIFIED Requirements

### Requirement: A claim in the guide can be checked
A statement of fact in the guide SHALL be true of the code, or be a measurement with its date, or be marked as designed. A comparison with other products SHALL be a picture of at most five plain questions, understood at a glance, and SHALL include what the others do better. Each fact in it SHALL link to that product's own documentation where it has any, and an estimate SHALL be marked as one.

#### Scenario: A reader asks for proof
- **WHEN** a reader looks for evidence that minetl does better than another tool
- **THEN** the page says that the two were not run on the same data, and which of its figures are estimates

#### Scenario: A part is only designed
- **WHEN** a page describes a part that is not built
- **THEN** it is marked where it is described, and not only at the top of the page if other parts of the page are built
