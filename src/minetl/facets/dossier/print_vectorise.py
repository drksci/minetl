"""One plan scan vectorised into a clean, layered SVG (docs/minetl/PRINTS.md). Pure but for the Potrace process:
bytes in, SVG text out, the same for the same bytes, tracer and `VECTORISER_VERSION`.

The vector's layers: `grid` (survey grid lines), `fine` (linework), `heavy` (thick strokes, filled bodies),
`lettering` (small text and symbols). The drawing layers a poster is painted from split `lettering` into `dash`
(dashed and dotted linework) and `text` (handwriting and labels). The scan's own furniture is removed by rule: sheet edge, frame lines, margins, title and legend
strip, punch holes, fold creases, stamps and registry marks (outlying clusters) and specks. A poster supplies its own
margins and title block. The layers are traced by the Potrace command line (1.16), one 1-bit bitmap a layer.
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier.pages import render_pages

VECTORISER_VERSION = "2"
LAYERS = ("grid", "fine", "heavy", "lettering")
DRAWING_LAYERS = ("grid", "fine", "heavy", "dash", "text")
PREVIEW_SIDE = 1100  # the long side of the grey picture a model is shown
MAX_SIDE = 5200  # the long side a scan is traced at
POTRACE_ARGS = ("--alphamax", "1.0", "--opttolerance", "0.2", "--flat")
TURDSIZE = 6
SPLIT_TURDSIZE = 4  # the dash and text layers keep smaller marks
Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class Vector:
    svg: str  # the cleaned layers (LAYERS)
    drawing: str  # the layers a poster paints (DRAWING_LAYERS)
    preview: bytes  # grey PNG of the cleaned drawing
    width: int
    height: int


def find_potrace(name: str = "potrace") -> str:
    found = shutil.which(name)
    if found is None:
        raise FacetFailedError(f"the Potrace command line is not installed: {name!r} is not on PATH")
    return found


def grey_page(data: bytes, page: int, max_side: int, crop: Sequence[float] | None = None) -> NDArray[np.float32]:
    """One page of a stored original as grey levels in 0..1, no longer than `max_side`; with `crop` (left, top, right,
    bottom as fractions of the page), only the sheet cut from it."""
    if data.startswith(b"%PDF"):
        pages = render_pages(data, [page], max_px=max_side)
        if not pages:
            raise FacetFailedError(f"the original has no page {page}")
        im = Image.open(io.BytesIO(pages[0].png)).convert("L")
    else:
        Image.MAX_IMAGE_PIXELS = 400_000_000  # map sheets are large scans, from a known publisher
        source = Image.open(io.BytesIO(data))
        source.seek(page - 1)
        im = source.convert("L")
        s = min(1.0, max_side / max(im.size))
        if s < 1:
            im = im.resize((round(im.width * s), round(im.height * s)), Image.Resampling.LANCZOS)
    if crop and len(crop) == 4:
        left, top, right, bottom = (max(0.0, min(1.0, float(x))) for x in crop)
        if right - left >= 0.05 and bottom - top >= 0.05:
            im = im.crop((int(left * im.width), int(top * im.height), int(right * im.width), int(bottom * im.height)))
    return np.asarray(im, dtype=np.float32) / 255.0


def _runs_at_least(m: Mask, length: int, axis: int) -> Mask:
    """Pixels on a run of True of at least `length` along `axis` (a fast opening with a line)."""
    a = m if axis == 1 else m.T
    out = np.zeros_like(a)
    for i in np.nonzero(a.sum(1) >= length)[0]:
        d = np.diff(np.concatenate(([0], a[i].astype(np.int8), [0])))
        for s, e in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0], strict=True):
            if e - s >= length:
                out[i, s:e] = True
    return out if axis == 1 else out.T


def _line_positions(mask: Any) -> list[tuple[int, int]]:
    idx = np.nonzero(mask)[0]
    if not len(idx):
        return []
    groups = np.split(idx, np.nonzero(np.diff(idx) > 3)[0] + 1)
    return [(int(g[0]), int(g[-1])) for g in groups]


def clean_layers(g: NDArray[np.float32]) -> dict[str, Mask]:
    """The four layer bitmaps of a grey page, the scan's furniture removed, cropped to the drawing."""
    from scipy import ndimage as ndi  # pyright: ignore[reportMissingTypeStubs]
    from skimage import filters, measure, morphology  # pyright: ignore[reportMissingTypeStubs]

    nd, flt, mm, ms = cast("Any", ndi), cast("Any", filters), cast("Any", morphology), cast("Any", measure)
    h, w = g.shape
    m_side = max(h, w)
    # paper tone and fold shadows: divide by a morphological background estimate
    k = 8
    bg = nd.gaussian_filter(nd.grey_closing(g[::k, ::k], size=(11, 11)), 3)
    bg = np.asarray(Image.fromarray(bg).resize((w, h), Image.Resampling.BILINEAR))
    dark = 1 - np.clip(g / np.maximum(bg, 0.05), 0, 1)
    # ink by hysteresis: faint pencil joined to strong line survives, isolated mottle does not
    ink = flt.apply_hysteresis_threshold(dark, 0.20, 0.42)
    # deskew: the angle that sharpens the row and column projections of the ink
    small_ink = ink[::4, ::4].astype(np.float32)

    def sharpness(angle: float) -> float:
        r = nd.rotate(small_ink, angle, reshape=False, order=0)
        return float(np.var(r.sum(1)) + np.var(r.sum(0)))

    skew = max((float(a) for a in np.arange(-1.5, 1.51, 0.05)), key=sharpness)
    if abs(skew) >= 0.05:
        dark = nd.rotate(dark, skew, reshape=False, order=1, mode="constant", cval=0.0)
        ink = flt.apply_hysteresis_threshold(dark, 0.20, 0.42)
    ink = mm.remove_small_objects(ink, max_size=int(24 * (m_side / 5000) ** 2))
    # fold creases: narrow bands dense with short fragments aligned along the fold
    lab0, n0 = nd.label(ink, structure=np.ones((3, 3)))
    frag = np.zeros(n0 + 1, bool)
    for i, s_ in enumerate(nd.find_objects(lab0)):
        if max(s_[0].stop - s_[0].start, s_[1].stop - s_[1].start) < 0.012 * m_side:
            frag[i + 1] = True
    fr = frag[lab0]
    folds: list[tuple[float, float, float, float]] = []
    bw = max(8, int(0.008 * w))
    colp = cast("Any", np.convolve(fr.sum(0).astype(float), np.ones(bw), "same"))
    for c0, c1 in _line_positions(colp > 6 * (np.median(colp) + 1)):
        rows_ = np.nonzero(fr[:, max(0, c0 - bw) : c1 + bw].any(1))[0]
        if len(rows_) and (rows_[-1] - rows_[0]) > 0.12 * h:
            folds.append(((c0 - bw) / w, rows_[0] / h, (c1 + bw) / w, rows_[-1] / h))
    bh = max(8, int(0.008 * h))
    rowp = cast("Any", np.convolve(fr.sum(1).astype(float), np.ones(bh), "same"))
    for r0, r1 in _line_positions(rowp > 6 * (np.median(rowp) + 1)):
        cols_ = np.nonzero(fr[max(0, r0 - bh) : r1 + bh].any(0))[0]
        if len(cols_) and (cols_[-1] - cols_[0]) > 0.12 * w:
            folds.append((cols_[0] / w, (r0 - bh) / h, cols_[-1] / w, (r1 + bh) / h))
    for x0, y0, x1, y1 in folds:
        sl = (slice(max(0, int(y0 * h)), int(y1 * h)), slice(max(0, int(x0 * w)), int(x1 * w)))
        sub = ink[sl]
        if not sub.size:
            continue
        vertical = sub.shape[0] > sub.shape[1]
        # keep only lines crossing the crease (they run across the band), drop the crease debris
        closed = nd.binary_closing(sub, structure=np.ones((1, 5) if vertical else (5, 1), bool))
        span = max(12, (sub.shape[1] if vertical else sub.shape[0]) - 2)
        ink[sl] = _runs_at_least(closed, span, 1 if vertical else 0) & sub
    # long lines (gap and skew tolerant): grid at >= 45 % of the sheet, frame candidates at >= 50 %
    gh = nd.binary_closing(nd.binary_dilation(ink, structure=np.ones((5, 1), bool)), structure=np.ones((1, 61), bool))
    gv = nd.binary_closing(nd.binary_dilation(ink, structure=np.ones((1, 5), bool)), structure=np.ones((61, 1), bool))
    hor = _runs_at_least(gh, int(0.45 * w), 1) & ink
    ver = _runs_at_least(gv, int(0.45 * h), 0) & ink
    hrows = _line_positions(_runs_at_least(gh, int(0.5 * w), 1).any(1))
    vcols = _line_positions(_runs_at_least(gv, int(0.5 * h), 0).any(0))
    # interior: inside the outermost frame lines, above a title or legend strip
    top, bot, left, right = 0, h, 0, w
    if hrows and hrows[0][1] < 0.15 * h:
        top = hrows[0][1] + 1
    if hrows and hrows[-1][0] > 0.85 * h:
        bot = hrows[-1][0]
    if vcols and vcols[0][1] < 0.12 * w:
        left = vcols[0][1] + 1
    if vcols and vcols[-1][0] > 0.88 * w:
        right = vcols[-1][0]
    strip = [r for r in hrows if 0.70 * h < r[0] < bot - 0.02 * h]
    if strip:  # a full-width rule in the bottom 30 % with a band beneath it is the title or legend strip
        bot = strip[0][0]
    inset = int(0.004 * m_side)
    interior = np.zeros_like(ink)
    interior[top + inset : bot - inset, left + inset : right - inset] = True
    ink &= interior
    hor &= interior
    ver &= interior
    grid = nd.binary_dilation(hor | ver, iterations=1) & ink
    content = ink & ~grid
    # clusters of non-grid content, ignoring straight fragments (broken grid) that would chain everything;
    # drop small outliers (stamps, registry marks, holes, specks)
    straight = (_runs_at_least(gh, int(0.05 * w), 1) | _runs_at_least(gv, int(0.05 * h), 0)) & content
    curvy = content & ~straight
    f = 4
    cl, n = nd.label(nd.binary_dilation(curvy[::f, ::f], iterations=max(2, int(0.008 * m_side / f))))
    if not n:
        raise FacetFailedError("no drawing was found on the sheet")
    sizes = nd.sum(curvy[::f, ::f], cl, index=np.arange(1, n + 1))
    total = sizes.sum() or 1
    # the subject is the largest cluster (the workings); companions are clusters near it and >= 5 % of it
    big = sizes.max()
    objs = nd.find_objects(cl)
    main = objs[int(np.argmax(sizes))]
    near_px = 0.08 * m_side / f
    keep = [
        i
        for i, v in enumerate(sizes)
        if v >= 0.05 * big
        and objs[i][1].stop > main[1].start - near_px
        and objs[i][1].start < main[1].stop + near_px
        and objs[i][0].stop > main[0].start - near_px
        and objs[i][0].start < main[0].stop + near_px
    ]
    ky0 = min(objs[i][0].start for i in keep) * f
    ky1 = max(objs[i][0].stop for i in keep) * f
    kx0 = min(objs[i][1].start for i in keep) * f
    kx1 = max(objs[i][1].stop for i in keep) * f
    padx = int(0.07 * (kx1 - kx0)) + int(0.02 * m_side)
    pady = int(0.07 * (ky1 - ky0)) + int(0.02 * m_side)
    kept = set(keep)
    for i, s_ in enumerate(objs):
        if i in kept:
            continue
        cy0, cy1, cx0, cx1 = s_[0].start * f, s_[0].stop * f, s_[1].start * f, s_[1].stop * f
        near = cx1 > kx0 - padx and cx0 < kx1 + padx and cy1 > ky0 - pady and cy0 < ky1 + pady
        if not near or sizes[i] < 0.002 * total:
            blown = cast("Any", np.kron(cl[s_] == i + 1, np.ones((f, f), bool)))[: cy1 - cy0, : cx1 - cx0]
            region = content[cy0:cy1, cx0:cx1]
            region[blown[: region.shape[0], : region.shape[1]]] = False
    # crop to the content with a margin; the grid is clipped to it
    y0, y1 = max(top, ky0 - pady), min(bot, ky1 + pady)
    x0, x1 = max(left, kx0 - padx), min(right, kx1 + padx)
    content, grid = content[y0:y1, x0:x1], grid[y0:y1, x0:x1]
    h2, w2 = content.shape
    rest = content
    skeleton = mm.skeletonize(rest)
    distance = cast("NDArray[np.float64]", nd.distance_transform_edt(rest))
    thick = float(np.median(distance[skeleton])) if skeleton.any() else 1.0
    r = max(2, round(thick * 2.2))
    core = nd.binary_opening(rest, structure=mm.disk(r))
    core = mm.remove_small_objects(core, max_size=int((r * 6) ** 2 * 0.5))
    heavy = nd.binary_dilation(core, iterations=2) & rest
    hl, _ = nd.label(heavy, structure=np.ones((3, 3)))
    for p in ms.regionprops(hl):  # thin tall speckled bands are fold creases, not workings
        hh, ww = p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1]
        if (hh > 0.03 * h2 and ww < 0.006 * w2 and p.extent < 0.6) or (
            ww > 0.03 * w2 and hh < 0.006 * h2 and p.extent < 0.5
        ):
            sl = (slice(p.bbox[0], p.bbox[2]), slice(p.bbox[1], p.bbox[3]))
            rest[sl] &= ~(hl[sl] == p.label)
            heavy[sl] &= ~(hl[sl] == p.label)
    rest2 = rest & ~heavy
    lab, n = nd.label(rest2, structure=np.ones((3, 3)))
    text_px = 0.022 * m_side
    letter = np.zeros(n + 1, bool)
    speck = np.zeros(n + 1, bool)
    for p in ms.regionprops(lab):
        hh, ww = p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1]
        if max(hh, ww) < text_px:
            (letter if p.area > 20 else speck)[p.label] = True
    lettering = letter[lab]
    fine = rest2 & ~lettering & ~speck[lab]
    return {"grid": grid, "fine": fine, "heavy": heavy, "lettering": lettering}


