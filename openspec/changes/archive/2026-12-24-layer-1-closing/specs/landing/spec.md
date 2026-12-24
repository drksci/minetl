## ADDED Requirements

### Requirement: A spoiled line or file costs itself
The run history and the log of probes SHALL be read a line at a time: a line that is not a row SHALL be left out, and
`status` and `run` SHALL say how many of the history's were. A source whose snapshot, entry or listing cannot be read
SHALL be shown as needing a person, and every other source SHALL be shown as if nothing were wrong.

#### Scenario: A line is spoiled
- **WHEN** a line of the run history is cut, is not text or has a time that is none
- **THEN** a run and `status` work from the other lines, and say that one was left out

#### Scenario: A snapshot is cut
- **WHEN** `status` or `run --dry-run` meets a snapshot that cannot be read
- **THEN** that source needs a person, and the lines of the others are as before

### Requirement: A damaged file of a collection is left out
A stored file of a collection that is damaged, and that no other place holds whole, SHALL be left out when its batch is
decoded, and the other files SHALL keep their rows. The source SHALL need a person, by the file's name, until the file
is fetched again or put back. The rows of a file that is whole again SHALL come back with no other step.

#### Scenario: The publisher no longer lists it
- **WHEN** one of three stored files is damaged and is not listed any more
- **THEN** the rows of the other two are there, and `status` names the third as needing a person

#### Scenario: It is put back
- **WHEN** a person puts the published copy of the file in its place
- **THEN** the next run decodes all three, and nobody is needed

### Requirement: An image states the entry's CRS
An image asked of a map service SHALL be stored only when the CRS its header states is the entry's.

#### Scenario: Another CRS
- **WHEN** an image has the size, bands and edges that were asked for, in another CRS
- **THEN** it is not stored, and that window alone has failed

### Requirement: Each cadence has its own period
A source SHALL be asked again after the period its entry's cadence names: every run, a day, a week, 30 days, half a year
or a year. One that is `one-off` or `frozen` SHALL be asked again only when a person names it in `run --accept`, or when
its entry asks the publisher for something else than its last fetch did. A cadence with no known period SHALL be asked
weekly.

#### Scenario: A yearly source
- **WHEN** a source whose cadence is `annual` was fetched 364 days ago
- **THEN** `run` asks its publisher for nothing, and a day later it is due

#### Scenario: A source that was published once
- **WHEN** the options of a `one-off` source that was fetched years ago are changed
- **THEN** the next run fetches it once, and a changed title alone fetches nothing

### Requirement: An entry has only the keys that are known
The rebuild SHALL refuse an entry with a key that is neither a setting nor one of the descriptive keys it lists, and
SHALL name the key and the one that may have been meant. The other entries SHALL be read as before.

#### Scenario: A misspelt setting
- **WHEN** an entry says `cadance: daily`
- **THEN** it is refused as having no such key, `cadence` is suggested, and no default is used in its place

## MODIFIED Requirements

### Requirement: Whole sources and collections fail differently
A source of tables SHALL give no snapshot unless every unit arrived. In a collection a file that fails SHALL be left out and recorded with its error class, also when the update itself reports no error. A run that
got none of the files it asked for SHALL have failed, with the class; one that got some SHALL keep its status and carry
the class and the files it missed. A host that keeps refusing or failing SHALL be asked for nothing more in that run.

#### Scenario: A page fails
- **WHEN** the third page of a table fails after its retries
- **THEN** no later page is requested, no snapshot is written, and the run row has the error class

#### Scenario: A file fails
- **WHEN** one file of a batch is gone at the publisher
- **THEN** the other files are committed and the run row names the one that failed

#### Scenario: The host refuses
- **WHEN** three files in a row are refused
- **THEN** no further request is made to that host in that run, and what was fetched is committed

#### Scenario: Every file fails
- **WHEN** a run asks for two files and both are gone at the publisher
- **THEN** its row is `failed` with the class of that failure, and the source is tried less and less often

#### Scenario: Some files fail
- **WHEN** one of the two arrives
- **THEN** the row is `ok`, has the class of the other's failure, and `status` says that one file failed

### Requirement: A record without its body is not trusted
Before a snapshot is written, every unit of the fetch SHALL have a readable record that lists its bodies, none included, and each of them SHALL be waiting or stored. A unit whose record is missing or cannot be read, or whose body is missing, SHALL be fetched again, and no other unit for that reason.

#### Scenario: A body removed by hand
- **WHEN** a waiting body is deleted between two runs
- **THEN** the next run requests its unit and no other, and writes a snapshot in which every body can be read

#### Scenario: A record removed by hand
- **WHEN** a unit's record is deleted and its version is unchanged
- **THEN** the next run requests that unit and no other, and no snapshot is written without it

#### Scenario: The record is spoiled
- **WHEN** the record of a finished unit is JSON but one of its values is not what it should be, such as its time
- **THEN** that unit is fetched again and no other
