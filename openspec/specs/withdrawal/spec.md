# withdrawal Specification

## Purpose

Taking one source out of the public datasets when its publisher objects or its licence requires it, without touching any
other source's files.

## Requirements

### Requirement: A source can be taken down
`withdraw <source> --reason <text> --confirm` SHALL delete from both public datasets every file whose path is of that source: raw files, packs, tables, snapshots, its card in the source dataset and its partitions of the shared tables. It SHALL make at most one commit to each, with the reason as its message, and read only the datasets and the catalogue. That commit SHALL also take the source out of the published README's `configs` and the manifest, and SHALL write nothing else.

#### Scenario: A publisher objects
- **WHEN** a source that is marked is withdrawn
- **THEN** each dataset has one new commit with the reason, no file of the source is in either, and every other file but the README and the manifest is as it was

#### Scenario: The first source of the list
- **WHEN** the source whose tables the README names first is withdrawn
- **THEN** every table that the README still names has its files, the others load with `datasets`, and `verify` passes

#### Scenario: A source whose name begins the same
- **WHEN** `au_qld_a` is withdrawn and `au_qld_a_more` is published
- **THEN** no file of `au_qld_a_more` goes

#### Scenario: Another writer
- **WHEN** a dataset gets a commit while the command works
- **THEN** its files are read again, what goes is worked out again, and what the other commit wrote for other sources stays

#### Scenario: Never published
- **WHEN** no file of the source is public
- **THEN** the command says so and makes no commit

### Requirement: Nothing is removed unless it is confirmed
Without `--confirm` the command SHALL say, for each dataset, how many files would go, their bytes and their folders, and SHALL change nothing. It SHALL find them with the code that `--confirm` uses.

#### Scenario: A look first
- **WHEN** the command is run without `--confirm`, and then with it
- **THEN** the first changes nothing, and the second removes the files that the first counted

### Requirement: A source is marked before it is taken down
The command SHALL refuse a source whose entry does not say both `redistribute: no` and `not_filled: terms`. It SHALL refuse a listing while the source of the files it lists is not marked, and SHALL take both in the same commits when it is.

#### Scenario: Not marked
- **WHEN** the entry lacks either mark, or there is no entry
- **THEN** the command fails, names both marks and changes nothing

#### Scenario: A listing and its files
- **WHEN** both are marked and the listing is withdrawn
- **THEN** the files of both go, in one commit to each dataset

### Requirement: It says what is gone and what is left
The command SHALL end by reading both datasets again and saying how many files are gone and how many are left. While a marked source has public files, `status` and `run` SHALL say that its withdrawal is not finished and give the command, and running that SHALL finish it.

#### Scenario: Stopped between the two commits
- **WHEN** the second commit fails
- **THEN** the command fails and says to run it again, `status` and `run` say the withdrawal is not finished, and running it again removes the rest

### Requirement: The next run makes the shared tables without it
`run` SHALL publish nothing of a marked source and SHALL make the shared tables without it, also when no other source has a mapping. Sites that only marked sources named SHALL NOT count towards the hold on lost sites, and a site that others name SHALL keep a redirect from its old id. `run` SHALL leave the public files of a marked source where they are. The command SHALL say that the shared tables hold the source's facts until then.

#### Scenario: The next run
- **WHEN** two sources were marked and `run` is run with their files still in the store
- **THEN** the shared tables no longer draw on either and nothing is held

#### Scenario: The source that gave the ids
- **WHEN** the source whose records gave sites their ids is withdrawn, and two others name those sites
- **THEN** the next run publishes the sites, each old id leads to the new one, and nothing is held

#### Scenario: Marked while a run is sending
- **WHEN** a source is marked and withdrawn while a run is publishing
- **THEN** that run does not publish it again

#### Scenario: Run before the withdrawal
- **WHEN** `run` is run after a source was marked and before it was withdrawn
- **THEN** its own files are still public, and `withdraw` removes them

#### Scenario: The last source with a mapping
- **WHEN** the only source with a mapping is withdrawn and `run` is run
- **THEN** the shared tables are published without a row of it
