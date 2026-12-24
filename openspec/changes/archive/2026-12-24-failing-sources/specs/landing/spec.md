# Spec Delta

## ADDED Requirements

### Requirement: Where the paging of a WFS ends
A page that holds the features of the page before it SHALL be a changed shape, and the service SHALL NOT be asked for another. An entry MAY say `is_paged: false` for a service that gives every feature in one answer: it SHALL be asked once, and an answer that holds fewer features than matched, or exactly `page_size` and no total, SHALL be a changed shape. An answer with no body SHALL end the paging only after a page with fewer features than the first, and while no total says that more are owed.

#### Scenario: A service that ignores where a page starts
- **WHEN** the second page holds the same features as the first and only its time differs
- **THEN** the fetch ends as a changed shape after two requests, and the reason names `is_paged`

#### Scenario: An entry that says so
- **WHEN** the entry says `is_paged: false`
- **THEN** one page is asked for and the table holds its features

#### Scenario: No body past the last feature
- **WHEN** the first page holds 1,000 features, a later one 184, and the next answer has no body
- **THEN** the fetch ends and the table holds the features of the pages

#### Scenario: No body after a full page
- **WHEN** an answer has no body and the page before it was as long as the first
- **THEN** the fetch fails and the last good snapshot stays

### Requirement: A WFS fetch holds what the service counted
Pages that end, whatever ends them, with fewer features than the service's own count for the change marker SHALL be a changed shape. A count that is lower than what the pages hold SHALL NOT end the paging, since some services cap it.

#### Scenario: A page that wrongly says it is the last
- **WHEN** the service counts 62,409 features and a page says that 23,999 matched and ends there
- **THEN** the fetch is a changed shape, the reason says how many are owed, and the last good snapshot stays

#### Scenario: A capped count
- **WHEN** the service counts 1,000 and its pages go on past that
- **THEN** the paging goes on to its own end

### Requirement: The Hub cannot be reached
A connection to the Hub that fails or times out SHALL be `transient`, for a read and for a write, and SHALL NOT be taken for the fault of one source.

#### Scenario: No connection while publishing
- **WHEN** the Hub cannot be reached
- **THEN** the row's error class is `transient`, and the next run tries again
