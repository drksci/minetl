## MODIFIED Requirements

### Requirement: Key spaces are in one order
Each key space SHALL have one line in the catalogue, naming the one source that is its own. A new key space SHALL be added at the end. From the first publication of the unify layer on, no line SHALL move or be removed.

#### Scenario: A source is added
- **WHEN** a mapping brings a new key space
- **THEN** its line is the last, and every earlier line is where it was

#### Scenario: A key space with no line
- **WHEN** a mapping names a key space the catalogue does not list
- **THEN** loading fails and names it
