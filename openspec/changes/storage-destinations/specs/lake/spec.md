# lake

## Purpose

Defines the lake, the place the two datasets are published to, and what a reader and a run can rely on wherever that is.

## ADDED Requirements

### Requirement: The lake is a setting
A run SHALL publish both datasets to the one lake that its setting names: a Hugging Face owner (`hf://datasets/<owner>`), a folder (`file:///…`) or an S3 bucket (`s3://<bucket>/<prefix>`). With no setting it SHALL be `hf://datasets/drksci`.

#### Scenario: No setting
- **WHEN** `run` is started with no lake set
- **THEN** it publishes to `drksci/minetl-source` and `drksci/minetl-facets` on Hugging Face

#### Scenario: A folder
- **WHEN** the lake is `file:///data/public`
- **THEN** the datasets are in `/data/public/minetl-source` and `/data/public/minetl-facets`, and no request goes to Hugging Face to publish or to read them back

#### Scenario: An address that cannot be used
- **WHEN** the address has another scheme, or a user part, query or fragment, or is a folder inside the store or around it
- **THEN** the command refuses before any request or write, and does not repeat an address that may hold a credential

### Requirement: Hugging Face is published as before
The setting SHALL change no path, file, commit message or card that is published on Hugging Face. The new option in the list of commands of `docs.json` is the one exception.

#### Scenario: The same store, before and after
- **WHEN** the same store is published to Hugging Face by the code before this change and after it
- **THEN** the datasets have the same paths and the same bytes, `docs.json` excepted

### Requirement: A reader never gets half a change
On every lake a commit SHALL become visible whole or not at all. In a folder or bucket one file, `index.parquet`, SHALL say which object holds each path of the dataset, and SHALL be replaced only after every object it names is there.

#### Scenario: A reader during a commit
- **WHEN** a reader has read the index and a run then commits
- **THEN** the objects the reader was given hold the bytes of the commit it read, or are reported missing; they never hold other bytes

#### Scenario: A run killed while it publishes
- **WHEN** a run ends after it stored some objects and before it replaced the index
- **THEN** a reader sees the commit before, whole, and the next run sends only what is missing

### Requirement: Two writers never overwrite each other
On every lake a commit SHALL fail when the dataset has changed since the run read it, and SHALL then have changed nothing that a reader sees.

#### Scenario: Another writer was first
- **WHEN** two runs read the same commit and both publish
- **THEN** the first commit stands, and the second run reads the dataset again and plans what is left

#### Scenario: The answer to a commit is lost
- **WHEN** a bucket replaced the index and its answer did not arrive
- **THEN** the run finds its own commit there and counts it as made

### Requirement: Tables in a folder or bucket can be found and read
The index SHALL be a Parquet table with the columns `path`, `object`, `byte_count` and `sha256`, where `path` is the path the file has on Hugging Face. The top of each dataset SHALL hold a `README.md` that says how to read it.

#### Scenario: One table
- **WHEN** a reader runs the query of a table's card as it is printed, in the dataset's folder
- **THEN** it returns the rows of that table and of no other

#### Scenario: The commit that was read
- **WHEN** a reader wants to cite what they read from a folder or bucket
- **THEN** the card says how to print the commit id, which the index holds

### Requirement: Cards give the links and queries of their lake
Every card SHALL take its links, its sample query and its text on versions from the lake it is published to, and SHALL name no address of another as the place of its own data.

#### Scenario: A card in a bucket
- **WHEN** a card is published to `s3://bucket/open`
- **THEN** its query reads `s3://bucket/open/…`, and it offers no Hugging Face call to load that data

#### Scenario: A card in a folder
- **WHEN** a card is published to a folder
- **THEN** its query works in the dataset's folder wherever that is moved, and the card holds no path of the machine

### Requirement: Cleared raw files are read back from the lake
A raw file that was cleared from the store SHALL be read from the source dataset at the lake, and SHALL be refused when its hash is not the one the snapshot records.

#### Scenario: Decoding a cleared source
- **WHEN** a source whose raw files were cleared is decoded again
- **THEN** its tables are the same as before, on each kind of lake

#### Scenario: Altered bytes
- **WHEN** the published copy of a raw file has other bytes than its hash
- **THEN** the source fails and no table of it is replaced

### Requirement: A snapshot is not published without its files
A source SHALL NOT be sent when a snapshot to be sent names a raw file that neither the store nor the lake holds.

#### Scenario: The lake was changed after files were cleared
- **WHEN** raw files of a source were cleared and the setting then names a lake that lacks them
- **THEN** nothing of that source is sent, and its message gives the number of files and how to put them back

### Requirement: Checks work on every lake
`verify`, `status` and `run --rehearse` SHALL work with every lake. A rehearsal SHALL need no credential and SHALL write nothing to the lake.

#### Scenario: Verify a bucket
- **WHEN** `verify` reads a source from a bucket
- **THEN** it compares every body and table with the store, and says whether it read with a key or without

#### Scenario: Rehearse for a bucket
- **WHEN** `run --rehearse` is started with an S3 lake and no key
- **THEN** it publishes into a temporary folder with the links of the bucket, reads it back and removes it

### Requirement: Credentials stay in the environment
Credentials SHALL come only from the environment, and SHALL appear in no output, log, run history or published file. A run that needs one that is not set SHALL stop before any request and name the variable.

#### Scenario: A key is missing
- **WHEN** `run` is started with an S3 lake and `AWS_SECRET_ACCESS_KEY` is not set
- **THEN** it prints `AWS_SECRET_ACCESS_KEY is not set` and exits 2

#### Scenario: A key is refused
- **WHEN** the bucket refuses the key
- **THEN** publishing stops, the message says that the bucket refused the credential, and neither the key nor the bucket's answer is printed

### Requirement: A run deletes nothing from a bucket
A run SHALL NOT delete an object from an S3 bucket.

#### Scenario: A table is replaced
- **WHEN** a commit to a bucket replaces a table
- **THEN** the index names the new object, and the old object is still in the bucket

### Requirement: A takedown says what is left
`withdraw` SHALL take a source out of the datasets at any lake. Before it is confirmed it SHALL say which copies stay readable afterwards.

#### Scenario: A source is withdrawn from a bucket
- **WHEN** `withdraw` is run for a source at an S3 lake
- **THEN** the index names none of its files, and the command lists the objects that are still in the bucket and does not delete them
