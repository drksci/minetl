# Spec Delta

## Purpose

Defines how data and facets are published to a store so that readers only ever see a complete version,
whatever crashes or concurrent runners occur.

## ADDED Requirements

### Requirement: One visible change per run
A run SHALL make its facets, cards and `manifest.json` visible in one commit per dataset, and the manifest MUST list exactly the facet files of that commit.

#### Scenario: Crash before the facets commit
- **WHEN** a run is killed after uploading files and before the facets commit
- **THEN** a reader still sees the previous commit and the next run makes exactly one new one

### Requirement: Publish check
A commit SHALL succeed only if the store's head is the one the run planned against; otherwise the run SHALL re-plan from the new head.

#### Scenario: A stale runner
- **WHEN** two runs plan from the same head and one commits first
- **THEN** the second commit is refused and nothing of it becomes visible

### Requirement: Durable before deleted
A local copy of content SHALL be deleted only after that content is in a commit, and add-only content MAY be committed in batches during a run.

#### Scenario: Crash during a fetch
- **WHEN** a run is killed between two data commits
- **THEN** the next run fetches only the units that were not in a data commit

### Requirement: Idempotent publishing
A run over unchanged inputs SHALL create no commit.

#### Scenario: Second run
- **WHEN** a run is repeated over unchanged inputs
- **THEN** the store's head is unchanged after the second run

### Requirement: Loadable by name
Each published facet SHALL be listed in the dataset card with a viewer configuration covering its files.

#### Scenario: Loading a facet
- **WHEN** a reader loads the configuration `site` of the facets dataset
- **THEN** they receive the `site` rows
