# Spec Delta

## Purpose

Defines how data and editions are published to a store so that readers only ever see a complete edition,
whatever crashes or concurrent runners occur.

## ADDED Requirements

### Requirement: One visible change per run
A run SHALL make its facets, cards, edition manifest and `current.json` visible in one commit per dataset, and `current.json` MUST never name an edition whose files are not all present.

#### Scenario: Crash before the edition commit
- **WHEN** a run is killed after uploading files and before the edition commit
- **THEN** `current.json` still names the previous edition and the next run publishes exactly one new edition

### Requirement: Publish check
An edition commit SHALL succeed only if the store's head is the one the run planned against; otherwise the run SHALL re-plan from the new head.

#### Scenario: A stale runner
- **WHEN** two runs plan from the same head and one commits first
- **THEN** the second commit is refused and nothing of it becomes visible

### Requirement: Durable before deleted
A local copy of content SHALL be deleted only after that content is in a commit, and add-only content MAY be committed in batches during a run.

#### Scenario: Crash during a fetch
- **WHEN** a run is killed between two data commits
- **THEN** the next run fetches only the units that were not in a data commit

### Requirement: Idempotent publishing
A run over unchanged inputs SHALL create no commit and no edition.

#### Scenario: Second run
- **WHEN** the same pin is run twice
- **THEN** the store's head is unchanged after the second run

### Requirement: Loadable by name
Each published facet SHALL be listed in the dataset card with a viewer configuration covering its current files only.

#### Scenario: Loading a facet
- **WHEN** a reader loads the configuration `site` of the facets dataset
- **THEN** they receive the current `site` rows and no history rows
