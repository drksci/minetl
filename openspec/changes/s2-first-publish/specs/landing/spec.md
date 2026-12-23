# Spec Delta

## ADDED Requirements

### Requirement: Bounded scratch
Local scratch use MUST stay under a configured cap, with fetching waiting when the cap is near, and memory use MUST NOT grow with the number of units.

#### Scenario: Scratch cap smaller than the data
- **WHEN** a run fetches a source with a scratch cap smaller than the source's total size
- **THEN** the run succeeds and scratch use never exceeds the cap

#### Scenario: Disk returns to its starting size
- **WHEN** a run completes
- **THEN** the work directory holds engine state only

#### Scenario: Memory stays flat
- **WHEN** the number of units is multiplied by ten
- **THEN** peak memory grows by less than 20 percent
