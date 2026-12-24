# Spec Delta

## ADDED Requirements

### Requirement: A damaged body is never stored
Each waiting body SHALL be hashed as it is stored. When its bytes are not those that were received, nothing of the snapshot SHALL be written, the body SHALL be removed, and its unit alone SHALL be fetched again.

#### Scenario: One byte changed before the commit
- **WHEN** a run is ended before its commit, one byte of a waiting body changes, and the source is run again
- **THEN** that unit and no other is requested, and every body of the snapshot has the hash that is recorded

#### Scenario: A file of a collection
- **WHEN** the damaged body is a file of a collection
- **THEN** the other files of its batch are committed, and that file is fetched again in the same run

### Requirement: Only the current fetch waits in scratch
Before a source is fetched, every waiting body that no record of this fetch names SHALL be removed. What an earlier fetch left MUST NOT count against the scratch cap.

#### Scenario: The publisher's data changed between two failed fetches
- **WHEN** a fetch fails before its commit, the change marker changes, and the source is fetched again with a cap that holds one fetch
- **THEN** the second fetch is not refused for want of scratch

### Requirement: A state that cannot be used costs its own source
Engine state that a killed process had open SHALL be tried in another process before it is used. It SHALL be discarded when that process does not end in order, when LMDB reports damage, or when two processes in a row ended while they had it open and nothing was finished in between. It SHALL NOT be discarded for a kill alone.

#### Scenario: A real kill
- **WHEN** a run is killed during a fetch and started again
- **THEN** the finished units are not requested again

#### Scenario: Overwritten pages
- **WHEN** the pages of one source's state were overwritten and a process was ended by them
- **THEN** the next run fetches that source again, asks for nothing of the other sources, and ends in order

#### Scenario: A spoiled page that the trial does not see
- **WHEN** a state is damaged between two runs in a page that the trial cannot read
- **THEN** at most two runs are ended by it, and the third discards the state and fetches the source again

#### Scenario: Killed again and again with progress
- **WHEN** each of several runs is killed after it finished one more page
- **THEN** no finished page is requested again

### Requirement: Landing by hand and a run exclude each other
`land` SHALL take the lock of the store that `run` takes, and SHALL ask for nothing while another holds it.

#### Scenario: A run is working
- **WHEN** `land` is started while `run` works on the store
- **THEN** it says so, and sends no request

## MODIFIED Requirements

### Requirement: Bodies are stored once, as served
A body SHALL be stored with the bytes served, under their SHA-256, and reading it SHALL check that hash. One of 8 MB or more is a file named by its hash; smaller ones are rows of the snapshot's pack. A body an earlier snapshot holds SHALL NOT be stored again, and a stored file SHALL NOT be overwritten, except that one found not to match its hash MAY be replaced by bytes that do. A local copy MAY be removed once the published dataset is confirmed to hold it.

#### Scenario: The same body arrives twice
- **WHEN** two units return identical bytes
- **THEN** one body is stored and both unit records point to it

#### Scenario: A damaged stored body
- **WHEN** a byte of a stored body changed, a reader found it, and the next fetch is served the same bytes
- **THEN** its file, or its pack, is again what it was byte for byte, no other file is written, and the snapshot is the same

#### Scenario: A pack that cannot be made again
- **WHEN** a body of a damaged pack is no longer served
- **THEN** the others are stored in the next snapshot's pack, and a reader of the earlier snapshot is given them from there

#### Scenario: A healthy store
- **WHEN** a fetch is served the bytes that are stored, and no reader found damage
- **THEN** no stored file is written, and none is read to look for damage

### Requirement: An empty listing removes nothing
A listing of no units, for a source whose last whole snapshot had some, SHALL fail before anything is mounted, unless a person has accepted the drop. No record and no waiting body SHALL be removed by it. A listing that is shorter and not empty SHALL be fetched, and whether its snapshot is taken is decided as for any whole fetch.

#### Scenario: Nothing listed
- **WHEN** a publisher answers a listing with no items and no error, and the last fetch had items
- **THEN** the source fails, no record and no waiting body is removed, and the previous snapshot stays current

#### Scenario: Fewer items
- **WHEN** the listing has some of the units of the last one
- **THEN** the units listed are fetched and the records of the others are removed from the work folder

### Requirement: A record without its body is not trusted
Before a snapshot is written, every unit of the fetch SHALL have a readable record that lists its bodies, none included, and each of them SHALL be waiting or stored. A unit whose record is missing or cannot be read, or whose body is missing, SHALL be fetched again, and no other unit for that reason.

#### Scenario: A body removed by hand
- **WHEN** a waiting body is deleted between two runs
- **THEN** the next run requests its unit and no other, and writes a snapshot in which every body can be read

#### Scenario: A record removed by hand
- **WHEN** a unit's record is deleted and its version is unchanged
- **THEN** the next run requests that unit and no other, and no snapshot is written without it

### Requirement: A killed fetch goes on
A run killed at any point SHALL cost, of the pages of a table and the files of a collection, at most the requests that were in flight: those finished before it are not requested again by the next run, for a source whose marker has not changed. Units of an unfinished fetch without a strong marker SHALL be used until 12 hours after the last of them was finished.

#### Scenario: Killed in the fourth page of five
- **WHEN** a run is killed while it fetches the fourth page and is started again
- **THEN** only the fourth and fifth pages are requested

#### Scenario: Killed before the commit
- **WHEN** a run is killed after the last page was finished and before the snapshot was written
- **THEN** the next run writes the snapshot and requests no page

#### Scenario: Killed in the first decode
- **WHEN** the first run of a source is killed after its snapshot was written and before its row in the run history
- **THEN** the next run requests no page

#### Scenario: Pages that are too old
- **WHEN** a source has a weak marker and the last page of its unfinished fetch was finished more than 12 hours ago
- **THEN** the next run requests every page

#### Scenario: A fetch longer than twelve hours
- **WHEN** a source has a weak marker, each run fetches some more of its pages, and the first is older than 12 hours
- **THEN** no finished page is requested again, and the fetch ends

#### Scenario: A file without a marker
- **WHEN** a file of a collection has no marker, waits to be committed, and was finished more than 12 hours ago
- **THEN** it is requested again

### Requirement: The time cap ends a fetch from inside
A source's time cap SHALL be applied to every request of the source, that of its marker and listing included, in one place, and an update MUST NOT be ended by cancelling it. Whether time is left SHALL be asked after the host's pause, just before a request is sent; the first request of a source is always sent. After the cap no further unit SHALL be requested, and finished units SHALL be kept for the next run.

#### Scenario: A hanging server
- **WHEN** a request is still waiting when the source's cap is reached
- **THEN** the update ends by itself as `transient`, no other unit of the source is requested, and other hosts are not held up

#### Scenario: The cap passes in the pause
- **WHEN** the cap passes while a request waits for its host's pause to end
- **THEN** the request is not sent

### Requirement: No unit is asked for twice at once
A source's engine state SHALL NOT be opened again, and its host SHALL NOT be given to another source, while a request of the source is in flight, that of its marker and listing included. This SHALL hold after the time cap and after a cancelled run.

#### Scenario: Opened again after a cancel
- **WHEN** a fetch is cancelled during a request and the source is started again in the same process
- **THEN** the publisher never has two requests of that source at the same time

#### Scenario: Cancelled during the marker
- **WHEN** a fetch is cancelled while its change marker is asked for
- **THEN** it ends only when that request has ended
