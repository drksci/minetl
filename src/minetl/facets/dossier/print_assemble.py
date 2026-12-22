"""A composed poster made safe and self-contained: what the SVG rules forbid is dropped, every `<text>` is set as
outlines of the vendored fonts (shrunk to `data-max-width`), and the footer (credit line and mark) is added."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from minetl.core.errors import FacetFailedError

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
DROP = frozenset(
    ("script", "image", "foreignObject", "a", "style", "animate", "animateTransform", "animateMotion", "set",
     "iframe", "audio", "video")  # fmt: skip
)
TEXT_ATTRS = ("font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-anchor",
              "data-max-width", "x", "y", "dx", "dy", "textLength", "lengthAdjust")  # fmt: skip
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MARK_HEIGHT, CREDIT_SIZE = 15.0, 9.5


class Fonts:
    """The font files of a folder by family name; a variable font is instanced at the weight asked."""

    def __init__(self, folder: Path) -> None:
        from fontTools.ttLib import TTFont  # pyright: ignore[reportMissingTypeStubs]

        self._families: dict[str, list[dict[str, Any]]] = {}
        self._cache: dict[tuple[str, int, bool], tuple[Any, Any, Any, int]] = {}
        for path in sorted(folder.glob("*.ttf")):
            font: Any = TTFont(path, lazy=True)
            name = str(font["name"].getDebugName(16) or font["name"].getDebugName(1))
            sub = str(font["name"].getDebugName(17) or font["name"].getDebugName(2) or "").lower()
            self._families.setdefault(name.lower(), []).append(
                {"path": path, "variable": "fvar" in font, "italic": "italic" in sub or "Italic" in path.name,
                 "weight": int(font["OS/2"].usWeightClass)}  # fmt: skip
            )

    def get(self, family: str | None, weight: int, italic: bool) -> tuple[Any, Any, Any, int]:
        """(font, glyph set, character map, units per em) of the first named family that is vendored."""
        from fontTools.ttLib import TTFont  # pyright: ignore[reportMissingTypeStubs]
        from fontTools.varLib import instancer  # pyright: ignore[reportMissingTypeStubs, reportUnknownVariableType]

        names = [n.strip().strip("'\"").lower() for n in (family or "").split(",")]
        key = next((n for n in names if n in self._families), None)
        if key is None:
            raise FacetFailedError(f"no vendored font for {family!r}")
        cached = self._cache.get((key, weight, italic))
        if cached is None:
            all_of = self._families[key]
            pool = [x for x in all_of if x["italic"] == italic] or all_of
            variable = next((x for x in pool if x["variable"]), None)
            if variable:
                font: Any = TTFont(variable["path"])
                axes = {a.axisTag: a for a in font["fvar"].axes}
                at = {tag: a.defaultValue for tag, a in axes.items()}
                if "wght" in axes:
                    at["wght"] = min(max(weight, axes["wght"].minValue), axes["wght"].maxValue)
                font = instancer.instantiateVariableFont(font, at)  # pyright: ignore[reportUnknownMemberType]
            else:
                font = TTFont(min(pool, key=lambda x: abs(x["weight"] - weight))["path"])
            cached = (font, font.getGlyphSet(), font.getBestCmap(), int(font["head"].unitsPerEm))
            self._cache[(key, weight, italic)] = cached
        return cached

    def width(self, text: str, size: float, family: str | None, weight: int, italic: bool, spacing: float) -> float:
        font, _, cmap, upm = self.get(family, weight, italic)
        advances = [font["hmtx"][_glyph(cmap, c)][0] * size / upm + spacing for c in text]
        return sum(advances) - (spacing if advances else 0.0)

    def outline(
        self, text: str, x: float, y: float, size: float, family: str | None, weight: int = 400,
        italic: bool = False, spacing: float = 0.0, anchor: str = "start",
    ) -> str:  # fmt: skip
        """Path data for one line on the baseline `y`. No shaping."""
        from fontTools.pens.svgPathPen import SVGPathPen  # pyright: ignore[reportMissingTypeStubs]
        from fontTools.pens.transformPen import TransformPen  # pyright: ignore[reportMissingTypeStubs]

        font, glyphs, cmap, upm = self.get(family, weight, italic)
        total = self.width(text, size, family, weight, italic, spacing)
        at = x - {"middle": total / 2, "end": total}.get(anchor, 0.0)
        k = size / upm
        pen: Any = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        for character in text:
            name = _glyph(cmap, character)
            if name in glyphs:
                glyphs[name].draw(TransformPen(pen, (k, 0, 0, -k, at, y)))
            at += font["hmtx"][name][0] * k + spacing
        return str(pen.getCommands())


def _glyph(cmap: Any, character: str) -> str:
    return str(cmap.get(ord(character)) or cmap.get(ord("?")) or ".notdef")


def _tag(e: ET.Element) -> str:
    return e.tag.split("}")[-1]


def _number(value: str | None, default: float = 0.0) -> float:
    m = re.match(r"\s*(-?[\d.]+(?:e-?\d+)?)", value or "")
    return float(m.group(1)) if m else default


def _sanitise(root: ET.Element) -> None:
    parents = {c: p for p in root.iter() for c in p}
    for e in list(root.iter()):
        if _tag(e) in DROP:
            parents[e].remove(e)
            continue
        for name in list(e.attrib):
            local = name.split("}")[-1]
            if local.startswith("on") or local == "class" or (local == "href" and not e.attrib[name].startswith("#")):
                del e.attrib[name]


def _set_text(root: ET.Element, fonts: Fonts) -> None:
    parents = {c: p for p in root.iter() for c in p}

    def inherited(e: ET.Element | None, name: str) -> str | None:
        while e is not None:
            value = e.get(name)
            if value is not None:
                return value
            e = parents.get(e)
        return None

    for e in [e for e in root.iter() if _tag(e) == "text"]:
        text = " ".join("".join(e.itertext()).split())
        size = _number(inherited(e, "font-size"), 16)
        named = inherited(e, "font-weight") or "400"
        weight = {"normal": 400, "bold": 700}.get(named, int(_number(named, 400)))
        spaced = inherited(e, "letter-spacing") or "0"
        spacing = _number(spaced) * (size if "em" in spaced else 1)
        family, italic = inherited(e, "font-family"), inherited(e, "font-style") == "italic"
        room = _number(e.get("data-max-width"))
        if text and room:  # shrink to the width the layout allows
            wide = fonts.width(text, size, family, weight, italic, spacing)
            if wide > room:
                size, spacing = size * room / wide, spacing * room / wide
        d = ""
        if text:
            d = fonts.outline(text, _number(e.get("x")), _number(e.get("y")), size, family, weight, italic, spacing,
                              inherited(e, "text-anchor") or "start")  # fmt: skip
        path = ET.Element(f"{{{NS}}}path", {k: v for k, v in e.attrib.items() if k not in TEXT_ATTRS})
        path.set("d", d)
        path.tail = e.tail
        parent = parents[e]
        at = list(parent).index(e)
        parent.remove(e)
        parent.insert(at, path)


def assemble(
    svg: str, canvas: tuple[int, int], credit: str, mark_svg: str, fonts: Fonts, credit_font: str,
    footer: float = 40, margin: float = 34,
) -> str:  # fmt: skip
    """The finished poster. Raises `FacetFailedError` for one that cannot be used (not XML, no drawing)."""
    width, height = canvas
    try:
        root = ET.fromstring(svg.strip())
    except ET.ParseError as exc:
        raise FacetFailedError(f"the poster is not well-formed XML: {exc}") from None
    if _tag(root) != "svg":
        raise FacetFailedError("the poster's root is not <svg>")
    root.set("viewBox", f"0 0 {width} {height}")
    for name in ("width", "height", "x", "y"):
        root.attrib.pop(name, None)
    _sanitise(root)
    _set_text(root, fonts)
    declared = root.get("data-ink") or ""
    ink = declared if HEX.match(declared) else "#222222"
    mark = ET.fromstring(mark_svg)
    mark_height = float((mark.get("viewBox") or "0 0 1 1").split()[3])
    group = ET.SubElement(root, f"{{{NS}}}g", {"id": "footer", "fill": ink})
    placed = ET.SubElement(
        group,
        f"{{{NS}}}g",
        {"transform": f"translate({margin},{height - footer / 2 - MARK_HEIGHT / 2 - 1:.1f}) "
                      f"scale({MARK_HEIGHT / mark_height:.4f})", "opacity": "0.72"},  # fmt: skip
    )
    for child in list(mark):
        placed.append(child)
    for e in placed.iter():
        e.attrib.pop("fill", None)
    line = ET.SubElement(group, f"{{{NS}}}path", {"opacity": "0.8"})
    line.set("d", fonts.outline(credit, width - margin, height - footer / 2 + 3.2, CREDIT_SIZE, credit_font, 500,
                                spacing=0.35, anchor="end"))  # fmt: skip
    drawn = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "use")
    if sum(1 for e in root.iter() if _tag(e) in drawn) < 4:
        raise FacetFailedError("the poster has nothing drawn on it")
    return ET.tostring(root, encoding="unicode")
