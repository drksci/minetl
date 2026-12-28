# Design

> Re-based 2026-12-29: see `proposal.md`. Where this design differs from it, the proposal holds.

Words are those of `docs/minetl/rebuild/GLOSSARY.md`. Rewritten on 2026-12-23 for what S7 built.

## Context

| Fact | Evidence | Strength |
|---|---|---|
| The Word file and `Report_Main` JSON of each report are the collection `au_qld_gsq_report_files`, fetched and decoded by `run` into `ocr_text` (`file_id`, `word_page`, `text`, `text_missing`, `sha256`) and `report_main` | `runner/report_files.py`, S7 | built |
| 88% of 494 pages in 20 reports pass the usability check from the Word file; 58 of the 61 failures are under 200 characters | `MEASUREMENTS.md`, S3 part A | measured, small sample |
| Where a PDF text layer exists it holds the same words as the Word file | the same, five reports | measured, small sample |
| A Word section is not always a scan page: one report has 12 PDF pages and 9 Word numbers | the same | one of six |
| The bodies are kept as served; a collection's tables come in parts, one a batch | `landing/collection.py` | built |

## Goals / Non-Goals

**Goals:**
- Text for every stored report from the publisher's tier, with its origin recorded.
- Chunks with exact token counts, produced once.
- Honest anchors: no page is claimed that the tier did not give.
- A new producer costs one module and one line, so S5's and S6's producers are built side by side.

**Non-Goals:**
- The PDF text layer, `page`, tables, figures, OCR (S6). Mentions and links (S5). Embeddings (`later-shared-work`).
- Fetching anything: `run` already does.

## Decisions

### How a producer joins `run`

