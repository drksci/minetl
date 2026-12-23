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

### Requirement: A host's pause holds for the whole command
Any two requests of one command to one host SHALL be at least the interval apart that `fetch.yaml` gives that host, or its default interval, whichever sources they are for.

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

### Requirement: A check costs its sample
A check SHALL ask a publisher for the change marker, the pages of its sample and one page past it, for every kind, and SHALL NOT read the rest of a listing.

#### Scenario: A long listing
- **WHEN** `check` is run on a portal of thousands of packages
- **THEN** it asks for the marker and at most two pages

### Requirement: A source without a change marker is checked
A source whose service states no count, date or version SHALL pass a check when it is listed, read and decoded, and the verdict SHALL say that it gives no marker. A marker request that fails SHALL fail the check.

#### Scenario: No count
- **WHEN** a WFS answers its features and states no count
- **THEN** `check` answers `ok` and says there is no change marker

### Requirement: A fault of an entry is a verdict
An entry that cannot be loaded SHALL give `check` a verdict of class `invalid` that names the entry and the key at fault.

#### Scenario: A storage mode the kind does not have
- **WHEN** an entry of kind `wmts` says `storage: keep`
- **THEN** `check` answers `invalid` and names the modes `wmts` has

### Requirement: Every command remembers a failing host
Every command that asks a publisher SHALL read and add to the one record of failing hosts, so that a host that stopped answering is left alone by the next command as by the next source.

#### Scenario: Two checks
- **WHEN** a check ends because its host stopped answering, and another source of that host is checked at once
- **THEN** the second sends no request and says why

### Requirement: A listing stays on its host
A kind that follows addresses out of a listing SHALL refuse one on another host, by name, unless the entry lists that host.

#### Scenario: A child elsewhere
- **WHEN** a STAC catalogue links to a child on a host the entry does not list
- **THEN** the check fails and names the host
