# Spec Delta

## Purpose

Defines how every connector kind is proven from recorded answers of a real publisher, through the production code path
and with no network.

## MODIFIED Requirements

### Requirement: A pin is a landing root
A pin SHALL be the answers that one `check` of a real source received, as served, recorded by `check --record` through the production client, with the entry's settings and what the tables came to. Each kind SHALL have one, in `tests/pins/<kind>/`, of at most 1 MB. It is not a landing root: a landing root holds the stored units, and cannot prove the listing or the change marker.

#### Scenario: Recording a pin
- **WHEN** `check <source> --record <folder>` is run on a source that works
- **THEN** the folder holds the answers and `pin.json`, and only counts are printed

#### Scenario: A source that fails
- **WHEN** the check fails
- **THEN** no pin is written

### Requirement: Replay without a network
The adapter contract suite SHALL run every registered kind on its pin: listing, landing, decoding and `check`, through the production code with a transport that answers only from the pin. A request that is not in the pin SHALL fail the test and name the host.

#### Scenario: Code attempts a request during replay
- **WHEN** a connector makes a request the pin does not hold
- **THEN** the replay fails and names the host

#### Scenario: A kind without a pin
- **WHEN** a kind is registered and `tests/pins` has no folder for it
- **THEN** the suite fails and names the kind, unless the kind is listed with the reason no publisher could be recorded, in which case the suite runs it on a written body

### Requirement: Expectations are not edited to pass
A pin SHALL state the tables it decodes to: each table's columns and types, its row count and a hash of its content. They SHALL change only by recording again, in a pull request that says why the output changed.

#### Scenario: Output drifts
- **WHEN** a code change alters a table decoded from a pin
- **THEN** the replay test fails and names the table and what differs
