"""`rule:page_text`: every page of every fetched file read once, keyed by the file's SHA-256, by the cheapest reader
that serves it.

Reading a page is a pure function of the file's bytes and the reader, so the table accumulates (`outputs.accumulate`,
D79): a file whose SHA-256 already has rows read by a real reader is never rendered or read again, whatever request,
scope or fetch index names it. Readers, in order (each row records the one that read it, with its version):

1. **the text layer** of a PDF page (pypdfium2, already the renderer), when it holds at least `min_text_chars`: many
   published reports carry one, and it costs no OCR;
2. **OCR** of the rendered page by the first engine of `ocr` that this runtime has: `vision` (Apple Vision through
   `ocrmac`, on macOS) and then `rapidocr` (RapidOCR on ONNX Runtime, open models, any platform); with neither, the
   row says `none` and is read again where an engine exists.

Each row also carries the image measures the figure rules read (ink share, mid-tone share, colourfulness, rows of
type, the content box). Layout and table structure are not read here: they are a later, on-demand reader of the
pages that need them. `document_figures` and any later reader of a fetched page read this table instead of the pages.
"""

from __future__ import annotations

import io
import platform
from collections.abc import Callable, Mapping, Sequence
from importlib import metadata
from typing import Any, cast

import numpy as np
import pyarrow as pa
from PIL import Image

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

COLUMNS = ("sha256", "page", "pages", "text", "lines", "boxes", "ink", "midtone", "colour", "text_runs", "crop",
           "engine")  # fmt: skip
MIN_SCORE = 0.5  # an OCR line kept at this confidence or above
NO_READER = "none"
SKIPPED = "skipped: no pages"  # a file the page renderer cannot open (a docx, a zip); done, never read

Lines = tuple[list[str], list[float]]  # text lines, and four numbers a line: x0, y0, x1, y1 as fractions, y down
Reader = Callable[[bytes, int, int], Lines]


def _uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("files") or "files")]


def _vision() -> tuple[Reader, str]:
    from ocrmac import ocrmac  # pyright: ignore[reportMissingImports, reportMissingTypeStubs, reportUnknownVariableType]

    def read(png: bytes, w: int, h: int) -> Lines:
        with Image.open(io.BytesIO(png)) as im:
            found = cast("list[Sequence[Any]]", ocrmac.OCR(im.convert("RGB"), recognition_level="accurate").recognize())  # pyright: ignore[reportUnknownMemberType]
        lines: list[str] = []
        boxes: list[float] = []
        for text, score, (x, y, bw, bh) in found:  # normalised, origin at the bottom left
            if float(score) >= MIN_SCORE:
                lines.append(str(text))
                boxes += [round(x, 4), round(1 - y - bh, 4), round(x + bw, 4), round(1 - y, 4)]
        return lines, boxes

    return read, f"vision ocrmac {metadata.version('ocrmac')} macos {platform.mac_ver()[0]}"


def _rapidocr() -> tuple[Reader, str]:
    from rapidocr_onnxruntime import RapidOCR  # pyright: ignore[reportMissingImports, reportMissingTypeStubs, reportUnknownVariableType]

    engine: Any = RapidOCR()  # pyright: ignore[reportUnknownVariableType]

    def read(png: bytes, w: int, h: int) -> Lines:
        result = cast("Any", engine(png))[0]
        lines: list[str] = []
        boxes: list[float] = []
        for quad, text, score in cast("list[Sequence[Any]]", result or []):
            if float(score) >= MIN_SCORE:
                xs, ys = [float(p[0]) for p in quad], [float(p[1]) for p in quad]
                lines.append(str(text))
                boxes += [round(min(xs) / w, 4), round(min(ys) / h, 4), round(max(xs) / w, 4), round(max(ys) / h, 4)]
        return lines, boxes

    return read, f"rapidocr {metadata.version('rapidocr_onnxruntime')}"


ENGINES: dict[str, Callable[[], tuple[Reader, str]]] = {"vision": _vision, "rapidocr": _rapidocr}
_loaded: dict[str, tuple[Reader, str] | None] = {}


def ocr_engine(order: Sequence[str]) -> tuple[Reader | None, str]:
    """The first engine of `order` this runtime has, and its name with version (`none` when it has none)."""
    for name in order:
        if name not in _loaded:
            try:
                _loaded[name] = ENGINES[name]() if name in ENGINES else None
            except ImportError:
                _loaded[name] = None
        got = _loaded[name]
        if got is not None:
            return got
    return None, NO_READER


