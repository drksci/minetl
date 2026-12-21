"""Documents to text, Markdown and JSON, over pypdf and python-docx (a PDF with no text layer needs OCR, TR2)."""

from __future__ import annotations

import io
import json

from minetl.requests.renditions import ConversionError

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT = "text/plain"
JSON = "application/json"


def extract_pages(data: bytes, media_type: str) -> list[str]:
    """Text per page. A plain text file is one page; a docx is one page (it has no fixed pagination); a PDF has one
    per page. A scan with no text layer raises `ConversionError('no_text_layer')`: reading it needs OCR (TR2)."""
    if media_type == TEXT:
        return [data.decode("utf-8", errors="replace")]
    if media_type == DOCX:
        from docx import Document

        doc = Document(io.BytesIO(data))
        return ["\n".join(p.text for p in doc.paragraphs)]
    if media_type == PDF:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
        if not any(p.strip() for p in pages):
            raise ConversionError("the PDF has no text layer", code="no_text_layer")
        return pages
    raise ConversionError(f"no text extraction for {media_type}", code="unsupported_source")


class DocConverter:
    version = "1"

    def __init__(self, target: str) -> None:
        self.target = target
        # a text file is already its own text rendition
        self.sources = frozenset({DOCX, PDF}) if target == TEXT else frozenset({TEXT, DOCX, PDF})

    def convert(self, data: bytes, source_media_type: str) -> bytes:
        pages = extract_pages(data, source_media_type)
        if self.target == TEXT:
            return "\n\f\n".join(pages).encode()
        if self.target == "text/markdown":
            body = [f"<!-- page {i} -->\n\n{text.strip()}" for i, text in enumerate(pages, 1)]
            return ("\n\n".join(body) + "\n").encode()
        parts = [{"page": i, "text": text} for i, text in enumerate(pages, 1)]
        return (
            json.dumps({"parts": parts, "pages": len(pages)}, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode()
