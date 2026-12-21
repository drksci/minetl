"""Pages of a stored original as images a model can read: a scanned report (multi-page TIFF), a PDF, a figure (JPEG,
PNG). Pure: bytes in, PNG bytes out, deterministic for the same input and size. Nothing is written; the AI port keeps
the pictures it was asked about (`services/claude.py`)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any, cast

from minetl.core.errors import FacetFailedError

MAX_PX = 1600  # the long side of a page given to a model: legible typescript, under the API's image limits
PLAN_PX = 2400  # a plan or section, read for geometry


@dataclass(frozen=True)
class PageImage:
    page: int  # 1-based
    png: bytes
    width: int
    height: int


def _media(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return "image"


def page_count(data: bytes) -> int:
    kind = _media(data)
    if kind == "pdf":
        import pypdf

        return len(pypdf.PdfReader(io.BytesIO(data)).pages)
    from PIL import Image

    with Image.open(io.BytesIO(data)) as im:
        return int(getattr(im, "n_frames", 1))


def _png(im: object, max_px: int) -> PageImage | None:
    from PIL import Image

    assert isinstance(im, Image.Image)
    page = im.convert("L") if im.mode in ("1", "L", "I;16", "I", "F") else im.convert("RGB")
    page.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    page.save(out, format="PNG", optimize=True)
    return PageImage(page=0, png=out.getvalue(), width=page.width, height=page.height)


def render_pages(data: bytes, pages: list[int] | None = None, *, max_px: int = MAX_PX) -> list[PageImage]:
    """The pages asked for (1-based; all when None), each as a PNG no longer than `max_px` on its long side."""
    kind = _media(data)
    out: list[PageImage] = []
    if kind == "pdf":
        try:
            import pypdfium2 as pdfium  # pyright: ignore[reportMissingTypeStubs]
        except ImportError as exc:  # pragma: no cover - a dependency of the project
            raise FacetFailedError("rendering PDF pages needs pypdfium2") from exc
        doc = pdfium.PdfDocument(data)
        wanted = pages or list(range(1, len(doc) + 1))
        for n in wanted:
            if not 1 <= n <= len(doc):
                continue
            pg = doc[n - 1]
            w, h = pg.get_size()
            scale = max_px / max(w, h)
            img = cast("Any", pg.render(scale=scale).to_pil())  # pyright: ignore[reportUnknownMemberType]
            got = _png(img, max_px)
            if got is not None:
                out.append(PageImage(n, got.png, got.width, got.height))
        return out
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = 400_000_000  # map sheets are large scans, from a known publisher
    with Image.open(io.BytesIO(data)) as im:
        frames = int(getattr(im, "n_frames", 1))
        for n in pages or list(range(1, frames + 1)):
            if not 1 <= n <= frames:
                continue
            im.seek(n - 1)
            got = _png(im.copy(), max_px)
            if got is not None:
                out.append(PageImage(n, got.png, got.width, got.height))
    return out
