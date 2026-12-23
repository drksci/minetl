# Design

## Context

What is known about the Queensland report repository on 2026-12-23, and how well:

| Fact | Evidence | Strength |
|---|---|---|
| 77% of 107,812 reports list an "OCR extract" resource (DOCX) | lead's count from catalogue metadata | good |
| One extract examined: 54,410 characters in 1,484 paragraphs, 9 tables, 135 section breaks, no explicit page breaks, no heading styles | one file already on the iMac | **one sample**; whether a section break is a page is unknown |
| 7 of 8 report PDFs have a usable text layer on at least one of their first five pages; where both exist it has the same words as the Word file | `docs/minetl/rebuild/MEASUREMENTS.md`, S3 part A | small sample |
| Word section numbers are not reliably the scan's pages: one report has 12 PDF pages and 9 numbers | the same | one of six compared |
| Ranged reads of the Word file's text part work and are not used: the extra request costs more pause than the bytes save, and the file would not be kept as served | the same | measured |
| `Report_Main_<id>.json` exists for every report | lead's sample of 600 | contents unknown: none has been fetched |
| Direct requests for the files return 403 without the site's session | lead, twice | the D83 route applies |

S3 turns the weak rows into measurements on about 10 reports before this step starts. The design below
does not depend on how they turn out; only the pin and the alignment rule do.

## Goals / Non-Goals

**Goals:**
- Text for every report from the cheapest tier that passes a usability check, with its origin recorded.
- Chunks with exact token counts and CPU embeddings, produced once.
- Honest anchors: a page number only when the tier really gives one.

**Non-Goals:**
- Tables, figures, OCR (S6). Mentions and links (S5).

## Decisions

### Text tiers

```python
class TextReader(Protocol):
    id: ClassVar[str]                      # "publisher_docx", "pdf_text_layer"
    def read(self, body: BinaryIO) -> DocumentText: ...

@dataclass(frozen=True)
class DocumentText:
    pages: tuple[PageText, ...] | None     # None when the tier has no page boundaries
    text: str                              # whole text when pages is None
    tables: tuple[TextTable, ...] = ()     # cell text only, when the tier gives tables (DOCX does)

@dataclass(frozen=True)
class PageText: number: int; text: str
```

`read_text` tries tiers in the order of D102 and stops at the first whose text passes the usability check:

1. `publisher`: the companion text resource, if the source declares one.
2. `text_layer`: pypdfium2, per page.
3. Otherwise the page (or the document) gets no text and `missing = pending`; S6's OCR fills it.

- The usability check is per page when pages exist, else per document: at least 200 characters per page
  on average, at least 70% of tokens alphabetic or numeric, fewer than 1% control characters. The
  thresholds are catalogue values.
- **Pages are never invented.** S3 found that DOCX section breaks are not reliable page boundaries, so the
  Word file's numbering is kept only as `word_page` and gives no `page_id`. Where a tier does have the scan's
  pages, `page` rows carry text and chunks carry `page_id`. If not, `page` rows
  exist with their numbers and sizes (from the PDF's page count, which is cheap) but without text,
  `document.text_origin = publisher`, and chunks have `page_id` null: their anchor is the document and a
  character span in the document text. `chunk.page_id` is therefore an optional relation.
- Cheap alignment is attempted only when a text layer also exists for the same pages: a chunk whose text
  matches a page's text layer gets that `page_id`. No fuzzy alignment against scans.
- Each file is opened once per tier that reads it; a later tier never re-reads an earlier one's file.

### Companion resources

```yaml
au_qld_gsq_reports:
  resources:
    report: {kind: table, media_type: application/json}
    file:   {kind: files, media_type: application/pdf}
    text:   {kind: files, media_type: application/vnd.openxmlformats-officedocument.wordprocessingml.document,
             text_of: file, match: "OCR extract of report*"}
```

`text_of` names the resource the text belongs to; `match` is how the adapter recognises the companion in
the publisher's listing. The blob row of a text file records `text_of` as the SHA-256 of its document
file when one exists. Which other publishers offer companions is unknown until measured; S8's `add`
detects them by name and type.

### Report files as a collection (as built)

The Word file and `Report_Main` JSON of each report are the source `au_qld_gsq_report_files`, not resources of the
metadata source: a snapshot holds one whole listing, and 84,000 files do not fit one. It is listed from the metadata
source's stored `document_files`, fetched in batches of about 256 MB as delta snapshots, and decoded a batch at a time
into the tables `ocr_text` (`file_id`, `word_page`, `text`, `text_missing`, `sha256`) and `report_main` (`file_id`,
`REPORT_ID`, `REPORT_IS_OF_SITE_MINE`, `open_report` as JSON text). The bodies are kept as served. No facet is made
here; `read_text` reads these tables. The `files` resources and `text_of` above remain for the PDFs.

### Chunks, tokens, embeddings

| Producer | Reads | Writes | Cost | Notes |
|---|---|---|---|---|
| `read_text` | blobs of a document (text file, PDF) | `document`, `page` | cpu | the only producer given source files; counts `file_opens` |
| `chunk_text` | `page` or `document` text | `chunk` | free | paragraph-scoped; `semantic-text-splitter` with the embedder's tokenizer; target 400 tokens; records `page_id` (optional), character span, `token_count`, `tokenizer` |
| `embed_chunks` | `chunk` | `chunk_embedding` | cpu | batched (64); row has `model`, `dimension`, `vector` |

```python
class Embedder(Protocol):
    id: ClassVar[str]; dimension: ClassVar[int]
    def count(self, texts: Sequence[str]) -> list[int]: ...     # exact token counts for this model
    def embed(self, texts: Sequence[str]) -> np.ndarray: ...    # float32, unit length
```

- Default embedder: a static model through `model2vec` (no torch, installs natively on the iMac, can
  embed a query in a browser later). Task 3.3 compares it with `BAAI/bge-small-en-v1.5` on ten pinned
  questions; the transformer is chosen only if the static model is clearly worse, and then embedding runs
  in the container.
- Embedder id is part of `embed_chunks`'s producer version. Vectors of different models never share a
  facet version.

### Relations and validation

A property of type `relation` declares `to`, `is_many`, `required`. At compaction a row whose required
relation is null or points to no row is kept out of current files and written to history with
`missing = invalid` on that property. Optional relations may be null. A run fails only if more than a
declared share of rows is invalid (default 5%).

## Risks / Trade-offs

- **Publisher OCR quality is unknown.** The usability check catches empty and garbage text, not subtly
  wrong text. S3 compares a sample against the scans; S4 reports the pass rate per tier on the pin.
- **Document-level anchors are weaker evidence** than page anchors. They are honest, and S6's layout parse
  upgrades them for the documents that matter.
- **Access.** If the D83 route cannot fetch the extracts at a useful rate, the tier-1 share drops and more
  pages wait for OCR. That is a cost and schedule effect, not a design change.
