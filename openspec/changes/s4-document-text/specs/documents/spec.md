# Spec Delta

## Purpose

Defines how a document's text is taken from the publisher's own text, and how chunks with exact token counts are
derived from it once and reused.

## ADDED Requirements

### Requirement: Text from the publisher's tier
Document text SHALL be taken from the publisher's text file where it passes a usability check, and each document SHALL record which tier supplied its text as `text_origin`, or why it has none.

#### Scenario: A report with a publisher extract
- **WHEN** a report has a usable publisher text file
- **THEN** its text comes from that file and `text_origin` is `publisher`

#### Scenario: No usable text
- **WHEN** a report has no publisher text, or its text fails the usability check
- **THEN** the document has no text and a missing reason of `pending`

### Requirement: One row a report
A report SHALL have at most one document row in the facet, whatever its parts, read from one Word file chosen from the publisher's listing: the OCR extract where there is one. A report with no Word file to fetch SHALL have a row with a missing reason of `pending`; a report whose Word file is still to be fetched SHALL have none. A document id and a chunk id SHALL each be one row of their facet.

#### Scenario: A report with appendices
- **WHEN** a report lists an OCR extract and other Word files
- **THEN** its one row holds the OCR extract's text

#### Scenario: No Word file
- **WHEN** a report's `Report_Main` is stored and it lists no Word file
- **THEN** its row has no text and a missing reason of `pending`

#### Scenario: A file fetched again
- **WHEN** a Word file the publisher changed arrives in a later part of the collection
- **THEN** the report's row and its chunks are in that part only, and only the earlier part that held the file is built again

### Requirement: A part is built from what it reads
A part of `document` SHALL be built again only when its own files, or the listing's rows of the reports in it, have changed.

#### Scenario: A new weekly listing
- **WHEN** the report source's listing changes for a report in one part
- **THEN** `read_text` is called for that part only and no other `document` file is written or uploaded

### Requirement: No column that is empty by design
A column of `document` SHALL be published only when a producer fills it from what the publisher states.

#### Scenario: Authors
- **WHEN** no producer reads an author
- **THEN** `document` has no `authors` column

### Requirement: Memory does not grow with the number of parts
A producer of this capability SHALL hold the stored text of one part at a time.

#### Scenario: Many parts
- **WHEN** the collection has many parts
- **THEN** each part is computed before the next one's text is read

### Requirement: Pages are never invented
A chunk SHALL name a page only when the tier that supplied its text gave the scan's page boundaries; otherwise its anchor SHALL be the document and a character span.

#### Scenario: A Word file's own numbering
- **WHEN** text is read from a publisher's Word file that has page breaks
- **THEN** its number is recorded as the page as numbered in that file, and it is not used as the scan's page

#### Scenario: Publisher text without page boundaries
- **WHEN** chunks are made from a text file that has no page boundaries
- **THEN** every such chunk has no page number and a span into the document text

### Requirement: No file opened after decode
No producer of this capability SHALL open a source file, and a run over unchanged inputs SHALL read no stored text.

#### Scenario: A downstream producer changes
- **WHEN** the version of `chunk_text` is bumped and the pipeline runs
- **THEN** only that producer and those that read its output run

### Requirement: Exact token counts
Each chunk SHALL record its token count as computed by a named tokenizer, and the count MUST equal a fresh count of the chunk text by that tokenizer.

#### Scenario: Recount
- **WHEN** every chunk of the fixtures is counted again with the tokenizer named on its row
- **THEN** every count matches and none is above the catalogue's target

### Requirement: Measured performance
A run over the stored reports SHALL be recorded with reports per second, chunks per second, peak memory and the share of documents with usable text.

#### Scenario: Measurement record
- **WHEN** the stored reports are run on the iMac
- **THEN** `MEASUREMENTS.md` gains a row with each of those numbers
