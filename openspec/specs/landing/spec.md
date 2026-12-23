# landing Specification

## Purpose

Defines how a source is checked and fetched, how its responses are stored exactly as served, and when they are decoded
into its own tables, so that every later step works from stored bytes and never from the publisher.

## Requirements

### Requirement: Raw before snapshot
A snapshot SHALL be written last, after every body it names is stored, and a fetch that fails SHALL leave the previous snapshot current. Bodies SHALL wait in scratch until the fetch, or a collection's batch, is complete; a crash while storing them leaves at most files no snapshot names. Pages already received MAY be kept in the work folder for the next attempt.

#### Scenario: Failure part-way through
- **WHEN** a fetch stops after some of its pages
- **THEN** the store has no new snapshot, and the next attempt does not ask again for the pages kept

### Requirement: Unchanged sources are not fetched
`land` SHALL keep the latest whole snapshot without fetching when the publisher's watermark is strong (an ETag or
content hash, or the publisher's own edit stamp), equals the watermark of the last whole fetch, and that fetch asked
for the same thing, as the run history records it. A weak watermark, such as a row count or an answer with no stamp,
SHALL NOT skip a fetch, and neither SHALL a fetch 30 days old or more.

#### Scenario: Unchanged edit date
- **WHEN** a source is landed again and its strong watermark is unchanged
- **THEN** no unit is requested and the snapshot is the same

#### Scenario: Stuck watermark
- **WHEN** the last whole fetch is 30 days old and the watermark is unchanged
- **THEN** the source is fetched in full, and runs that skipped have not renewed that age

#### Scenario: History lost
- **WHEN** the run history holds no whole fetch of the source
- **THEN** the source is fetched in full and the run does not fail

### Requirement: Stable unit keys
A page of a table source SHALL be keyed by its table, part and place in the listing, and a file of a collection by the publisher's file id. Listing an unchanged source twice SHALL give the same keys in the same order. Records added at the end SHALL change at most two existing pages; records added elsewhere, or a page halved after a failure, MAY change every later page.

#### Scenario: Records are added at the end
- **WHEN** a source is landed again with records added at its end
- **THEN** every earlier key remains and at most two of the earlier pages have new content

### Requirement: Polite and bounded fetching
The requests of one source to a host SHALL be a pause apart, and one run SHALL fetch one source at a time from a host. A transient failure SHALL be retried with backoff. A refusal SHALL NOT be retried: the access ladder of D83 is followed. A block stands unless the owner decided otherwise for that source (D175).

#### Scenario: Transient failure
- **WHEN** a request returns 503, then 504, then 200
- **THEN** the body is returned once, after a longer wait each time

#### Scenario: Refusal
- **WHEN** a request returns 401, 403 or 451
- **THEN** the same request is not sent again

### Requirement: Large bodies are streamed
A file download SHALL be hashed and stored in pieces and never held whole in memory, and SHALL fail with a `resource` error when the source's scratch cap would be passed. A page of a paged source MAY be held in memory.

#### Scenario: A large body
- **WHEN** a file larger than the read size is downloaded
- **THEN** it is read in pieces and its hash is that of the whole

#### Scenario: Over the scratch cap
- **WHEN** a source's bodies would pass its scratch cap
- **THEN** the fetch fails as `resource` and no snapshot is written

### Requirement: Unchanged tables are not decoded again
A run over a source whose snapshot, catalogue entry and decoder version are unchanged SHALL decode nothing and write no table. When a source fetched whole has a new snapshot, its tables SHALL, once decoded, hold the rows of that snapshot only, and the earlier snapshots and their bodies SHALL be kept. Units in quarantine MAY be tried again.

#### Scenario: Second run
- **WHEN** `run` is started twice over an unchanged source
- **THEN** the second run calls no decoder, also when the engine's state was deleted between them