def trace(name: str, mask: Mask, potrace: str, turdsize: int = TURDSIZE) -> str:
    """One layer as an SVG group `<g id=name transform=…>` of Potrace's Bezier outlines."""
    with tempfile.TemporaryDirectory() as tmp:
        pbm, svg = Path(tmp) / "layer.pbm", Path(tmp) / "layer.svg"
        Image.fromarray(np.where(mask, 0, 255).astype(np.uint8)).convert("1").save(pbm)
        done = subprocess.run(
            [potrace, "-s", "-o", str(svg), "--turdsize", str(turdsize), *POTRACE_ARGS, str(pbm)],
            capture_output=True,
            check=False,
        )
        if done.returncode != 0:
            raise FacetFailedError(f"potrace failed on the {name} layer: {done.stderr.decode(errors='replace')[:300]}")
        body = svg.read_text()
    transform = re.search(r'<g transform="([^"]+)"', body)
    if transform is None:
        raise FacetFailedError(f"potrace wrote no drawing group for the {name} layer")
    paths = "".join(f'<path d="{" ".join(d.split())}"/>' for d in re.findall(r'<path d="([^"]+)"', body))
    return f'<g id="{name}" transform="{" ".join(transform.group(1).split())}">{paths}</g>'


def _document(groups: str, width: int, height: int) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}">{groups}</svg>'
    )


