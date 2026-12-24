## MODIFIED Requirements

### Requirement: Whole sources and collections fail differently
A source of tables SHALL give no snapshot unless every unit arrived. In a collection a file that fails SHALL be left out
and recorded with its error class. A run that got none of the files it asked for SHALL have failed, unless the
collection holds files and all it asked for are gone (404 or 410). A run that has not failed SHALL carry the class and
the files it missed. A host that keeps refusing or failing SHALL be asked for nothing more in that run.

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
- **WHEN** a run of a collection that holds nothing asks for two files, and both are gone at the publisher
- **THEN** its row is `failed` with the class of that failure, and the source is tried less and less often

#### Scenario: Some files fail
- **WHEN** one of the two arrives
- **THEN** the row is `ok`, has the class of the other's failure, and `status` says that one file failed

#### Scenario: Only gone files are left
- **WHEN** a collection holds files, and the publisher answers 404 or 410 for every other one it lists
- **THEN** its row is `ok` with their count and class, `status` shows the count, no person is needed, and it is asked again at its cadence
