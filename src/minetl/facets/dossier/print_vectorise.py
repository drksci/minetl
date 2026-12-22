"""One plan scan vectorised into a clean, layered SVG (docs/minetl/PRINTS.md): `vectorise`, a pure function but for the
Potrace process (command line, 1.16): the same bytes, tracer and `VECTORISER_VERSION` give the same SVG.

Layers: `grid` (survey grid lines), `fine` (linework), `heavy` (thick strokes, hatched or filled bodies), `dash`
(dashed and dotted linework), `text` (handwriting and labels). The scan's sheet edge, margins, fold creases, blots and
specks are removed by rule; the whole sheet inside its outer border is kept. The root carries `data-full` (the size of
the upsampled scan) and `data-origin` (where the drawing sits in it), which place boxes given on the scan.
"""

# numpy, scipy and scikit-image ship partial types
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage
from skimage import filters, measure, morphology

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier.print_ink import ink_mask

VECTORISER_VERSION = "4"
LAYERS = ("grid", "fine", "heavy", "dash", "text")
UP = 1.5  # the ink mask is this many times the scan's pixels
_GROUP = re.compile(r'<g transform="([^"]+)"')
_PATH = re.compile(r'<path d="([^"]+)"')
Mask = NDArray[Any]
ndi: Any = ndimage  # its stubs do not type what these calls return


@dataclass(frozen=True)
class Vector:
    svg: str
    width: int
    height: int


