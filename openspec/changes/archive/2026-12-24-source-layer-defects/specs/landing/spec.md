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
Any two requests of one command to one host SHALL be at least the interval apart that `fetch.yaml` gives that host, or its default interval, whichever sources they are for and whether the plain client or the browser sends them. Two commands running at once do not share the pause.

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
A check SHALL ask a publisher for the change marker, what the kind must know before its first page, the pages of its sample and one page past it, for every kind, and SHALL NOT read the rest of a listing.

#### Scenario: A long listing
- **WHEN** `check` is run on a portal of thousands of packages whose first page holds the whole sample
- **THEN** it asks for the marker and two pages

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
`check`, `land`, `add` and `discover` SHALL NOT ask a host that has failed three times in a day with no answer between, and SHALL record whether it answered; a silence or a refusal is a failure, and `add` and `discover` count any error as one. The four and `probe` share the record. `run` keeps its own count for each source, in the run history.

#### Scenario: Two sources of one host
- **WHEN** three checks of sources on one host have ended because it did not answer, and another source of that host is checked
- **THEN** it sends no request and says why

#### Scenario: The host answers again
- **WHEN** a host answers after two failures
- **THEN** the count starts again

### Requirement: A listing stays on its host
`ogc_api` and `stac` SHALL refuse a page, child or item that is on another host than the entry's address, and name the host.

#### Scenario: A child elsewhere
- **WHEN** a STAC catalogue links to a child on another host
- **THEN** that host is not asked, and the check fails and names it

## MODIFIED Requirements

### Requirement: Stable unit keys
A page of a table source SHALL be keyed by its table, part and place in the listing, and a file of a collection by the publisher's file id. Listing an unchanged source twice SHALL give the same keys in the same order. Records added at the end SHALL change at most two existing pages, unless the publisher states its total in every page, which changes them all; records added elsewhere, or a page halved after a failure, MAY change every later page.

#### Scenario: Records are added at the end
- **WHEN** a source whose pages do not state its total is landed again with records added at its end
- **THEN** every earlier key remains and at most two of the earlier pages have new content