def split_lettering(lettering: str, width: int, height: int) -> tuple[Mask, Mask]:
    """The traced `lettering` group as (dash, text) bitmaps: a dash is a thin, straight component that does not sit
    among glyphs."""
    import resvg_py
    from scipy import ndimage as ndi  # pyright: ignore[reportMissingTypeStubs]
    from skimage import measure  # pyright: ignore[reportMissingTypeStubs]

    nd, ms = cast("Any", ndi), cast("Any", measure)
    svg = _document(f'<rect width="{width}" height="{height}" fill="#fff"/>{lettering}', width, height)
    with Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg)))) as im:
        ink = np.asarray(im.convert("L")) < 128
    lab, n = nd.label(ink, structure=np.ones((3, 3)))
    candidate = np.zeros(n + 1, bool)
    for p in ms.regionprops(lab):
        minor, major = p.minor_axis_length, p.major_axis_length
        if (minor < 11 and major > 2.0 * max(minor, 1) and p.solidity > 0.72) or p.area < 70:
            candidate[p.label] = True
    glyph = ~candidate[lab] & ink
    zone = nd.binary_dilation(glyph[::4, ::4], iterations=7)  # ~28 px around real glyphs is text territory
    zone = cast("Any", np.kron(zone, np.ones((4, 4), bool)))[:height, :width]
    share = nd.mean(zone, lab, index=np.arange(n + 1))
    dash = (candidate & (share < 0.5))[lab] & ink
    return dash, ink & ~dash


