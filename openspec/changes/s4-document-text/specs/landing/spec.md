# Spec Delta

## ADDED Requirements

### Requirement: Files resources
A source resource of kind `files` SHALL have each file fetched as one unit, stored once by SHA-256 as a blob, and described by a blob row giving its measured media type, origin URL, unit and storage mode.

#### Scenario: A report PDF
- **WHEN** a report with one PDF is fetched
- **THEN** one blob exists under its SHA-256 and one blob row names its media type as `application/pdf`

#### Scenario: Reference storage
- **WHEN** a source's storage mode is `reference`
- **THEN** the blob row is written and the bytes are not kept after the run

### Requirement: Companion resources
A resource MAY declare that it is the text of another resource (`text_of`), and landing SHALL then fetch the text file as its own unit and record which document file it belongs to.

#### Scenario: An OCR extract beside a report
- **WHEN** a report offers a PDF and a publisher's text extract
- **THEN** both are stored as blobs and the text blob's row names the PDF it is the text of

### Requirement: Collections are landed in batches
A source that is many files SHALL be listed from tables already stored, fetched in batches bounded by bytes, and recorded as one delta snapshot a batch, the source holding the union along the chain.

#### Scenario: A killed pass
- **WHEN** a pass is killed inside a batch and run again
- **THEN** only files of uncommitted batches are fetched

#### Scenario: A second run
- **WHEN** no listed file has a new change marker
- **THEN** nothing is fetched and no snapshot is written

#### Scenario: A changed file
- **WHEN** a file's change marker differs from the one held
- **THEN** it is fetched into a later delta and a later table part, and earlier parts are unchanged

### Requirement: Bodies are kept as served
The bytes stored for a file SHALL be the bytes the publisher served, whether or not they can be read.

#### Scenario: An unreadable Word file
- **WHEN** a fetched Word file is not a readable document
- **THEN** its bytes are stored and its row says `invalid`
