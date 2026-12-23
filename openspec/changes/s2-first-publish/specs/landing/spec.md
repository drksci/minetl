# Spec Delta

## ADDED Requirements

### Requirement: Bounded scratch
Local scratch use MUST stay under a configured cap for each source, a source that passes it SHALL fail as `resource` and publish nothing, and the work folder MUST hold only what a run can make again.

#### Scenario: A listing larger than the cap
- **WHEN** a run fetches a whole listing whose bodies pass the scratch cap
- **THEN** that source fails as `resource`, scratch use never exceeds the cap, nothing of it is published, and the other sources go on

#### Scenario: A collection larger than the cap
- **WHEN** a run fetches a collection whose files together pass the scratch cap
- **THEN** it commits a delta every 256 MB and scratch use never exceeds the cap

#### Scenario: The work folder is deleted
- **WHEN** the work folder is deleted after a run and `run` is started again
- **THEN** no source is fetched that was not due, and nothing is published again

### Requirement: Bounded memory
Peak memory MUST NOT grow with the number of sources, and a build that would pass half the machine's memory SHALL be refused before it starts.

#### Scenario: More sources
- **WHEN** the number of sources of the same size is multiplied by ten
- **THEN** the peak memory of fetching, decoding, building statements and publishing grows by less than 20 percent

#### Scenario: Too many statements for the machine
- **WHEN** the statements in the store would take more than half the machine's memory to join into sites
- **THEN** the build fails as `resource` before it reads them, the published facets stay as they were, and `status` says how much is needed
