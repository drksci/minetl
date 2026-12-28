## ADDED Requirements

### Requirement: An answer cut short is never taken for the whole
Where a publisher states the length of an answer, a body that ends before that length SHALL be a transient failure, however it is read: whole, under a size cap, as a byte range or into a file. It SHALL be retried as any transient failure and MUST NOT be stored or decoded.

#### Scenario: A capped answer stops part-way
- **WHEN** a body is asked for under a size cap, the publisher states 1,200 bytes, and the connection ends after 400
- **THEN** the request is sent again, and when every try ends the same way the fetch fails as transient and nothing is stored

#### Scenario: A capped answer arrives whole
- **WHEN** a body is asked for under a size cap and every byte the publisher stated arrives
- **THEN** it is returned as served

### Requirement: Stored bodies are judged without holding them all
When the stored bodies of a source are judged after a decode failed, a readable body of rows SHALL be kept in memory only where the source has a part that is judged beside its rows. A source of rows alone SHALL hold no more than the body being judged and the one before it.

#### Scenario: Many pages of rows
- **WHEN** a source of six pages of rows and no other part is judged
- **THEN** at most two of its bodies are in memory at once, and what is set aside is the same as before
