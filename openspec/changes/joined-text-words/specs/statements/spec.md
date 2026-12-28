# Spec Delta

## ADDED Requirements

### Requirement: A text cut across rows is put together as it was
Where a publisher cuts a text across rows at a fixed width, a piece that fills the width SHALL be joined to the next with nothing between them, and a shorter piece with one space.

#### Scenario: A word cut in two
- **WHEN** a piece of the full width ends in the middle of a word
- **THEN** the joined text has the word whole

#### Scenario: A short piece
- **WHEN** a piece shorter than the width is followed by another
- **THEN** one space stands between them