def find_potrace(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise FacetFailedError(f"the Potrace command line is not installed: {name}")
    return found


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


def _upright(g: NDArray[np.float32]) -> NDArray[np.float32]:
    """The scan turned to the angle that sharpens the row and column projections of its ink."""
    k = 8  # paper tone and fold shadows: divide by a morphological background estimate
    bg = ndi.gaussian_filter(ndi.grey_closing(g[::k, ::k], size=(11, 11)), 3)
    bg = np.asarray(Image.fromarray(bg).resize((g.shape[1], g.shape[0]), Image.Resampling.BILINEAR))
    dark = 1 - np.clip(g / np.maximum(bg, 0.05), 0, 1)
    # ink by hysteresis: faint pencil joined to strong line survives, isolated mottle does not
    small = filters.apply_hysteresis_threshold(dark, 0.20, 0.42)[::4, ::4].astype(np.float32)

    def sharpness(angle: float) -> float:
        r = ndi.rotate(small, angle, reshape=False, order=0)
        return float(np.var(r.sum(1)) + np.var(r.sum(0)))

    skew = max((float(a) for a in np.arange(-1.5, 1.51, 0.05)), key=sharpness)
    return ndi.rotate(g, skew, reshape=False, order=1, mode="nearest") if abs(skew) >= 0.05 else g


def _without_creases(ink: Mask) -> None:
    """Fold creases, narrow bands dense with short fragments aligned along the fold: the fragments in them go; every
    line that crosses a crease stays."""
    height, width = ink.shape
    big = max(height, width)
    lab, n = ndi.label(ink, structure=np.ones((3, 3)))
    frag = np.zeros(n + 1, bool)
    for i, s in enumerate(ndi.find_objects(lab)):
        if max(s[0].stop - s[0].start, s[1].stop - s[1].start) < 0.012 * big:
            frag[i + 1] = True
    fr = frag[lab]
    folds: list[tuple[float, float, float, float]] = []
    bw = max(8, int(0.008 * width))
    colp = np.convolve(fr.sum(0).astype(float), np.ones(bw), "same")
    med = np.median(colp) + 1
    for c0, c1 in _line_positions(colp > 6 * med):
        rows = np.nonzero(fr[:, max(0, c0 - bw) : c1 + bw].any(1))[0]
        cell = max(1, int(0.005 * height))
        if (
            len(rows)
            and (rows[-1] - rows[0]) > 0.18 * height
            and (c1 - c0) < 0.012 * width
            and len(np.unique(rows // cell)) > 0.35 * (rows[-1] - rows[0]) / cell
        ):
            folds.append(((c0 - bw) / width, rows[0] / height, (c1 + bw) / width, rows[-1] / height))
    bh = max(8, int(0.008 * height))
    rowp = np.convolve(fr.sum(1).astype(float), np.ones(bh), "same")
    med = np.median(rowp) + 1
    for r0, r1 in _line_positions(rowp > 6 * med):
        cols = np.nonzero(fr[max(0, r0 - bh) : r1 + bh].any(0))[0]
        cell = max(1, int(0.005 * width))
        if (
            len(cols)
            and (cols[-1] - cols[0]) > 0.30 * width
            and (r1 - r0) < 0.012 * height
            and len(np.unique(cols // cell)) > 0.7 * (cols[-1] - cols[0]) / cell
        ):
            folds.append((cols[0] / width, (r0 - bh) / height, cols[-1] / width, (r1 + bh) / height))
    for x0, y0, x1, y1 in folds:
        sl = (
            slice(max(0, int(y0 * height)), int(y1 * height)),
            slice(max(0, int(x0 * width)), int(x1 * width)),
        )
        sub = ink[sl]
        if sub.size:
            ink[sl] = sub & ~fr[sl]


def _grid_and_interior(ink: Mask) -> tuple[Mask, tuple[int, int, int, int]]:
    """The survey grid's pixels, and (top, bottom, left, right) inside the outermost frame lines; `ink` is cut to it."""
    height, width = ink.shape
    # long lines (gap and skew tolerant): grid at 45 % of the sheet or more
    gh = ndi.binary_closing(ndi.binary_dilation(ink, structure=np.ones((5, 1), bool)), structure=np.ones((1, 61), bool))
    gv = ndi.binary_closing(ndi.binary_dilation(ink, structure=np.ones((1, 5), bool)), structure=np.ones((61, 1), bool))
    hor = _runs_at_least(gh, int(0.45 * width), 1) & ink
    ver = _runs_at_least(gv, int(0.45 * height), 0) & ink
    top, bot, left, right = 0, height, 0, width
    eh = _line_positions(_runs_at_least(gh, int(0.2 * width), 1).any(1))
    ev = _line_positions(_runs_at_least(gv, int(0.2 * height), 0).any(0))
    edge = 0.035
    t = [r for r in eh if r[1] < edge * height]
    b = [r for r in eh if r[0] > (1 - edge) * height]
    lft = [c for c in ev if c[1] < edge * width]
    rgt = [c for c in ev if c[0] > (1 - edge) * width]
    if t:
        top = t[-1][1] + 1
    if b:
        bot = b[0][0]
    if lft:
        left = lft[-1][1] + 1
    if rgt:
        right = rgt[0][0]
    inset = int(0.004 * max(height, width))
    interior = np.zeros_like(ink)
    interior[top + inset : bot - inset, left + inset : right - inset] = True
    ink &= interior
    hor &= interior
    ver &= interior
    return ndi.binary_dilation(hor | ver, iterations=1) & ink, (top, bot, left, right)


def _heavy(rest: Mask, big: int) -> Mask:
    """The thick strokes and filled bodies of `rest`; creases and blots among them are removed from `rest` too."""
    height, width = rest.shape
    sub = rest[::3, ::3]
    skeleton = morphology.skeletonize(sub)
    thick = 3 * float(np.median(ndi.distance_transform_edt(sub)[skeleton])) if skeleton.any() else 1.0
    r = max(2, round(thick * 2.2))
    core = ndi.binary_opening(rest, structure=morphology.disk(r))
    core = morphology.remove_small_objects(core, max_size=int((r * 6) ** 2 * 0.5))
    heavy = ndi.binary_dilation(core, iterations=2) & rest
    labels, _ = ndi.label(heavy, structure=np.ones((3, 3)))
    for p in measure.regionprops(labels):  # thin tall speckled bands are fold creases, not workings
        hh, ww = p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1]
        if (hh > 0.03 * height and ww < 0.006 * width and p.extent < 0.6) or (
            ww > 0.03 * width and hh < 0.006 * height and p.extent < 0.5
        ):
            sl = (slice(p.bbox[0], p.bbox[2]), slice(p.bbox[1], p.bbox[3]))
            rest[sl] &= ~(labels[sl] == p.label)
            heavy[sl] &= ~(labels[sl] == p.label)
    labels, n = ndi.label(heavy, structure=np.ones((3, 3)))
    if n:  # a small heavy blob on its own is a blot, not a working
        blot = np.array(
            [False]
            + [max(o[0].stop - o[0].start, o[1].stop - o[1].start) < 0.012 * big for o in ndi.find_objects(labels)]
        )
        rest &= ~blot[labels]
        heavy &= ~blot[labels]
    return heavy


def clean_layers(g: NDArray[np.float32]) -> tuple[dict[str, Mask], tuple[int, int], tuple[int, int]]:
    """(the drawing's ink as `grid`, `fine`, `heavy` and `lettering` masks, the upsampled scan's (width, height), the
    drawing's (x, y) origin in it)."""
    ink = ink_mask(_upright(g), UP, 0.05, 0.12, 0.58, 60, 2.0, 3.4)
    height, width = ink.shape
    big = max(height, width)
    _without_creases(ink)
    grid, (top, bot, left, right) = _grid_and_interior(ink)
    rest = (ink & ~grid)[top:bot, left:right]
    grid = grid[top:bot, left:right]
    h2, w2 = rest.shape
    heavy = _heavy(rest, big)
    rest2 = rest & ~heavy
    lab, n = ndi.label(rest2, structure=np.ones((3, 3)))
    text_size = 0.022 * big
    letter = np.zeros(n + 1, bool)
    speck = np.zeros(n + 1, bool)
    dashlike = np.zeros(n + 1, bool)
    for p in measure.regionprops(lab):
        hh, ww = p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1]
        if max(hh, ww) < text_size:
            (letter if p.area > 20 else speck)[p.label] = True
            if p.axis_major_length >= 3 * max(p.axis_minor_length, 1.0) and p.axis_major_length > 0.0025 * big:
                dashlike[p.label] = True
    lettering = letter[lab]
    strokes = dashlike[lab] & lettering
    lettering = lettering & ~strokes
    f = 4
    clusters, m = ndi.label(ndi.binary_dilation(lettering[::f, ::f], iterations=max(2, int(0.005 * big / f))))
    if m:
        area = np.asarray(ndi.sum(lettering[::f, ::f], clusters, index=np.arange(1, m + 1))) * f * f
        lone = np.concatenate(([False], area < 0.00003 * big * big))[clusters]
        lone = np.kron(lone, np.ones((f, f), bool))[:h2, :w2]
        lone = np.pad(lone, ((0, h2 - lone.shape[0]), (0, w2 - lone.shape[1])))
        lettering &= ~lone
    lettering |= strokes
    fine = rest2 & ~letter[lab] & ~speck[lab]
    if not (fine.any() or heavy.any() or lettering.any()):
        raise FacetFailedError("no drawing was found on the sheet")
    return {"grid": grid, "fine": fine, "heavy": heavy, "lettering": lettering}, (width, height), (left, top)


def _trace(mask: Mask, potrace: str, turdsize: int, tolerance: float) -> tuple[str, str]:
    """(the group transform, the path elements) Potrace draws for a mask: smooth Bezier outlines; `turdsize` drops
    specks below that area."""
    with tempfile.TemporaryDirectory() as folder:
        pbm, out = Path(folder) / "mask.pbm", Path(folder) / "mask.svg"
        Image.fromarray(np.where(mask, 0, 255).astype(np.uint8)).convert("1").save(pbm)
        command = [potrace, "-s", "-o", str(out), "--turdsize", str(turdsize), "--alphamax", "1.0",
                   "--opttolerance", str(tolerance), "--flat", str(pbm)]  # fmt: skip
        subprocess.run(command, check=True, capture_output=True)
        body = out.read_text()
    transform = _GROUP.search(body)
    if transform is None:
        raise FacetFailedError("Potrace drew no group")
    return transform[1], "".join(f'<path d="{" ".join(d.split())}"/>' for d in _PATH.findall(body))


def _group(name: str, traced: tuple[str, str]) -> str:
    return f'<g id="{name}" transform="{traced[0]}">{traced[1]}</g>'


def split_lettering(traced: tuple[str, str], width: int, height: int) -> tuple[Mask, Mask]:
    """The lettering as `dash` (dashed and dotted linework: thin, straight marks away from dense text) and `text`."""
    import resvg_py

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
        f'<rect width="{width}" height="{height}" fill="#fff"/><g transform="{traced[0]}">{traced[1]}</g></svg>'
    )
    Image.MAX_IMAGE_PIXELS = None
    m = np.asarray(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg)))).convert("L")) < 128
    lab, n = ndi.label(m, structure=np.ones((3, 3)))
    candidate = np.zeros(n + 1, bool)
    for p in measure.regionprops(lab):
        minor, major = p.axis_minor_length, p.axis_major_length
        if (minor < 11 and major > 2.0 * max(minor, 1) and p.solidity > 0.72) or p.area < 70:
            candidate[p.label] = True
    glyph = ~candidate[lab] & m
    zone = ndi.binary_dilation(glyph[::4, ::4], iterations=7)  # ~28 px around real glyphs is text territory
    zone = np.kron(zone, np.ones((4, 4), bool))[:height, :width]
    frac = np.asarray(ndi.mean(zone, lab, index=np.arange(n + 1)))
    is_dash = candidate & (frac < 0.5)
    dash = is_dash[lab] & m
    return dash, m & ~dash


def vectorise(data: bytes, *, potrace: str) -> Vector:
    """The cleaned layered vector of one scanned image."""
    tracer = find_potrace(potrace)
    Image.MAX_IMAGE_PIXELS = None  # map sheets are large scans, from a known publisher
    with Image.open(io.BytesIO(data)) as im:
        g = np.asarray(im.convert("L"), dtype=np.float32) / 255.0
    layers, (full_w, full_h), (x0, y0) = clean_layers(g)
    height, width = layers["grid"].shape
    traced: Mapping[str, tuple[str, str]] = {name: _trace(mask, tracer, 8, 0.1) for name, mask in layers.items()}
    dash, text = split_lettering(traced["lettering"], width, height)
    groups = [_group(name, traced[name]) for name in ("grid", "fine", "heavy")]
    groups += [_group("dash", _trace(dash, tracer, 4, 0.2)), _group("text", _trace(text, tracer, 4, 0.2))]
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'data-full="{full_w} {full_h}" data-origin="{x0} {y0}">'
    )
    return Vector(head + "\n".join(groups) + "</svg>", width, height)
