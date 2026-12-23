# Spec Delta

## Purpose

Defines how a document's text is obtained from the cheapest trustworthy tier, and how pages, chunks,
exact token counts and embeddings are derived from it once and reused.

## ADDED Requirements

### Requirement: Text by tiers
Document text SHALL be taken from the publisher's text file, else the PDF's text layer, in that order, using the first that passes a usability check, and each page or document SHALL record which tier supplied it as `text_origin`.

#### Scenario: A report with a publisher extract
- **WHEN** a report has a usable publisher text file
- **THEN** its text comes from that file, `text_origin` is `publisher`, and its PDF is not opened for text

#### Scenario: No usable text
- **WHEN** neither tier passes the usability check for a page
- **THEN** the page has no text and a missing reason of `pending`

### Requirement: Pages are never invented
A chunk SHALL name a page only when the tier that supplied its text gave page boundaries or an exact match to a page's text layer; otherwise its anchor SHALL be the document and a character span.

#### Scenario: A Word file's own numbering
- **WHEN** text is read from a publisher's Word file that has page breaks
- **THEN** its number is recorded as the page as numbered in that file, and it is not used as the scan's page or as a `page_id`

#### Scenario: Publisher text without page boundaries
- **WHEN** chunks are made from a text file that has no page boundaries
- **THEN** every such chunk has a null `page_id` and a span into the document text

### Requirement: Each file opened once per tier
No producer other than the text reader SHALL open a source file, and a run over unchanged inputs SHALL open none.

#### Scenario: A downstream producer changes
- **WHEN** the version of `chunk_text` is bumped and the pipeline runs
- **THEN** zero source files are opened and only that producer and those that read its output run

### Requirement: Exact token counts
Each chunk SHALL record its token count as computed by a named tokenizer, and the count MUST equal a fresh count of the chunk text by that tokenizer.

#### Scenario: Recount
- **WHEN** every pinned chunk is counted again with the tokenizer named on its row
- **THEN** every count matches

### Requirement: Embeddings once per chunk
Each chunk SHALL be embedded once per model on CPU behind a port that returns plain vectors, each embedding row SHALL name its model and dimension, and vectors of different models MUST NOT share a facet version.

#### Scenario: Unchanged chunks
- **WHEN** the pipeline runs with unchanged chunks
- **THEN** no chunk is embedded

### Requirement: Measured performance
A run of the pinned reports SHALL report reports per hour, chunks per second, embeddings per second, peak memory and the share of pages supplied by each tier.

#### Scenario: Measurement record
- **WHEN** the pinned reports are run on the iMac
- **THEN** `MEASUREMENTS.md` gains a row with each of those numbers
