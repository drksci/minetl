"""`docx_text`: the text of one OCR Word file as pages. Pure: bytes in, `(page, text)` out.

The publisher's OCR software starts a new Word section or puts a hard page break where it saw a new page, and those
two markers give the number: the page as numbered in the publisher's Word file. It is not the scan's page. A scanned
page can lack a section of its own, and every later number is then low (docs/minetl/rebuild/MEASUREMENTS.md). A file
with neither marker has no page boundaries: its text is one entry with None (pages are never invented). Text in a text
box is read once (Word writes a second, fallback copy, which is skipped); headers and footers are page furniture and
are not read.

`word/document.xml` is streamed with lxml rather than opened with python-docx, which builds the whole tree and whose
paragraph list leaves out text boxes and table cells.
"""

from __future__ import annotations

# lxml has no type stubs here
# pyright: reportAttributeAccessIssue=false, reportUnknownVariableType=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false
import io
import zipfile

from lxml import etree

from minetl.contracts import Origin
from minetl.producers.spec import Output, ProducerSpec

DOCX_TEXT = ProducerSpec(
    id="docx_text", version=2, outputs=(Output("page", id=("id",), origin=Origin.SOURCE),), cost="cpu"
)

MAX_XML_BYTES = 512 * 1024 * 1024  # an uncompressed `document.xml` past this is refused (a zip bomb, not a report)

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_SAME_PAGE = frozenset({"continuous", "nextColumn"})  # section types that do not start a page


class DocxError(ValueError):
    """The bytes are not a readable Word file."""


class _Pages:
    """Paragraphs collected by section, then numbered when the section's end says whether it began a new page."""

    def __init__(self) -> None:
        self.pages: list[list[str]] = [[]]
        self.section: list[list[str]] = [[]]  # split at hard page breaks
        self.seen_section = False
        self.has_markers = False

    def end_section(self, kind: str) -> None:
        if self.seen_section and kind not in _SAME_PAGE:
            self.pages.append([])
            self.has_markers = True
        for n, part in enumerate(self.section):
            if n:
                self.pages.append([])
                self.has_markers = True
            self.pages[-1].extend(part)
        self.section = [[]]
        self.seen_section = True

    def result(self) -> list[tuple[int | None, str]]:
        if any(self.section):
            self.end_section("continuous")
        texts = ["\n".join(p) for p in self.pages]
        if not self.has_markers:
            return [(None, texts[0])]
        return [(n, t) for n, t in enumerate(texts, 1) if t]


def docx_pages(data: bytes) -> list[tuple[int | None, str]]:
    """Every page that has text, in order. A file with no text at all gives `[(None, "")]` or `[]`."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                raise DocxError(f"document.xml is {info.file_size} bytes")
            with z.open(info) as xml:
                return _read(xml)
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError, EOFError, NotImplementedError) as exc:
        raise DocxError(f"not a readable docx: {type(exc).__name__}") from None


def _read(xml: object) -> list[tuple[int | None, str]]:
    out = _Pages()
    open_paragraphs: list[list[str]] = []  # a text box's paragraphs sit inside the paragraph that anchors it
    skipping = 0
    section_ends: str | None = None
    events = etree.iterparse(xml, events=("start", "end"), resolve_entities=False, no_network=True, huge_tree=True)
    for event, el in events:
        tag = el.tag
        if tag == _FALLBACK:
            skipping += 1 if event == "start" else -1
        if skipping:
            continue
        if event == "start":
            if tag == _W + "p":
                open_paragraphs.append([])
            continue
        if tag == _W + "t" and open_paragraphs and el.text:
            open_paragraphs[-1].append(el.text)
        elif tag in (_W + "tab", _W + "br") and open_paragraphs and el.getparent().tag == _W + "r":
            if tag == _W + "br" and el.get(_W + "type") == "page":
                # what came before the break stays on this page
                out.section[-1].extend(t for t in ("".join(open_paragraphs[-1]),) if t.strip())
                open_paragraphs[-1].clear()
                out.section.append([])
            else:
                open_paragraphs[-1].append("\t" if tag == _W + "tab" else "\n")
        elif tag == _W + "sectPr" and el.getparent().tag in (_W + "pPr", _W + "body"):
            kind = el.find(_W + "type")
            section_ends = "nextPage" if kind is None else kind.get(_W + "val", "nextPage")
            if not open_paragraphs:
                out.end_section(section_ends)
                section_ends = None
        elif tag == _W + "p":
            text = "".join(open_paragraphs.pop())
            if text.strip():
                out.section[-1].append(text)
            if section_ends is not None and not open_paragraphs:
                out.end_section(section_ends)
                section_ends = None
            el.clear()
    return out.result()
