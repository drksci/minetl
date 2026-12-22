"""Text set as outlines from a font file, so a poster's SVG needs no font to render."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache(maxsize=16)
def _font(path: Path) -> tuple[Any, Any, Any, int]:
    from fontTools.ttLib import TTFont  # pyright: ignore[reportMissingTypeStubs]

    font: Any = TTFont(path)
    return font.getGlyphSet(), font.getBestCmap(), font["hmtx"], int(font["head"].unitsPerEm)


def _glyphs(text: str, cmap: Any) -> list[str]:
    return [cmap.get(ord(c), ".notdef") for c in text]


def width(text: str, font: Path, size: float, spacing: float = 0.0) -> float:
    _, cmap, hmtx, upm = _font(font)
    return sum(hmtx[g][0] * size / upm + spacing for g in _glyphs(text, cmap)) - (spacing if text else 0.0)


def outline(
    text: str,
    font: Path,
    size: float,
    x: float,
    y: float,
    fill: str,
    *,
    anchor: str = "start",
    spacing: float = 0.0,
    max_width: float | None = None,
) -> str:
    """`<path>` elements for one line on the baseline `y`; shrunk to `max_width` when it is wider. No shaping."""
    from fontTools.pens.svgPathPen import SVGPathPen  # pyright: ignore[reportMissingTypeStubs]

    glyph_set, cmap, hmtx, upm = _font(font)
    wide = width(text, font, size, spacing)
    if max_width is not None and wide > max_width:
        size, spacing, wide = size * max_width / wide, spacing * max_width / wide, max_width
    x -= {"start": 0.0, "middle": wide / 2, "end": wide}[anchor]
    scale = size / upm
    out: list[str] = []
    for g in _glyphs(text, cmap):
        pen: Any = SVGPathPen(glyph_set)
        glyph_set[g].draw(pen)
        d = pen.getCommands()
        if d:
            out.append(f'<path transform="matrix({scale:.5f} 0 0 {-scale:.5f} {x:.2f} {y:.2f})" d="{d}"/>')
        x += hmtx[g][0] * scale + spacing
    return f'<g fill="{fill}">{"".join(out)}</g>'
