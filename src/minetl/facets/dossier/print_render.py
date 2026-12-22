"""Colour variants of a sheet composed from its cleaned vector, and any poster SVG rendered to print and preview
pictures. Pure: the same inputs and `RENDERER_VERSION` give the same bytes."""

from __future__ import annotations

import io
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier import print_text
from minetl.facets.dossier.print_recipe import PrintSize, Variant

RENDERER_VERSION = "1"
CANVAS = (1414, 1000)  # landscape, ISO A ratio; portrait swaps the two
MARGIN = 34.0
FOOTER = 34.0  # the band under the border: credit line and mark
# stroke added to the filled outlines, canvas units, so lines hold their weight on paper
WEIGHTS = {"grid": 0.25, "fine": 0.9, "heavy": 0.7, "lettering": 0.45}
INKS = {"grid": "grid", "fine": "ink", "heavy": "accent", "lettering": "ink"}  # layer -> colour role
TITLE_BLOCK = (430.0, 114.0)
TITLE_FONT = "BarlowCondensed-Bold.ttf"
TEXT_FONT = "BarlowCondensed-Regular.ttf"
_GROUP = re.compile(r'<g id="(\w+)" transform="([^"]+)">(.*?)</g>', re.S)
_VIEWBOX = re.compile(r'viewBox="0 0 ([\d.]+) ([\d.]+)"')
_SCALE = re.compile(r"scale\(\s*([-\d.]+)")


@dataclass(frozen=True)
class Assets:
    """The vendored fonts and mark (catalog/minetl/prints/)."""

    fonts: Path
    mark_svg: str

    @classmethod
    def load(cls, catalog_dir: Path) -> Assets:
        base = catalog_dir / "minetl" / "prints"
        return cls(base / "fonts", (base / "drksci-mark.svg").read_text())


@dataclass(frozen=True)
class Lettering:
    title: str
    plan: str
    date: str | None
    credit: str


def orientation(width: float, height: float) -> tuple[str, tuple[int, int]]:
    long, short = CANVAS
    return ("portrait", (short, long)) if height > width else ("landscape", (long, short))


def title_block(text: Lettering, colours: Mapping[str, str], assets: Assets, right: float, bottom: float) -> str:
    """The drafting title block, its bottom-right corner at (`right`, `bottom`). A plain layout for now."""
    w, h = TITLE_BLOCK
    x, y = right - w, bottom - h
    title, body = assets.fonts / TITLE_FONT, assets.fonts / TEXT_FONT
    ink, room = colours["ink"], w - 28
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{colours["paper"]}" stroke="{ink}" stroke-width="2"/>',
        f'<path d="M{x} {y + 52}H{right}" stroke="{colours["accent"]}" stroke-width="3"/>',
        print_text.outline(text.title.upper(), title, 34, x + 14, y + 40, ink, spacing=1.0, max_width=room),
        print_text.outline(text.plan, body, 20, x + 14, y + 79, ink, max_width=room),
        print_text.outline(text.date or "", body, 18, x + 14, y + 103, colours["accent"], max_width=room),
    ]
    return "".join(parts)


def footer(credit: str, colour: str, assets: Assets, canvas: tuple[int, int]) -> str:
    """The credit line bottom left and the mark bottom right, under the border."""
    w, h = canvas
    mark_h = 18.0
    box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', assets.mark_svg)
    if box is None:
        raise FacetFailedError("the mark has no viewBox")
    mark_w = mark_h * float(box[1]) / float(box[2])
    inner = assets.mark_svg[assets.mark_svg.index(">") + 1 : assets.mark_svg.rindex("</svg>")]
    mark = (
        f'<svg x="{w - MARGIN - mark_w:.2f}" y="{h - MARGIN - mark_h + 9:.2f}" width="{mark_w:.2f}" '
        f'height="{mark_h}" viewBox="0 0 {box[1]} {box[2]}" fill="{colour}">{inner}</svg>'
    )
    line = print_text.outline(
        credit, assets.fonts / TEXT_FONT, 15, MARGIN, h - MARGIN + 7, colour, max_width=w - 3 * MARGIN - mark_w
    )
    return line + mark


