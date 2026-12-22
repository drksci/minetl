# Spec Delta

## Purpose

Defines how the pipeline is tested from recorded source data using the production code path, so tests
stay few, fast and honest.

## ADDED Requirements

### Requirement: A pin is a landing root
A pin SHALL be a landing root recorded from real publisher responses by the same `land` function that production uses, with an expectations file per facet.

#### Scenario: Recording a pin
- **WHEN** `minetl add au_qld_minocc --units 8` is run
- **THEN** `tests/pins/au_qld_minocc` contains landed units, a unit manifest and a snapshot in the layout of NAMING.md section 2, and only counts are printed

### Requirement: Replay without a network
Replaying a pin SHALL run landing, the engine and compaction with a transport that fails on any request.

#### Scenario: Code attempts a request during replay
- **WHEN** any component issues a network request during a replay
- **THEN** the replay fails and names the URL host

#### Scenario: The pinned sample
- **WHEN** the `au_qld_minocc` pin is replayed on the iMac
- **THEN** it completes within 10 seconds and its facets match the expectations file

### Requirement: Expectations are not edited to pass
Expectation files SHALL change only in a pull request that states why the expected output changed.

#### Scenario: Output drifts
- **WHEN** a code change alters the `site` rows produced from the pin
- **THEN** the replay test fails until the expectations are deliberately re-recorded
