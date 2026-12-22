"""A composed poster SVG finished into a self-contained one: what the SVG rules forbid is dropped, every `<text>` is
turned into outlines with the bundled fonts, and the footer is set: the mark bottom left and the credit line bottom
right, in the poster's declared ink."""

# fontTools ships no types
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from minetl.core.errors import FacetFailedError

NS = "http://www.w3.org/2000/svg"
XL = "http://www.w3.org/1999/xlink"
ET.register_namespace("", NS)
ET.register_namespace("xlink", XL)
DROP = {"script", "image", "foreignObject", "a", "style", "animate", "animateTransform", "animateMotion", "set",
        "iframe", "audio", "video"}  # fmt: skip
TEXT_ATTRS = ("font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-anchor")
NOT_PATH_ATTRS = (*TEXT_ATTRS, "data-max-width", "x", "y", "dx", "dy", "textLength", "lengthAdjust")
SHAPES = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "use")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _tag(e: ET.Element) -> str:
    return e.tag.split("}")[-1]


class Fonts:
    """Bundled font files by family name; variable fonts are instanced at the asked weight."""

    def __init__(self, files: Sequence[Path]) -> None:
        self._families: dict[str, list[dict[str, Any]]] = {}
        self._cache: dict[tuple[str, int, bool], tuple[Any, Any, Any, int]] = {}
        for path in files:
            f: Any = TTFont(path, lazy=True)
            name = str(f["name"].getDebugName(16) or f["name"].getDebugName(1))
            sub = str(f["name"].getDebugName(17) or f["name"].getDebugName(2) or "").lower()
            entry = {"path": path, "var": "fvar" in f, "italic": "italic" in sub or "Italic" in path.name,
                     "weight": int(f["OS/2"].usWeightClass)}  # fmt: skip
            self._families.setdefault(name.lower(), []).append(entry)

    def get(self, family: str | None, weight: int, italic: bool) -> tuple[Any, Any, Any, int]:
        """(font, glyph set, character map, units per em)."""
        names = [n.strip().strip("'\"").lower() for n in (family or "").split(",")]
        key = next((n for n in names if n in self._families), None) or next(iter(self._families))
        k = (key, weight, italic)
        if k not in self._cache:
            faces = self._families[key]
            pool = [x for x in faces if x["italic"] == italic] or faces
            variable = next((x for x in pool if x["var"]), None)
            f: Any
            if variable:
                f = TTFont(variable["path"])
                axes = {a.axisTag: a for a in f["fvar"].axes}
                at = {t: a.defaultValue for t, a in axes.items()}
                if "wght" in axes:
                    at["wght"] = min(max(weight, axes["wght"].minValue), axes["wght"].maxValue)
                f = instancer.instantiateVariableFont(f, at)
            else:
                f = TTFont(min(pool, key=lambda x: abs(x["weight"] - weight))["path"])
            self._cache[k] = (f, f.getGlyphSet(), f.getBestCmap(), int(f["head"].unitsPerEm))
        return self._cache[k]


def _num(v: str | None, default: float = 0.0) -> float:
    m = re.match(r"\s*(-?[\d.]+(?:e-?\d+)?)", v or "")
    return float(m.group(1)) if m else default


def _outline(
    fonts: Fonts, s: str, x: float, y: float, size: float, family: str | None, weight: int, italic: bool,
    spacing: float, anchor: str,
) -> str:  # fmt: skip
    f, glyphs, cmap, upm = fonts.get(family, weight, italic)
    k = size / upm
    hm = f["hmtx"]
    names = [cmap.get(ord(ch)) or cmap.get(ord("?")) or ".notdef" for ch in s]
    advances = [hm[n][0] * k + spacing for n in names]
    total = sum(advances) - (spacing if advances else 0)
    cx = x - (total / 2 if anchor == "middle" else total if anchor == "end" else 0)
    pen: Any = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
    for n, a in zip(names, advances, strict=True):
        if n in glyphs:
            glyphs[n].draw(TransformPen(pen, (k, 0, 0, -k, cx, y)))
        cx += a
    return str(pen.getCommands())


