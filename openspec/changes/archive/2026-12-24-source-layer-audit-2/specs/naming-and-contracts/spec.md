# Spec Delta

## ADDED Requirements

### Requirement: Resources and file formats are named in the runner
In `runner`, the name of a resource and the format of a file SHALL NOT be a bare string in a call's argument or a dictionary's value. A string that is right as it stands SHALL be listed in the test with its reason.

#### Scenario: A resource or a format is planted
- **WHEN** a module of `runner` passes `"documents"` to a call, or has `{"format": "csv"}`
- **THEN** the fast test fails and names the place
