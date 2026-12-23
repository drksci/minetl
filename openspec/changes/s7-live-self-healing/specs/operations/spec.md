# Spec Delta

## ADDED Requirements

### Requirement: One command brings everything up to date
`run` with no arguments SHALL fetch every due source of every kind, decode it, build the facets that read it, publish both datasets and exit, with no other command needed before, between or after.

#### Scenario: A clean store
- **WHEN** `run` is started on an empty store with the pinned source
- **THEN** the source's tables and the facets are published and the exit code is 0

#### Scenario: Nothing changed
- **WHEN** `run` is started again and no publisher's data has changed
- **THEN** one watermark request a source is made, nothing else is fetched, and no commit is made

#### Scenario: A collection
- **WHEN** a source that is many files is due and the source it is listed from is stored
- **THEN** the same `run` fetches its files in time slices until none is left, publishing each batch

#### Scenario: Another run is working
- **WHEN** `run` is started while one holds the store, from any folder and with any work folder
- **THEN** it says so, changes nothing and exits 0

#### Scenario: The work folder is lost
- **WHEN** the work folder is deleted and `run` is started again
- **THEN** no source is fetched that was not due, because the run history is in the store

### Requirement: The next run repairs an interrupted one
A run that is killed at any point SHALL leave the published datasets readable and complete as of their last commit, and the next `run` SHALL finish the work with no manual step.

#### Scenario: Killed at each stage
- **WHEN** a run is killed mid-fetch, mid-decode, mid-compact, mid-upload, after a source's commit, or inside a collection batch, and `run` is started again
- **THEN** the published tree equals, file for file by hash, that of a run that was never killed

#### Scenario: One source fails
- **WHEN** one publisher is down
- **THEN** every other source is fetched and published, and the failing one is tried again later, less often each time

### Requirement: Suspicious data is held
A source whose fetch is under half the bytes of its last one, or that no longer has a column a facet reads, SHALL be held: its last good data stays published and it waits for a person.

#### Scenario: A column is gone
- **WHEN** a decoded table lacks a column a facet mapping reads
- **THEN** the source's earlier tables and facets stay published, and `status` names the column and the command that releases the hold

#### Scenario: Released
- **WHEN** `run --accept <source>` is given
- **THEN** that source's new data is published

### Requirement: One view says what needs a person
`status` SHALL give every source exactly one state with its reason, taken from the run history, the store and the catalogue, and SHALL print the exact command wherever a person is needed.

#### Scenario: Healthy
- **WHEN** nothing is held and nothing has failed for a day
- **THEN** `status` prints counts by state and no source line, and exits 0

#### Scenario: A host is down
- **WHEN** a source's last three runs failed with a transient error
- **THEN** `status` shows it as failing, since when, and when it is tried next, without any catalogue entry having been edited

#### Scenario: A judgement
- **WHEN** an entry carries `not_filled: no dataset`
- **THEN** `status` shows it as not filled and `run` makes no request for it

#### Scenario: Stored with no record of the fetch
- **WHEN** a source has a whole snapshot in the store and no row in the run history
- **THEN** `status` says it is stored, when, and that the next run fetches it whole

#### Scenario: The facets need more memory than the machine has
- **WHEN** the statements in the store would take more than half the machine's memory to join into sites
- **THEN** the build is refused before it starts, the published facets stay, and `status` gives both numbers and exits 1

### Requirement: A run can be rehearsed
`run --rehearse` SHALL publish into a temporary folder in place of both datasets, verify it by reading it back, and remove it.

#### Scenario: It cleans up
- **WHEN** a rehearsal ends, passes or fails
- **THEN** no folder of the rehearsal remains

#### Scenario: The store is untouched
- **WHEN** a rehearsal replaces a table
- **THEN** every file of the store has the hash it had before

### Requirement: Publishing stays within the Hub's limits
A run SHALL send several sources in one commit, and SHALL treat a 429 as a pause in publishing, not as a failed source.

#### Scenario: Many small sources
- **WHEN** a run has many small sources to send
- **THEN** it makes far fewer commits than there are sources

#### Scenario: The Hub asks for a pause
- **WHEN** the Hub answers 429 to a commit
- **THEN** no source fails, fetching goes on, and what waits is sent after the pause

#### Scenario: The Hub keeps refusing
- **WHEN** the Hub answers 429 again at the end of the run
- **THEN** the sources stay in the store, `status` says so in one line, and the next run sends them

#### Scenario: One source cannot be published
- **WHEN** one source of a commit holds what may not be sent
- **THEN** the others are published and that one is named as failing

