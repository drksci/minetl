# Spec Delta

## MODIFIED Requirements

### Requirement: Replay without a network
The adapter contract suite SHALL run every registered kind on its pin: listing, landing, decoding and `check`, through the production code with a transport that answers only from the pin. A request that is not in the pin SHALL fail the test and name the host. A collection has no pin, because it is listed from another source's stored tables, which a pin does not hold: the suite SHALL run it on a written listing and a written file, and `check --record` SHALL say so and write nothing.

#### Scenario: Code attempts a request during replay
- **WHEN** a connector makes a request the pin does not hold
- **THEN** the replay fails and names the host

#### Scenario: A kind without a pin
- **WHEN** a kind is registered and `tests/pins` has no folder for it
- **THEN** the suite fails and names the kind, unless the kind is listed with the reason no publisher could be recorded, in which case the suite runs it on a written body

#### Scenario: A pin of a collection
- **WHEN** `check --record` is run on an entry of kind `ckan_files`
- **THEN** it says that a collection has no pin, and no folder is written