def preview_png(svg: str, width: int, height: int) -> bytes:
    """The cleaned drawing in grey on white, no longer than `PREVIEW_SIDE`."""
    import resvg_py

    scale = min(1.0, PREVIEW_SIDE / max(width, height))
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=round(width * scale), background="#ffffff"))
    out = io.BytesIO()
    with Image.open(io.BytesIO(png)) as im:
        im.convert("L").save(out, format="PNG", optimize=True)
    return out.getvalue()


def vectorise(
    data: bytes, page: int = 1, *, crop: Sequence[float] | None = None, potrace: str = "potrace", max_side: int = MAX_SIDE
) -> Vector:
    """The cleaned layered vector of one page of a scanned original, its drawing layers and its preview."""
    tracer = find_potrace(potrace)
    layers = clean_layers(grey_page(data, page, max_side, crop))
    height, width = layers["fine"].shape
    groups = {name: trace(name, layers[name], tracer) for name in LAYERS}
    dash, text = split_lettering(groups["lettering"], width, height)
    drawn = {**groups, "dash": trace("dash", dash, tracer, SPLIT_TURDSIZE)}
    drawn["text"] = trace("text", text, tracer, SPLIT_TURDSIZE)
    svg = _document("".join(groups[name] for name in LAYERS), width, height)
    drawing = _document("".join(drawn[name] for name in DRAWING_LAYERS), width, height)
    return Vector(svg, drawing, preview_png(svg, width, height), width, height)
