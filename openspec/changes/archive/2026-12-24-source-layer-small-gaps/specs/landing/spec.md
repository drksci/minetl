# Spec Delta

## ADDED Requirements

### Requirement: A fetch far smaller than the last is held
A whole fetch SHALL fail and be held when the bodies that carry its records have less than half the bytes of those of the last whole snapshot, fetched with the same parameters. The last snapshot SHALL stay current until a person runs `run --accept <source>`, which fetches the source again and takes what comes. Layer metadata and quarantined bodies are not counted. A sample and a collection's batch are never held.

#### Scenario: Most of the data is gone
- **WHEN** a publisher answers without an error and with less than half the bytes of the last whole fetch
- **THEN** no snapshot is written, what is published stays, and `status` shows the source as held, with the command that accepts it

#### Scenario: The drop is accepted
- **WHEN** `run --accept <source>` is run and the publisher still serves the smaller data
- **THEN** a snapshot of it is written, whose parent is the one that was current

## MODIFIED Requirements

### Requirement: Every command remembers a failing host
`check`, `land`, `add` and `discover` SHALL NOT ask a host that has failed three times in a day with no answer between, and SHALL record whether it answered; a silence or a refusal is a failure. `add` and `discover` count any error while they list as one, and the check of a draft as `check` does. The four and `probe` share the record. `run` keeps its own count for each source, in the run history.

#### Scenario: Two sources of one host
- **WHEN** three checks of sources on one host have ended because it did not answer, and another source of that host is checked
- **THEN** it sends no request and says why

#### Scenario: The host answers again
- **WHEN** a host answers after two failures
- **THEN** the count starts again

#### Scenario: Only the check of a draft fails
- **WHEN** a host serves its listing to `add` or `discover` and refuses the page that the draft's check asks for
- **THEN** the refusal is recorded as the host's last answer

#### Scenario: A draft that nothing was sent for
- **WHEN** a draft cannot be built, or its client has stopped asking the host
- **THEN** nothing is recorded of the host
