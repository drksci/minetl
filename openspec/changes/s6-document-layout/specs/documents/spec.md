# Spec Delta

## ADDED Requirements

### Requirement: Layout only where needed
A layout parse SHALL run only for pages or documents selected by a catalogue rule, SHALL open each selected file once, and SHALL write `block`, `table` and `figure` rows with ids formed from the document id, page and ordinal.

#### Scenario: An unselected document
- **WHEN** a document has usable text on every page and is not selected by the rule
- **THEN** its PDF is never opened by the layout producer

#### Scenario: Second run
- **WHEN** the pipeline runs twice
- **THEN** the second run opens no PDF

### Requirement: OCR as the last tier
OCR SHALL run only on pages that failed the usability check of earlier tiers, and SHALL record `text_origin` as `ocr` on those pages.

#### Scenario: A scanned page
- **WHEN** a page has no publisher text and no usable text layer
- **THEN** it is read by OCR and its chunks, embeddings and mentions are produced by the existing producers

### Requirement: Backend-neutral element model
Layout parsers SHALL sit behind a port that returns the project's own element model, every backend MUST pass one shared contract test, and each element row SHALL name the backend and its version in its producer version.

#### Scenario: Contract test
- **WHEN** the contract test runs against a backend
- **THEN** it verifies reading order, bboxes within pages, complete table grids and caption targets

### Requirement: Classes at parse time
Figures and tables SHALL be given a class when they are parsed, without a paid model call.

#### Scenario: A mine plan
- **WHEN** a pinned figure that is a mine plan is parsed
- **THEN** its class is a drawing or map class and its confidence is recorded