def text_layer(data: bytes, min_chars: int) -> dict[int, Lines]:
    """The pages of a PDF whose text layer holds at least `min_chars`, as lines with their boxes."""
    if not data.startswith(b"%PDF"):
        return {}
    import pypdfium2 as pdfium  # pyright: ignore[reportMissingTypeStubs]

    out: dict[int, Lines] = {}
    doc = pdfium.PdfDocument(data)
    for i in range(len(doc)):
        pg = doc[i]
        w, h = cast("tuple[float, float]", pg.get_size())
        tp = cast("Any", pg.get_textpage())
        lines: list[str] = []
        boxes: list[float] = []
        for r in range(tp.count_rects()):
            left, bottom, right, top = tp.get_rect(r)
            text = str(tp.get_text_bounded(left, bottom, right, top)).strip()
            if text:
                lines.append(text)
                boxes += [round(left / w, 4), round(1 - top / h, 4), round(right / w, 4), round(1 - bottom / h, 4)]
        if sum(len(t) for t in lines) >= min_chars:
            out[i + 1] = (lines, boxes)
    return out


def measures(png: bytes) -> dict[str, Any]:
    with Image.open(io.BytesIO(png)) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
    grey = rgb.mean(axis=2)
    rg, yb = rgb[..., 0] - rgb[..., 1], (rgb[..., 0] + rgb[..., 1]) / 2 - rgb[..., 2]
    colour = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    h, w = grey.shape
    # lines of type: the row profile of a text page alternates between inked and blank rows many times, evenly
    inked = (grey < 160).mean(axis=1) > 0.01
    rows, cols = np.where(grey < 200)
    if len(rows):
        crop = [float(cols.min() / w), float(rows.min() / h), float((cols.max() + 1) / w), float((rows.max() + 1) / h)]
    else:
        crop = [0.0, 0.0, 1.0, 1.0]
    return {
        "ink": round(float((grey < 128).mean()), 4),
        "midtone": round(float(((grey > 60) & (grey < 200)).mean()), 4),
        "colour": round(colour, 2),
        "text_runs": int(np.count_nonzero(inked[1:] != inked[:-1])),
        "crop": [round(v, 4) for v in crop],
    }


def pdf_reader() -> str:
    return f"pdf-text pypdfium2 {metadata.version('pypdfium2')}"


@executor("rule", "page_text", uses=_uses)
def page_text(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    from minetl.facets.dossier.pages import render_pages

    p = ctx.params
    max_px = int(cast("int", p.get("max_px") or 1400))
    max_pages = int(cast("int", p.get("max_pages") or 160))
    min_chars = int(cast("int", p.get("min_text_chars") or 200))
    order = [str(e) for e in cast("list[str]", p.get("ocr") or ["rapidocr"])]
    path_of = str(p.get("path") or "originals/sha256/{sha256}")
    if ctx.objects is None:
        raise ValueError("page_text reads originals: the runner gives it no object store")
    ocr, engine = ocr_engine(order)
    done: set[str] = set()
    if ctx.prior is not None:
        done = {str(s) for s, e in zip(ctx.prior["sha256"].to_pylist(), ctx.prior["engine"].to_pylist(), strict=True)
                if e != NO_READER}  # fmt: skip
    out: dict[str, list[Any]] = {c: [] for c in COLUMNS}
    for f in inputs[str(p.get("files") or "files")].to_pylist():
        sha = str(f["sha256"])
        if sha in done:
            continue
        done.add(sha)  # a file named by several sites or documents is read once
        data = ctx.objects.get(path_of.format(**f))
        if data is None:
            continue
        n = int(f.get("pages") or 1)
        try:  # a fetched file that is not a page image or PDF (a docx, a zip) has no pages: skipped, not the facet
            pages = render_pages(data, list(range(1, min(n, max_pages) + 1)), max_px=max_px)
        except Exception as exc:  # whatever the image decoder raises: one row records the file and why, page 0
            row = {"sha256": sha, "page": 0, "pages": n, "text": "", "lines": [], "boxes": [], "ink": 0.0,
                   "midtone": 0.0, "colour": 0.0, "text_runs": 0, "crop": [],
                   "engine": f"{SKIPPED} {type(exc).__name__}"}  # fmt: skip
            for c in COLUMNS:
                out[c].append(row[c])
            continue
        layer = text_layer(data, min_chars)
        for page in pages:
            if page.page in layer:
                (lines, boxes), read_by = layer[page.page], pdf_reader()
            elif ocr is not None:
                (lines, boxes), read_by = ocr(page.png, page.width, page.height), engine
            else:
                (lines, boxes), read_by = ([], []), NO_READER
            row = {"sha256": sha, "page": page.page, "pages": n, "text": "\n".join(lines), "lines": lines,
                   "boxes": boxes, "engine": read_by, **measures(page.png)}  # fmt: skip
            for c in COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out)