def _plan(vector_svg: str, box: tuple[float, float, float, float], variant: Variant) -> str:
    """The vector's layers recoloured, emboldened and fitted into `box` (x, y, width, height)."""
    view = _VIEWBOX.search(vector_svg)
    if view is None:
        raise FacetFailedError("the vector has no viewBox")
    vw, vh = float(view[1]), float(view[2])
    x, y, w, h = box
    fit = min(w / vw, h / vh)
    colours = variant.colours or {}
    weights = {**WEIGHTS, **variant.weights}
    groups: list[str] = []
    for name, transform, paths in _GROUP.findall(vector_svg):
        local = _SCALE.search(transform)
        unit = fit * (abs(float(local[1])) if local else 1.0)  # canvas units per path unit
        colour = colours[INKS.get(name, "ink")]
        groups.append(
            f'<g transform="{transform}" fill="{colour}" stroke="{colour}" '
            f'stroke-width="{weights.get(name, 0.5) / unit:.2f}" stroke-linejoin="round">{paths}</g>'
        )
    if not groups:
        raise FacetFailedError("the vector has no layers")
    tx, ty = x + (w - vw * fit) / 2, y + (h - vh * fit) / 2
    return f'<g transform="translate({tx:.2f} {ty:.2f}) scale({fit:.6f})">{"".join(groups)}</g>'


def compose_colour(vector_svg: str, variant: Variant, text: Lettering, assets: Assets) -> str:
    """A colour variant: paper, a neat border, the plan, the title block bottom right, credit and mark."""
    colours = variant.colours
    if colours is None:
        raise FacetFailedError(f"variant {variant.key!r} has no colours")
    view = _VIEWBOX.search(vector_svg)
    if view is None:
        raise FacetFailedError("the vector has no viewBox")
    _, (w, h) = orientation(float(view[1]), float(view[2]))
    right, bottom = w - MARGIN, h - MARGIN - FOOTER + 14
    inner = 8.0
    plan_box = (MARGIN + 30, MARGIN + 30, w - 2 * MARGIN - 60, bottom - MARGIN - 60 - TITLE_BLOCK[1])
    border = (
        f'<g fill="none" stroke="{colours["ink"]}">'
        f'<rect x="{MARGIN}" y="{MARGIN}" width="{w - 2 * MARGIN}" height="{bottom - MARGIN}" stroke-width="3"/>'
        f'<rect x="{MARGIN + inner}" y="{MARGIN + inner}" width="{w - 2 * (MARGIN + inner)}" '
        f'height="{bottom - MARGIN - 2 * inner}" stroke-width="1"/></g>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
        f'<rect width="{w}" height="{h}" fill="{colours["paper"]}"/>'
        f"{_plan(vector_svg, plan_box, variant)}{border}"
        f"{title_block(text, colours, assets, right - inner, bottom - inner)}"
        f"{footer(text.credit, colours['ink'], assets, (w, h))}</svg>"
    )


def print_size(svg: str, size: PrintSize) -> tuple[int, int]:
    view = _VIEWBOX.search(svg)
    if view is None:
        raise FacetFailedError("the poster has no viewBox")
    if float(view[2]) > float(view[1]):
        return size.short_px, size.long_px
    return size.long_px, size.short_px


def rasterise(svg: str, width: int, height: int) -> bytes:
    """The print PNG, by resvg: the poster's text is outlines, so no system font is read."""
    import resvg_py

    root = re.sub(r'\s(width|height)="[^"]*"', "", svg[: svg.index(">")])
    sized = f'{root} width="{width}" height="{height}"{svg[svg.index(">") :]}'
    return bytes(resvg_py.svg_to_bytes(svg_string=sized, skip_system_fonts=True))


def preview(png: bytes, width: int, quality: int = 86) -> tuple[bytes, int, int]:
    """The WebP preview `width` pixels wide."""
    Image.MAX_IMAGE_PIXELS = 400_000_000
    with Image.open(io.BytesIO(png)) as im:
        height = round(im.height * width / im.width)
        small = im.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="WEBP", quality=quality, method=5)
    return out.getvalue(), width, height