Today `runner/run.py` names its three stages and builds the `site` step itself. Two producers are waiting to be
wired the same way (#246, and this step's), and S5 and S6 add eight more. So the wiring becomes one list.

```python
# runner/derived/reader.py (the list, REGISTRY, is in runner/derived/__init__.py)
class Reader(Protocol):
    """What a producer may read: files already published in the store, and the catalogue."""
    catalogue: Catalogue
    async def facet(self, name: str) -> Mapping[str, Sequence[str]]: ...   # partition -> paths, in part order
    async def tables(self, source: str, table: str) -> Sequence[str]: ...  # a path a part, in part order
    async def content(self, path: str) -> str: ...                         # its content hash, from the footer alone
    async def table(self, path: str) -> pa.Table: ...

@dataclass(frozen=True)
class Registered:
    spec: ProducerSpec
    after: tuple[str, ...]                                   # whose facets it reads: statement, site or earlier
    steps: Callable[[Reader], Awaitable[Sequence[Step]]]     # its steps for what is published now

REGISTRY: tuple[Registered, ...]     # in build order
```

```text
run, derived stages: site first, then each entry of REGISTRY:
  if a producer in entry.after built nothing in this run: skip it
  stage(entry.spec.id, await entry.steps(reader))        # an Engine of its own, in work/derived/<id>
```

- An entry's `steps` lives in `runner/derived/<name>.py`, beside the list, because it needs the store; the
  producer itself stays a pure function in `producers/`. Adding a producer is those two files and one line of the
  list.
- **Layout (review of sprint 2, ruling 5).** As first built, `Reader` and `Registered` were in
  `runner/derived/__init__.py` above an import of the producer modules at the bottom of the file, and a module that
  needed a metadata key of `run.py` wrote it again. Now `Reader` and `Registered` are in `runner/derived/reader.py`,
  `__init__.py` is the list with its imports on top, and the keys of a file's metadata are in
  `minetl/contracts/metadata.py`, where every key belongs. Nothing under `runner/derived/` imports `run`, `fill`,
  `cycle`, `publish` or `publish_facets`; the architecture test says so.
- **One step at a time (ruling 4).** `derive` asks the engine to run a declared producer's steps one at a time: one
  gate in `engine/app.py` round a step's load, compute, stamp and write. No producer module holds a lock.
- Its facets and their columns are described in `catalog/minetl/rebuild/facets.yaml`, as every facet is; a facet
  with no description is refused and nothing is published.
- A step's input hash is made as `_site_step` makes its own: the content hashes of the published files it reads
  (from their footers), the hashes of the catalogue files that hold its parameters, and the licences it stamps.
  Nothing is read from a local record.
- A failed step is reported as `<producer> <partition>` (and its part). Readers are skipped only when the producer
  built nothing: the engine failed, `steps` raised, every step failed, or it was itself skipped. Otherwise they
  build from what is published, where a failed step keeps its last good file.
- `publish_facets` and the facet card take the facets to publish from `STATEMENT`, `SITE` and the list: every part of
  every partition. A source that a partition names is a source of the commit (held by its terms like any other, in
  `catalog_source`, with a card), and `catalog_stat` counts its rows in each facet partitioned by source. A declared `all` facet carries in the manifest the licences its rows state.
- `site` stays outside the list: its memory reads file metadata `Reader` does not give, so moving it removes no code.
  `run` puts it at the head of the same loop, with a stage and a folder named as any other's (`work/derived/site`).

### `document`

`read_text` runs once a part of the collection. It joins that part's `ocr_text` rows to the report source's
`documents` and `document_files` tables through the file's record.

| Property | Holds |
|---|---|
| `id` | the document's id by NAMING.md section 3, from the publisher's record id |
| `title`, `publisher`, `type`, `report_number`, `source_url`, `accessed_at` | as the publisher worded them; absent where the record has none |
| `text` | the Word file's text, sections joined in order by a newline; null when missing |
| `word_pages` | where each section starts in `text` (`span_start`) and its `word_page`: what `chunk_text` reads |
| `text_origin` | `publisher`, or null |
| `text_missing` | `pending` (no Word file, or it failed the check), `invalid` (the file is not a readable document) |
| `usable_share`, `character_count` | the usability check's result |
| `file_sha256` | the stored Word file the text was read from |

- The usability check is per document here, with the per-page rule of D102 applied to each Word section: at least
  200 characters, at least 70% of tokens alphabetic or numeric, fewer than 1% control characters. A document is
  usable when at least half its sections pass; `usable_share` says how many did. The three thresholds and the half
  are catalogue values in `catalog/minetl/rebuild/document.yaml`.
- A report whose record is stored and whose Word file is not yet fetched has no row: the collection is still
  arriving, and the row appears with the part that brings its file.
- A report with no Word file to fetch (none listed as open) has a row with `pending` when its `Report_Main` arrives,
  so `read_text` also reads the `file_id` column of `report_main`. A report with neither file has no row.
- A report has one row, so one Word file is read: the one named `OCR extract ...`, else the first by name. 25 of
  84,054 reports with an open Word file have more than one (the authors' own files and appendices, not read). The
  choice is made from `document_files`, not from what has arrived, so two parts never give two rows for one report.
- No `authors`, `issued`, `series`, `language` or `identifiers` (review of sprint 2, ruling 2). The first four were
  null in every row, and the fifth repeated the source and `report_number`. `Report_Main` is said to state an author
  (`REPORT_AUTHOR`); nobody has counted it, and it can be in another part than the Word file. A column is added when a
  producer fills it.
- **An id is one row (ruling 3).** When a file is fetched again it is in a later part of the collection. The part
  that had it is built without it: `document_steps` reads each part's `file_id` column, a part leaves out the files a
  later part holds, and that list is in its input hash, so only that part is built again. The rule "the highest part
  wins" stays for the collection's tables, which are kept as served.
- **A part is keyed by what it reads.** Its input is its own `ocr_text` and `report_main` files and the listing's rows
  of the reports in it, not the listing's files: a new weekly listing then builds only the parts whose reports
  changed, and no unchanged `document` file is written or uploaded again (D79). To find those rows every run reads
  the listing by column (`documents`: the five columns a row is made of; `document_files`: `document_urn`, `file_id`,
  `name`, `format`, `urls`, `is_open`) and each part's `file_id` column, and no stored text. On a synthetic listing of
  112,000 reports and 448,000 files that took about 1 s and 550 MB at its peak (iMac).

### `chunk`

| Producer | Reads | Writes | Cost | Notes |
|---|---|---|---|---|
| `read_text` | `ocr_text`, `report_main` (`file_id`), `documents`, `document_files` | `document` | cpu | the only producer that reads a source's tables |
| `chunk_text` | `document` (`id`, `text`, `word_pages`) | `chunk` | cpu | paragraph-scoped; `semantic-text-splitter` with the named tokenizer; at most 400 tokens |

A `chunk` row: `id` (`<document id>/c<ordinal>`), `document_id`, `span_start`, `span_end` (characters of
`document.text`), `text`, `word_page` (the Word file's number for the section the chunk starts in, or null),
`token_count`, `tokenizer`.

- **Pages are never invented.** `word_page` is the publisher's Word numbering and nothing else. There is no
  `page_id` until S6 reads the scan's pages; it then adds the column and D174 covers the rebuild.
- The tokenizer is `bert-base-uncased` (30,522 words, Apache-2.0), the vocabulary `bge-small-en-v1.5` also uses.
  Its file is kept beside `catalog/minetl/rebuild/document.yaml` and checked against the SHA-256 named there: a
  producer has no work folder and no network through `Reader`, and 232 KB in the repository needs neither.
  `token_count` includes `[CLS]` and `[SEP]`; the splitter sizes without them, so it is given two fewer than the
  target.
- A step is one part, and the engine runs a declared producer's steps one at a time, so memory is one part's (the
  listing is read once, by column). The catalogue tables count a facet's nulls a file at a time for the same reason.
- `chunk_text` is `cpu`, not `free`, so a lost engine state reuses the published chunks instead of splitting 240 MB
  of text again.

## Risks / Trade-offs

- **Publisher OCR is subtly wrong in places.** The check catches empty and garbage text only. The card says so.
- **Document-level anchors are weaker evidence** than page anchors. They are honest; S6 upgrades them for the
  documents a rule picks.
- **`document.text` holds a whole report in one cell** (75 KB on average, the largest unmeasured). If the largest
  breaks the row-group size, text moves to its own facet keyed by document; the real-store run of task 4.2 shows it.
