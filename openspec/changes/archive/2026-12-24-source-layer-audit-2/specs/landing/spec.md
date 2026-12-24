# Spec Delta

## ADDED Requirements

### Requirement: A collection is landed by hand as a run lands it
`land <source> --units N` SHALL work for every kind. For a collection it SHALL fetch those of the first N listed files that are not held with the same change marker, and record them as `run` does, so that no file is asked for again because of it. It SHALL fail when a file fails.

#### Scenario: One file of a collection
- **WHEN** `land` is run with `--units 1` on an entry of kind `ckan_files` whose listing source is stored
- **THEN** one file is fetched and stored

#### Scenario: Files already held
- **WHEN** a collection is held whole, `land --units 1` is run on it, and then `run`
- **THEN** neither asks for a file

## MODIFIED Requirements

### Requirement: An entry that is not read says why
An entry that is never fetched SHALL have a `not_filled` reason from one list: `blocked`, `terms`, `login`, `no dataset`, `down`, `covered`, `undecided`. An entry that only waits SHALL say for what in `waits_for`, and its state is `waiting`. Either SHALL say in its note the date and what was looked at, and one that is `covered` SHALL name in `covered_by` an entry that is read or waiting, never one that has a `not_filled` reason.

#### Scenario: A web page
- **WHEN** an entry points at a publisher's web page and no dataset was found behind it
- **THEN** it has `not_filled: no dataset`, and its note gives the date and what was looked at

#### Scenario: Only the owner can settle it
- **WHEN** a source could be read, but only by a choice that is the owner's, such as an exception to a rule
- **THEN** it has `not_filled: undecided`, and its note says what has to be decided

#### Scenario: Only waiting
- **WHEN** an entry says `waits_for: "its regions"`
- **THEN** `run` does not fetch it, and its state is `waiting` with that reason

#### Scenario: Covered by an entry that is not filled
- **WHEN** an entry names in `covered_by` one that has a `not_filled` reason
- **THEN** a test fails and names the entry

### Requirement: A host's pause holds for the whole command
Any two requests of one command to one host SHALL be at least the interval apart that `fetch.yaml` gives that host, or its default interval, whichever sources they are for and whether the plain client or the browser sends them. Two commands running at once do not share the pause.

#### Scenario: Two sources on one host
- **WHEN** a run fetches a source and then another from the same host
- **THEN** the first request of the second waits for the host's interval after the last request of the first

#### Scenario: Two clients compared
- **WHEN** `probe --compare` has asked a host with our client
- **THEN** the browser asks it no sooner than the host's interval later

### Requirement: A blocked source has been tested beside a browser
An entry marked `not_filled: blocked` SHALL give in its note the date of a `probe --compare`, that its control site passed, and what our client and a headless browser each got; `probe --compare` SHALL print each of these. An entry whose data is on a host that refused both SHALL be marked `blocked` unless the owner decided otherwise (D175). One whose data's host answers SHALL NOT be; a web page that answers and only links to a refusing host is still blocked.

#### Scenario: Refused to both
- **WHEN** a host refuses our client and the headless browser, and the control site passes
- **THEN** the entry's note gives the date, both answers and that the control site passed, and the entry is `not_filled: blocked`

#### Scenario: The control is not mentioned
- **WHEN** a blocked entry's note gives both refusals and says nothing of the control site
- **THEN** a test fails and names the entry

#### Scenario: The browser passes
- **WHEN** a host refuses our client and serves the source's data to the headless browser
- **THEN** the entry is not marked blocked and the source is fetched through the browser step
