## ADDED Requirements

### Requirement: A source can be taken down
`withdraw <source> --reason <text> --confirm` SHALL remove a source's raw files, tables, snapshots, card and facet partitions from both public datasets, and SHALL replace the tables made from several sources by ones made without it. It SHALL make at most one commit to each dataset, whose message holds the reason. The local store SHALL keep the source's files.

#### Scenario: A publisher objects
- **WHEN** a source that is marked is withdrawn
- **THEN** each dataset has one new commit with the reason, no file of the source is in either, and no shared table names it but the catalogue and the run history

#### Scenario: Nothing is left
- **WHEN** the command is run again
- **THEN** no commit is made

### Requirement: Nothing is removed unless it is confirmed
Without `--confirm` the command SHALL say how many files of each dataset would go, their bytes and folders, and that earlier commits still hold them, and SHALL change nothing, neither in a dataset nor in the store.

#### Scenario: A look first
- **WHEN** the command is run without `--confirm`
- **THEN** counts and folders are printed and both datasets and the store are as they were

### Requirement: A source is marked before it is taken down
The command SHALL refuse a source whose entry does not say both `redistribute: no` and `not_filled: terms`, one that is not in the catalogue, and one that lists the files of another source that is not withdrawn. No run SHALL publish anything of a source marked so, or make a shared table from what is stored of it.

#### Scenario: Not marked
- **WHEN** the entry lacks either mark
- **THEN** the command fails, names both marks and changes nothing

#### Scenario: The next run
- **WHEN** a source was withdrawn and `run` is run with its files still in the store
- **THEN** none of them is published and the other sources are

### Requirement: Nothing of another source goes
The command SHALL refuse, with neither dataset changed, when the store lacks a published snapshot or facet partition of another source or holds another version of the partition, and when a site would go that the source does not name. The preview SHALL give the same refusal, and SHALL say how many sites no other source names.

#### Scenario: A partial or older store
- **WHEN** the store lacks a source that is published, or has other statements of it
- **THEN** the command refuses and names a file of that source, with and without `--confirm`

#### Scenario: A site of another source
- **WHEN** a published site that would go names only other sources
- **THEN** the command refuses and neither dataset changes

### Requirement: No record names a missing file
The facets dataset SHALL be committed before the source dataset. When the shared tables cannot be made without the source, the command SHALL refuse with neither dataset changed.

#### Scenario: Stopped between the two
- **WHEN** the commit to the source dataset fails
- **THEN** its files are all still there, no shared table names the source, and running the command again removes them

#### Scenario: Nothing to make the sites from
- **WHEN** the source is the only one with a mapping
- **THEN** the command refuses and neither dataset changes
