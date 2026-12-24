# landing

## MODIFIED Requirements

### Requirement: A run can stop before publishing
`run --no-publish` SHALL fetch what is due, store it and decode it, and SHALL build no facet. It MUST NOT change a published dataset, and SHALL read one only for a stored file that was cleared here. It SHALL need no token, and SHALL say in its summary that nothing was published. The next ordinary run SHALL publish what waits, as if every run had been an ordinary one, and SHALL NOT fetch it again.

#### Scenario: Stored and not published
- **WHEN** a source is due and `run --no-publish` is started without a token
- **THEN** its bodies, snapshot and tables are in the store, no facet is built, and no dataset is asked for anything

#### Scenario: The next ordinary run
- **WHEN** an ordinary run follows
- **THEN** both datasets hold what they would hold after ordinary runs alone, and the source is not requested again

#### Scenario: A source that could not be published before
- **WHEN** the last publishing of a source failed and `run --no-publish` is started
- **THEN** `status` goes on saying that it failed

#### Scenario: A collection ordered by a facet
- **WHEN** a collection is ordered by a facet that has not been built
- **THEN** it waits, and is fetched by an ordinary run

#### Scenario: A held source
- **WHEN** a source is held because a column that a facet reads is gone, and `run --no-publish --accept` names it
- **THEN** it stays held, until an ordinary run accepts it

#### Scenario: A damaged file
- **WHEN** a stored file of a collection is damaged and `run --no-publish` is started
- **THEN** `status` goes on saying that the source needs a person

### Requirement: The Hub cannot be reached
A connection to the Hub that fails or times out SHALL be `transient`, for a read and for a write, and SHALL NOT be taken for the fault of one source, unless a later commit of the same run gets through. A run SHALL go on without it: the publishers that are due are asked, what is stored waits, and one row SHALL say why nothing was sent.

#### Scenario: No connection while publishing
- **WHEN** the Hub cannot be reached
- **THEN** the row's error class is `transient`, and the next run tries again

#### Scenario: Away for a day
- **WHEN** two sources are live, and the Hub gives no answer or a server error to every run for over a day
- **THEN** neither source is said to fail, and `status` says that publishing waits and needs a person

#### Scenario: Commits fail while reads work
- **WHEN** every commit of a run is answered with a server error or not at all
- **THEN** the sources wait and none is said to fail

## ADDED Requirements

### Requirement: A source that the Hub never takes
When a commit gets no answer or a server error, the run SHALL try the next one. When a later commit gets through, the failure SHALL be put down to the sources of the failed one; when the next fails too, the Hub SHALL be taken to be away. A row that says that sources wait SHALL name them when they are three or fewer.

#### Scenario: One of six
- **WHEN** six sources go in a commit each, and the Hub never answers the commit of the first
- **THEN** the other five and the facets are published, and what is said names the first

### Requirement: A fetch that gets nothing is failing
A fetch that reaches the time cap SHALL go on in the next run when it received anything. When it received nothing it SHALL be a failed attempt: it is waited for as any failure is, and `status` SHALL say so.

#### Scenario: A server that hangs
- **WHEN** a server gives no answer before the time cap in four runs, a day apart
- **THEN** `status` says that the source is failing and needs a person

### Requirement: A wrong clock stops no source
A source whose last run row is from a time that has not come SHALL be due.

#### Scenario: The clock was ten years ahead
- **WHEN** a source was fetched while the clock was ten years ahead, and the clock is right again
- **THEN** the next run asks for it
