# Spec Delta

## ADDED Requirements

### Requirement: A large area is chosen in slices
The choice of shown values SHALL hold at most a set number of things at a time, taking a larger area in slices by thing, and the files of the area SHALL be the same as if it had been chosen at once.

#### Scenario: An area over the limit
- **WHEN** an area holds more things than one slice may
- **THEN** it is chosen in slices, one after another, and published as that area's files

#### Scenario: The same rows either way
- **WHEN** an area is chosen in one slice and in several
- **THEN** its `cell` rows and its kinds' rows are the same
