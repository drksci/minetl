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
The engine's tracked files SHALL be in the work folder only. A stored body, snapshot or pack MUST NOT be changed or removed because a publisher dropped a unit, a listing was partial, or a component was not mounted.

#### Scenario: A layer shrinks
- **WHEN** a layer that had ten pages is fetched again and has eight
- **THEN** the new snapshot lists eight, and all ten earlier bodies are still in the store

#### Scenario: The listing fails
- **WHEN** listing raises an error after some units were mounted
- **THEN** no snapshot is written, no record of an earlier unit is removed, and the store is unchanged

#### Scenario: The work folder is lost
- **WHEN** the work folder is deleted and a source with an unchanged strong marker is due
- **THEN** no unit is requested

### Requirement: A killed fetch goes on
A run that is killed or reaches its time cap SHALL leave the units it had received usable by the next run, for a source whose marker has not changed.

#### Scenario: Killed in the fourth page of five
- **WHEN** a run is killed while it fetches the fourth page and is started again
- **THEN** only the fourth and fifth pages are requested

#### Scenario: Killed before the commit
- **WHEN** a run is killed after the last page arrived and before the snapshot was written
- **THEN** the next run writes the snapshot and requests no page

#### Scenario: Pages that are too old
- **WHEN** a source has a weak marker and the first page of its unfinished fetch is older than 12 hours
- **THEN** the next run requests every page

### Requirement: Whole sources and collections fail differently
A source of tables SHALL give no snapshot unless every unit arrived. In a collection a file that fails SHALL be left out and recorded with its error class. A host that keeps refusing or failing SHALL be asked for nothing more in that run.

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
Bodies SHALL be written to disk as they arrive, and at most one page SHALL be read into memory at a time in a run, however many hosts are asked. Waiting for a publisher MUST NOT hold up the reading of another's page.

#### Scenario: Ten times the sources
- **WHEN** ten sources of one size are fetched in place of one, with hosts asked side by side
- **THEN** peak memory grows by less than 20 percent

#### Scenario: A slow host
- **WHEN** one host does not answer while another serves its pages
- **THEN** the second source is fetched to its end

### Requirement: One contract for every kind
A connector kind SHALL supply only its options, how to list units, how to fetch one and how to parse them. Versions, paging, retries, the access ladder, `check`, error classes, snapshots, state and storage SHALL come from the shared base. A kind MUST NOT keep anything between two calls.

#### Scenario: The smallest kind
- **WHEN** a kind that defines only how to list and how to parse is registered
- **THEN** it passes the contract suite, and `check`, fetching, resuming and `status` work for its sources

#### Scenario: A kind that remembers
- **WHEN** a kind keeps a value from one fetch that the next one needs
- **THEN** the contract suite fails and names the kind

### Requirement: Storage is a setting of the entry
A catalogue entry SHALL say how its source is stored: `keep`, `reference` or `pass_through`, and `keep` when it says nothing. Every kind that `run` fetches SHALL accept each mode without code of its own. A change of mode MUST NOT delete anything published.

#### Scenario: No setting
- **WHEN** an entry has no `storage` key
- **THEN** its bodies are stored as served, decoded and published, and the files are the same as before this change

#### Scenario: An unknown setting
- **WHEN** an entry has a `storage` value that is not one of the three
- **THEN** the entry is refused with the source and the value named

### Requirement: A reference source stores its listing only
For a source stored as `reference` the system SHALL store and publish the listing, with each item's address, marker and declared size, and MUST NOT request or store an item.

#### Scenario: A listing of large files
- **WHEN** a `reference` source that lists five files is run
- **THEN** a table of five addresses is stored, no file is requested, and `status` says the source is a reference

### Requirement: A pass-through source leaves nothing behind
A `pass_through` source SHALL be fetched and parsed only when something reads it. Its bodies and rows MUST NOT be left in the store, the work folder or the engine's state, and MUST NOT be published. A reader SHALL call it as it calls a stored source.

#### Scenario: Read once
- **WHEN** a component reads a `pass_through` source and the run ends
- **THEN** the component got its tables, and no byte of a served body is in the store, the work folder or the engine's state

#### Scenario: Nobody reads it
- **WHEN** `run` is started and nothing reads the source
- **THEN** no request is made to its publisher

#### Scenario: The same reader for each mode
- **WHEN** the mode of a source changes from `keep` to `pass_through`
- **THEN** a component that reads its tables needs no change

## MODIFIED Requirements

### Requirement: Raw before snapshot
The system SHALL make every unit's bytes durable before writing the snapshot that names them. The progress of an unfinished fetch SHALL be kept in the work folder only, and deleting that folder MUST cost no more than requests.

#### Scenario: Failure part-way through
- **WHEN** fetching fails on the fifth of eight units
- **THEN** four bodies wait in the work folder, the previous snapshot remains the latest, and the next run fetches only the remaining four

#### Scenario: The folder is deleted after a failure
- **WHEN** the work folder is deleted after that failure and the source is run again
- **THEN** all eight units are fetched and the snapshot is the same as if nothing had failed

### Requirement: Async ports
Every port that performs I/O SHALL be asynchronous with no synchronous twin, except the methods of a connector kind, which are plain functions that the base runs in a thread. Unit bodies SHALL be hashed without being held whole in memory.

#### Scenario: A large body
- **WHEN** a unit body larger than the in-memory threshold is fetched
- **THEN** it is hashed and stored without being held whole in memory
