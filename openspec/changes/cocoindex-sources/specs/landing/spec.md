# Spec Delta

## ADDED Requirements

### Requirement: Units are fetched by memoised components
Each unit of a source SHALL be fetched by one CocoIndex component, keyed by a stable path and a version. A unit whose version is unchanged and whose body is waiting or stored MUST NOT be requested again.

#### Scenario: One layer of two changes
- **WHEN** a source of two layers with edit dates is fetched again and one edit date has changed
- **THEN** pages of that layer are requested and no page of the other is

#### Scenario: A weak marker
- **WHEN** a source has only a row count, its last fetch was whole, and it is due again
- **THEN** every page is requested

#### Scenario: Our code changes
- **WHEN** the code that fetches is edited and the requests it sends are the same
- **THEN** no unit is requested because of the edit

### Requirement: The engine never deletes what is stored
The files CocoIndex tracks SHALL be in the work folder only. A stored body, snapshot or pack MUST NOT be changed or removed because a publisher dropped a unit, a listing was partial, or a component was not mounted.

#### Scenario: A layer shrinks
- **WHEN** a layer that had ten pages is fetched again and has eight
- **THEN** the new snapshot lists eight, and all ten earlier bodies are still in the store

#### Scenario: The listing fails
- **WHEN** listing raises an error
- **THEN** no snapshot is written, no record of an earlier unit is removed, and the store is unchanged

### Requirement: An empty listing removes nothing
A listing of no units, for a source whose last whole snapshot had some, SHALL fail before anything is mounted, unless a person has accepted the drop. A listing that is shorter and not empty SHALL be fetched, and whether its snapshot is taken is decided as for any whole fetch.

#### Scenario: Nothing listed
- **WHEN** a publisher answers a listing with no items and no error, and the last fetch had items
- **THEN** the source fails, no record is removed, and the previous snapshot stays current

#### Scenario: Fewer items
- **WHEN** the listing has some of the units of the last one
- **THEN** the units listed are fetched and the records of the others are removed from the work folder

### Requirement: A record without its body is not trusted
Before a snapshot is written, every unit of the fetch SHALL have a readable record that lists its bodies, none included, and each of them SHALL be waiting or stored. A unit whose record is missing or cannot be read SHALL be fetched again, and no other unit for that reason. When a body is missing, the source's fetch folder SHALL be discarded and the source fetched again.

#### Scenario: A body removed by hand
- **WHEN** a waiting body is deleted between two runs
- **THEN** the next run fetches the source again and writes a snapshot in which every body can be read

#### Scenario: A record removed by hand
- **WHEN** a unit's record is deleted and its version is unchanged
- **THEN** the next run requests that unit and no other, and no snapshot is written without it

### Requirement: A killed fetch goes on
A run killed at any point SHALL cost, of the pages of a table and the files of a collection, at most the requests that were in flight: those finished before it are not requested again by the next run, for a source whose marker has not changed. Units of an unfinished fetch with a weak marker SHALL be used for at most 12 hours.

#### Scenario: Killed in the fourth page of five
- **WHEN** a run is killed while it fetches the fourth page and is started again
- **THEN** only the fourth and fifth pages are requested

#### Scenario: Killed before the commit
- **WHEN** a run is killed after the last page was finished and before the snapshot was written
- **THEN** the next run writes the snapshot and requests no page

#### Scenario: Pages that are too old
- **WHEN** a source has a weak marker and the first page of its unfinished fetch is older than 12 hours
- **THEN** the next run requests every page

### Requirement: A single file is known by downloading it
A `file` source whose marker is the hash of its body SHALL be downloaded to read the marker, so a first fetch of one killed before its snapshot MAY download it again. Once a whole fetch with a validator is in the run history, the request SHALL be conditional.

#### Scenario: Killed in the first fetch
- **WHEN** a file with no whole fetch in the history was downloaded and the run is killed before the snapshot
- **THEN** the next run downloads it again and writes one snapshot

#### Scenario: Fetched before
- **WHEN** a file with a validator was fetched whole and is due again
- **THEN** it is asked for with a conditional request

### Requirement: The time cap ends a fetch from inside
A source's time cap SHALL be applied to every request of the source, that of its marker and listing included, in one place, and an update MUST NOT be ended by cancelling it. After the cap no further unit SHALL be requested, and finished units SHALL be kept for the next run.

#### Scenario: A hanging server
- **WHEN** a request is still waiting when the source's cap is reached
- **THEN** the update ends by itself as `transient`, no other unit of the source is requested, and other hosts are not held up

### Requirement: No unit is asked for twice at once
A source's engine state SHALL NOT be opened again, and its host SHALL NOT be given to another source, while a request of the source is in flight. This SHALL hold after the time cap and after a cancelled run.

#### Scenario: Opened again after a cancel
- **WHEN** a fetch is cancelled during a request and the source is started again in the same process
- **THEN** the publisher never has two requests of that source at the same time

### Requirement: Whole sources and collections fail differently
A source of tables SHALL give no snapshot unless every unit arrived. In a collection a file that fails SHALL be left out and recorded with its error class, also when the update itself reports no error. A host that keeps refusing or failing SHALL be asked for nothing more in that run.

#### Scenario: A page fails
- **WHEN** the third page of a table fails after its retries
- **THEN** no later page is requested, no snapshot is written, and the run row has the error class

#### Scenario: A file fails
- **WHEN** one file of a batch is gone at the publisher
- **THEN** the other files are committed and the run row names the one that failed

#### Scenario: The host refuses
- **WHEN** three files in a row are refused
- **THEN** no further request is made to that host in that run, and what was fetched is committed

### Requirement: Fetching memory is bounded
Page bodies SHALL be written to disk as they arrive, and at most one page SHALL be read into memory at a time in a run, however many hosts are asked. Waiting for a publisher MUST NOT hold up the reading of another's page.

#### Scenario: Ten times the sources
- **WHEN** ten paged sources of one size are fetched in place of one, with hosts asked side by side
- **THEN** peak memory grows by less than 20 percent

#### Scenario: A slow host
- **WHEN** one host does not answer while another serves its pages
- **THEN** the second source is fetched to its end

### Requirement: A source that is not stored leaves no engine state
For an entry with `storage: never` the engine SHALL keep nothing: no work folder, no record and no memo entry that holds a body or a row of the source.

#### Scenario: Checked and run
- **WHEN** `check` and then `run` are started on an entry with `storage: never`
- **THEN** there is no fetch folder for the source, and no byte of a served body is in the work folder

## MODIFIED Requirements

### Requirement: Polite and bounded fetching
The requests of one source to a host SHALL be a pause apart, and one run SHALL fetch one source at a time from a host. A transient failure SHALL be retried with backoff. A refusal SHALL NOT be retried: the access ladder of D83 is followed. A block stands unless the owner decided otherwise for that source (D175). Each wait for the server's next bytes SHALL be bounded; the total time of one answer is not.

#### Scenario: Transient failure
- **WHEN** a request returns 503, then 504, then 200
- **THEN** the body is returned once, after a longer wait each time

#### Scenario: Refusal
- **WHEN** a request returns 401, 403 or 451
- **THEN** the same request is not sent again

#### Scenario: A silent server
- **WHEN** a server sends nothing for the read timeout, 120 seconds unless the entry says otherwise
- **THEN** the request ends as `transient`, and is not retried after the source's time cap

#### Scenario: A slow and steady answer
- **WHEN** an answer keeps arriving, however slowly, and the source's time cap passes
- **THEN** it is received to its end, and its host is held until then
