"""A poster composed from a sheet's drawing layers: the plan itself, painted in a style's palette, stroke weights,
joins, type and layout. Nothing is drawn that is not on the plan except the title block and the style's flat accent.
Deterministic. The result still holds `<text>`; `print_assemble` sets it as outlines and adds the footer."""

from __future__ import annotations

import ast
import html
import io
import re
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
from PIL import Image

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier.print_recipe import Recipe, Style, Variant

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
TUNABLE = ("paper", "line", "line2", "accent")
LINE_CONTRAST, DASH_CONTRAST = 2.5, 1.8  # a tuned palette below these falls back to the style's own
CLEAR = 0.006  # the ink share under which a corner can take the title block
_VIEWBOX = re.compile(r'viewBox="0 0 ([\d.]+) ([\d.]+)"')
_LAYER = re.compile(r'<g id="(\w+)"(?: transform="([^"]*)")?>(.*?)</g>', re.S)
_SLOT = re.compile(r"\{\{(.+?)\}\}")
_PAINT = {"grid": "grid", "dash": "line2", "fine": "line", "heavy": "line", "text": "text"}  # layer -> role
_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.IfExp, ast.Compare, ast.Name, ast.Constant, ast.Load, ast.Add,
            ast.Sub, ast.Mult, ast.Div, ast.USub, ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.Eq, ast.NotEq)  # fmt: skip


@dataclass(frozen=True)
class Sheet:
    title: str
    plan: str
    date: str | None
    scale: str | None
    credit: str


@dataclass(frozen=True)
class Composed:
    svg: str
    orientation: str
    canvas: tuple[int, int]
    palette: dict[str, str]  # paper, line, line2, accent, text
    tuned: bool  # any value of a tuning answer was used
    title: str
    plan: str
    date: str | None


def luminance(colour: str) -> float:
    def channel(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(int(a[i : i + 2], 16) * (1 - t) + int(b[i : i + 2], 16) * t):02X}" for i in (1, 3, 5))


def expression(source: str, names: Mapping[str, Any]) -> str:
    """A fragment's `{{...}}`: arithmetic, comparisons and a conditional over the layout names; no calls."""
    tree = ast.parse(source.strip(), mode="eval")
    if not all(isinstance(n, _ALLOWED) for n in ast.walk(tree)):
        raise FacetFailedError(f"not allowed in a fragment: {source}")
    value = eval(compile(tree, "fragment", "eval"), {"__builtins__": {}}, dict(names))
    return f"{value:.1f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def two_lines(text: str, width: int = 46) -> list[str]:
    lines = textwrap.wrap(text, width)
    return [*lines, "", ""][:2] if len(lines) <= 2 else [lines[0], " ".join(lines[1:])]


def palette(variant: Variant, style: Style, tuned: Mapping[str, Any] | None, recipe: Recipe) -> tuple[dict[str, str], bool]:
    """The variant's colours, and whether a tuned value is among them."""
    colours = dict(style.defaults)
    used = False
    if variant.colours != "style":
        colours.update(variant.colours)
    else:  # the answer picks within the style's family; anything else falls back to the default
        picked = {k: str(v) for k, v in (tuned or {}).items() if k in TUNABLE and HEX.match(str(v))}
        if picked:
            colours.update(picked)
            colours["grid"] = mix(colours["paper"], colours["line"], 0.3)
            used = True
    if (
        contrast(colours["paper"], colours["line"]) < LINE_CONTRAST
        or contrast(colours["paper"], colours["line2"]) < DASH_CONTRAST
    ):
        colours, used = dict(style.defaults), False
    dark, light = recipe.text.dark, recipe.text.light
    colours["text"] = dark if contrast(colours["paper"], dark) >= contrast(colours["paper"], light) else light
    return colours, used


@dataclass(frozen=True)
class Layout:
    scale: float
    px: float
    py: float
    x0: float
    y0: float
    corner: tuple[float, float, int, int]  # the title block's top left, and which way it faces
    footer_top: float


def layout(layers: str, canvas: tuple[int, int], style: Style, footer: float) -> Layout:
    """The plan keeps its composition and fills the sheet inside the margins; the title block takes the first clear
    corner, or a strip under the plan when none is."""
    import resvg_py

    width, height = canvas
    margin, tw, th = style.margin, style.title.w, style.title.h
    footer_top = height - footer
    view = _VIEWBOX.search(layers)
    if view is None:
        raise FacetFailedError("the drawing has no viewBox")
    vw, vh = float(view[1]), float(view[2])
    bare = re.sub(r'<g id="grid".*?</g>', "", layers, flags=re.S)
    png = bytes(resvg_py.svg_to_bytes(svg_string=bare, width=900, background="#ffffff"))
    ink = np.asarray(Image.open(io.BytesIO(png)).convert("L")) < 140
    k = vw / ink.shape[1]
    ys, xs = np.nonzero(ink)
    if not len(xs):
        raise FacetFailedError("the drawing is empty")
    pad = 0.012 * vw
    x0, x1 = max(0.0, float(xs.min()) * k - pad), min(vw, float(xs.max()) * k + pad)
    y0, y1 = max(0.0, float(ys.min()) * k - pad), min(vh, float(ys.max()) * k + pad)

    def place(bottom: float) -> tuple[float, float, float]:
        aw, ah = width - 2 * margin, bottom - margin
        s = min(aw / (x1 - x0), ah / (y1 - y0))
        return s, margin + (aw - s * (x1 - x0)) / 2, margin + (ah - s * (y1 - y0)) / 2

    def density(s: float, px: float, py: float, bx: float, by: float) -> float:
        u0, u1 = (bx - 14 - px) / s + x0, (bx + tw + 14 - px) / s + x0
        v0, v1 = (by - 14 - py) / s + y0, (by + th + 14 - py) / s + y0
        a = ink[max(0, int(v0 / k)) : max(0, int(v1 / k)), max(0, int(u0 / k)) : max(0, int(u1 / k))]
        return float(a.mean()) if a.size else 0.0

    s, px, py = place(footer_top - 10)
    low, right = footer_top - 14 - th, width - margin - tw
    corners = [(right, low, -1, -1), (margin, low, 1, -1), (right, margin, -1, 1), (margin, margin, 1, 1)]
    best = next((c for c in corners if density(s, px, py, c[0], c[1]) < CLEAR), None)
    if best is None:
        s, px, py = place(footer_top - 14 - th - 16)
        best = corners[0]
    return Layout(s, px, py, x0, y0, best, footer_top)


