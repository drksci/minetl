# Spec Delta

## ADDED Requirements

### Requirement: Bodies are stored once, as served
A body SHALL be stored with the bytes served and recorded under their SHA-256, and reading it SHALL check that hash. A body of 8 MB or more is a file named by its hash; smaller ones are rows of the snapshot's pack. A body an earlier snapshot holds SHALL NOT be stored again, and a stored file SHALL NOT be overwritten. A local copy MAY be removed once the published dataset is confirmed to hold it.

#### Scenario: The same body arrives twice
- **WHEN** two units return identical bytes
- **THEN** one body is stored and both unit records point to it

### Requirement: A refused source is left for the rest of the run
When no step of the access ladder answers for a source, no snapshot SHALL be written, the run SHALL record the source as `refused`, and it SHALL NOT be asked again in that run. Its stored bodies and tables SHALL stay as they were.

#### Scenario: Refused at every step
- **WHEN** the plain request and the browser are both refused
- **THEN** no snapshot is written and the run records the source as `refused`

### Requirement: A host's pause holds for the whole run
Any two requests of a run to one host SHALL be at least the interval apart that `fetch.yaml` gives that host, or its default interval, whichever sources they are for.

#### Scenario: Two sources on one host
- **WHEN** a run fetches a source and then another from the same host
- **THEN** the first request of the second waits for the host's interval after the last request of the first

### Requirement: An attempt counts its requests
The run history SHALL hold, for each attempt on a source, the requests sent and how many of them were retries, for an attempt that failed as for one that did not.

#### Scenario: One retry
- **WHEN** a source is fetched and one of its requests answers 503 once
- **THEN** its row counts every request sent, that one included, and one retry

### Requirement: A setting does what it says
A key that `backoff` or `limits` of a catalogue entry accepts SHALL change what the system does, and any other key SHALL be refused by name. `check`, `land` and `run` SHALL follow the same settings. `backoff.attempts` SHALL be the most times one request is sent.

#### Scenario: Attempts
- **WHEN** an entry sets `attempts` to 3 and its host always answers 503
- **THEN** a request is sent at most three times

#### Scenario: A cap in a check
- **WHEN** an entry's scratch cap is smaller than its first body
- **THEN** `check`, `land` and `run` each fail as `resource`

#### Scenario: A key that does nothing
- **WHEN** an entry sets `backoff.pause_s`
- **THEN** it is refused and the message names the key