def assemble(
    poster: str, canvas: tuple[int, int], credit: str, mark_svg: str, fonts: Fonts, credit_font: str,
    footer: float = 40, margin: float = 34,
) -> str:  # fmt: skip
    """The finished poster. Raises `FacetFailedError` for one that cannot be used (not XML, no drawing)."""
    width, height = canvas
    try:
        root = ET.fromstring(poster.strip())
    except ET.ParseError as exc:
        raise FacetFailedError(f"the poster is not well-formed XML: {exc}") from None
    if _tag(root) != "svg":
        raise FacetFailedError("the poster's root is not <svg>")
    root.set("viewBox", f"0 0 {width} {height}")
    for a in ("width", "height", "x", "y"):
        root.attrib.pop(a, None)
    parent = {c: p for p in root.iter() for c in p}
    for e in list(root.iter()):
        if _tag(e) in DROP:
            parent[e].remove(e)
            continue
        for a in list(e.attrib):
            local = a.split("}")[-1]
            if local.startswith("on") or local == "class" or (local == "href" and not e.attrib[a].startswith("#")):
                del e.attrib[a]
    parent = {c: p for p in root.iter() for c in p}

    def inherited(node: ET.Element | None, name: str) -> str | None:
        while node is not None:
            v = node.get(name)
            styled = node.get("style")
            if v is None and styled:
                m = re.search(rf"(?:^|;)\s*{name}\s*:\s*([^;]+)", styled)
                v = m.group(1).strip() if m else None
            if v is not None:
                return v
            node = parent.get(node)
        return None

    for e in [e for e in root.iter() if _tag(e) == "text"]:
        s = " ".join("".join(e.itertext()).split())
        size = _num(inherited(e, "font-size"), 16)
        w = inherited(e, "font-weight") or "400"
        weight = {"normal": 400, "bold": 700}.get(w, int(_num(w, 400)))
        sp = inherited(e, "letter-spacing") or "0"
        spacing = _num(sp) * (size if "em" in sp else 1)
        max_width = _num(e.get("data-max-width"))
        family, italic = inherited(e, "font-family"), (inherited(e, "font-style") or "") == "italic"
        if s and max_width:  # shrink to fit the width the layout allows
            f, _, cmap, upm = fonts.get(family, weight, italic)
            wide = sum(f["hmtx"][cmap.get(ord(ch)) or ".notdef"][0] * size / upm + spacing for ch in s)
            if wide > max_width:
                spacing *= max_width / wide
                size *= max_width / wide
        anchor = inherited(e, "text-anchor") or "start"
        d = (
            _outline(fonts, s, _num(e.get("x")), _num(e.get("y")), size, family, weight, italic, spacing, anchor)
            if s
            else ""
        )
        p = parent[e]
        i = list(p).index(e)
        path = ET.Element(f"{{{NS}}}path", {k: v for k, v in e.attrib.items() if k not in NOT_PATH_ATTRS})
        path.set("d", d)
        path.tail = e.tail
        p.remove(e)
        p.insert(i, path)

    declared = root.get("data-ink") or ""
    ink = declared if HEX.match(declared) else "#222222"
    mark = ET.fromstring(mark_svg)
    mark_height = [float(v) for v in (mark.get("viewBox") or "").split()[2:]][1]
    scale = 15.0 / mark_height
    group = ET.SubElement(root, f"{{{NS}}}g", {"id": "footer", "fill": ink})
    mark_ink = root.get("data-mark-ink") or ""
    placed = ET.SubElement(
        group,
        f"{{{NS}}}g",
        {
            "transform": f"translate({margin},{height - footer / 2 - 15.0 / 2 - 1:.1f}) scale({scale:.4f})",
            "opacity": "0.72",
            "fill": mark_ink if HEX.match(mark_ink) else ink,
        },
    )
    for c in list(mark):
        placed.append(c)
    for e in placed.iter():
        e.attrib.pop("fill", None)
    line = ET.SubElement(group, f"{{{NS}}}path", {"opacity": "0.8"})
    line.set("d", _outline(fonts, credit, width - margin, height - footer / 2 + 3.2, 9.5, credit_font, 500, False,
                           0.35, "end"))  # fmt: skip
    shapes = sum(1 for e in root.iter() if _tag(e) in SHAPES)
    if shapes < 4:
        raise FacetFailedError(f"only {shapes} drawn elements: not a poster")
    return ET.tostring(root, encoding="unicode")