def compose(
    layers: str, sheet: Sheet, recipe: Recipe, variant: Variant, tuning: Mapping[str, Any] | None
) -> Composed:
    """One variant of a sheet; `tuning` is the sheet's `print_tuning` answer, or None for the style's defaults."""
    view = _VIEWBOX.search(layers)
    if view is None:
        raise FacetFailedError("the drawing has no viewBox")
    orientation = "landscape" if float(view[1]) >= float(view[2]) else "portrait"
    canvas = recipe.canvas.landscape if orientation == "landscape" else recipe.canvas.portrait
    width, height = canvas
    style, heat = recipe.styles[variant.style], variant.heat
    answer = tuning or {}
    chosen = cast("Mapping[str, Any]", cast("Mapping[str, Any]", answer.get("variants") or {}).get(variant.key) or {})
    colours, tuned = palette(variant, style, cast("Mapping[str, Any] | None", chosen.get("colours")), recipe)
    dark, light = recipe.text.dark, recipe.text.light
    on_accent = dark if contrast(colours["accent"], dark) >= contrast(colours["accent"], light) else light
    place = layout(layers, canvas, style, recipe.footer.height)
    bx, by, sx, sy = place.corner

    lettered = cast("Mapping[str, Any]", answer.get("title") or {})
    title = str(lettered.get("title") or sheet.title)
    lines = [str(x) for x in cast("list[Any]", lettered.get("plan_lines") or [])] or two_lines(sheet.plan)
    plan1, plan2 = [*lines, "", ""][:2]
    date = str(lettered.get("date") or sheet.date or "")
    dateline = " · ".join(x for x in (date, sheet.scale or "") if x)
    tuned = tuned or any(lettered.get(k) for k in ("title", "plan_lines", "date"))

    names: dict[str, Any] = {
        "W": width, "H": height, "M": style.margin, "FY": place.footer_top, "bx": bx, "by": by,
        "bw": style.title.w, "bh": style.title.h, "sx": sx, "sy": sy, "heat": heat,
        "tx": colours["text"], "ta": on_accent, **{r: colours[r] for r in ("paper", "line", "line2", "accent", "grid")},
    }  # fmt: skip
    for key, value in (("title", title), ("plan1", plan1), ("plan2", plan2), ("dateline", dateline)):
        names[key] = html.escape(value)
        names[key.upper()] = html.escape(value.upper())
    names["title_lower"] = html.escape(title.lower())
    fragments = "".join(
        _SLOT.sub(lambda m: expression(m.group(1), names), f.svg) for f in style.fragments if heat in f.heat
    )

    found = {name: (transform, body) for name, transform, body in _LAYER.findall(layers)}
    plan: list[str] = []
    for name in ("grid", "dash", "fine", "heavy", "text"):
        if name in found:
            colour = colours[_PAINT[name]]
            transform, body = found[name]
            plan.append(
                f'<g id="{name}" fill="{colour}" stroke="{colour}" stroke-width="{style.stroke[name] * 10:.0f}" '
                f'stroke-linejoin="{style.join}" transform="{transform}">{body}</g>'
            )
    if not plan:
        raise FacetFailedError("the drawing has no layers")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" data-variant="{variant.key}" '
        f'data-paper="{colours["paper"]}" data-ink="{colours["text"]}" '
        f'data-accents="{colours["line"]},{colours["line2"]},{colours["accent"]}">'
        f'<rect width="{width}" height="{height}" fill="{colours["paper"]}"/>'
        f'<g id="plan" transform="translate({place.px:.2f},{place.py:.2f}) scale({place.scale:.5f}) '
        f'translate({-place.x0:.1f},{-place.y0:.1f})">{"".join(plan)}</g>'
        f'<g id="title"><rect x="{bx - 12}" y="{by - 12}" width="{style.title.w + 24}" height="{style.title.h + 24}" '
        f'fill="{colours["paper"]}"/>{fragments}</g></svg>'
    )
    kept = {r: colours[r] for r in ("paper", "line", "line2", "accent", "text")}
    plan_words = " ".join(x for x in lines if x) if lettered.get("plan_lines") else sheet.plan
    return Composed(svg, orientation, canvas, kept, bool(tuned), title, plan_words, date or None)
