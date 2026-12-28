# Design

> Re-based 2026-12-29: see `proposal.md`. Where this design differs from it, the proposal holds.

## Context

S4 publishes `document`, `page` (with `text_origin`), `chunk` and `chunk_embedding` from publisher text and text layers. S6 adds what needs a model. Library facts cited here were checked on 2026-12-23 and are in PLAN.md
section 10 (rows P1 to P3, L1 to L3); anything unmeasured is marked.

## Goals / Non-Goals

**Goals:**
- Tables with cells, figures with captions and classes, and OCR text, only where needed.
- Each selected file opened once for layout; nothing else opens it.
- Numbers: seconds per page for layout and for OCR, peak memory.

**Non-Goals:**
- Any model call that costs money. Assay extraction. Plan digitising. Search. The whole report corpus.
- Tuning parser quality beyond choosing a backend and its options.

## Decisions

### Ports

```python
# producers/ports.py
@dataclass(frozen=True)
class Element:
    kind: Literal["block", "table", "figure"]
    page: int; ordinal: int                       # ordinal in reading order within the page
    bbox: tuple[float, float, float, float]       # page units, origin top-left
    text: str | None; span: tuple[int, int] | None  # span indexes the page text
    role: str | None                              # heading, paragraph, list, caption, footnote
    cells: tuple[TableCell, ...] = ()             # tables: row, col, row_span, col_span, text, bbox
    caption_of: int | None = None                 # for a caption block: ordinal of its table or figure
    figure_class: str | None = None; figure_confidence: float | None = None
    image: bytes | None = None                    # figure crop, PNG

@dataclass(frozen=True)
class Parsed:
    page_count: int
    pages: tuple[PageInfo, ...]                   # number, width, height, text, has_text_layer, ocr_used
    elements: tuple[Element, ...]
    backend: str; backend_version: str

class Parser(Protocol):
    id: ClassVar[str]; version: ClassVar[str]
    def parse(self, pdf: bytes) -> Parsed: ...

```

- Backends live in `producers/backends/<name>.py`. Nothing outside that directory imports a parser, OCR
  or model library. One default is shipped; the fallback parser is the second implementation that makes
  the port real.
- `test_parser_contract.py` runs any `Parser` over three pinned PDFs and checks: ordinals are a
  permutation per page; every bbox lies inside its page; every span indexes the page text to the element
  text; table cells form a complete grid; every `caption_of` points to a table or figure on that page.
- Backend id and version are part of `parse_document`'s producer version string, so switching backend is
  a rebuild of that producer's rows, never a mix.

### Producers

| Producer | Reads | Writes | Cost | Notes |
|---|---|---|---|---|
| `parse_layout` | blob (pdf), the selection rule | `block`, `table`, `figure`; crops | cpu | selected pages only; block text is aligned to `page.text` spans where it matches |
| `ocr_pages` | blob (pdf), `page` rows that failed the usability check | `page.text` with `text_origin = ocr` | cpu | only the failing pages are rendered and read |

- Figure crops in S4 are rows of `figure` with a `crop` bytes column (PLAN.md section 2a: bulk small blobs
  are not files).

### Measurement

The engine records wall time and calls per producer and peak RSS; `minetl run` prints them and writes
`MEASUREMENTS.md` rows: machine, image digest, backend, pages, pages/s for parse, chunks/s, embeddings/s,
total. The second-run check asserts `pdf_opens == 0`.

## Risks / Trade-offs

- **Parser speed on old cores** is the main unknown; task 1 bounds it before anything depends on it.
- **Quality on mine plans and assay tables** is not established by any document; S6 reports what it sees
  on the pin and does not claim more.
- **Two text versions of one page** (publisher text and layout blocks) can disagree. `page.text` stays the tier chosen in S4; blocks carry their own text and a span into `page.text` only when it matches.
