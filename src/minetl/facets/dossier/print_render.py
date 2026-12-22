"""The poster renderer (docs/minetl/PRINTS.md): one plan, one style specification, one flat SVG, and its rasters. Pure:
the same inputs and `RENDERER_VERSION` give the same bytes. Storing them is the caller's.

The plan is the scan's own cleaned linework (the vector layers), with its own lettering and title box. The style is
applied as data: ground and line colours, line weight and joins (or the inline), where and how the plan sits on the
sheet, the style's head (the title in its typeface) and one piece of flat signature geometry. Nothing is redrawn and
nothing is added but that head, that geometry, the credit line and the mark. All type is plain black or white.
"""

from __future__ import annotations

import ast
import html
import io
import math
import re
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
import yaml
from PIL import Image

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier.print_assemble import Fonts, assemble

RENDERER_VERSION = "3"
HEXC = re.compile(r"^#[0-9a-fA-F]{6}$")
HEAT = {1: (0.0, 0.72), 2: (0.8, 0.86), 3: (1.0, 1.0)}  # heat: (accent size, title size)
PAPER_MM = {"A2": (420, 594), "A3": (297, 420), "A4": (210, 297)}
EXTENT_PX = 900
_VIEWBOX = re.compile(r'viewBox="([^"]+)"')
_LAYER = re.compile(r'<g id="(\w+)"(?: transform="([^"]*)")?>(.*?)</g>', re.S)
_FULL = re.compile(r'data-full="([\d.]+) ([\d.]+)" data-origin="([\d.]+) ([\d.]+)"')
_SLOT = re.compile(r"\{\{(.+?)\}\}")
_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.IfExp, ast.Compare, ast.Name, ast.Constant, ast.Load, ast.Add,
            ast.Sub, ast.Mult, ast.Div, ast.USub, ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.Eq, ast.NotEq)  # fmt: skip


@dataclass(frozen=True)
class Assets:
    """The vendored fonts and mark (catalog/minetl/prints/)."""

    fonts: Fonts
    mark_svg: str

    @classmethod
    def load(cls, catalog_dir: Path) -> Assets:
        base = catalog_dir / "minetl" / "prints"
        return cls(Fonts(sorted((base / "fonts").glob("*.ttf"))), (base / "drksci-mark.svg").read_text())


@dataclass(frozen=True)
class Pictures:
    png: bytes
    print_w: int
    print_h: int
    webp: bytes
    preview_w: int
    preview_h: int


def read_recipe(catalog_dir: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(recipe, style id -> card) as they are in the catalogue (catalog/minetl/prints/)."""
    base = catalog_dir / "minetl" / "prints"
    cards = [yaml.safe_load(p.read_text()) for p in sorted((base / "styles").glob("*.yaml"))]
    return yaml.safe_load((base / "recipe.yaml").read_text()), {str(c["id"]): c for c in cards}


def _lum(c: str) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (int(c[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(int(a[i : i + 2], 16) * (1 - t) + int(b[i : i + 2], 16) * t):02X}" for i in (1, 3, 5))


def _achromatic(text: Mapping[str, str], *grounds: str) -> str:
    """Black or white, whichever reads best on every ground it has to cross."""
    return max((text["dark"], text["light"]), key=lambda c: min(_contrast(c, g) for g in grounds))


def _expression(source: str, names: Mapping[str, Any]) -> str:
    """A fragment's {{...}}: arithmetic, comparisons and a conditional over the layout variables; no calls."""
    tree = ast.parse(source.strip(), mode="eval")
    if not all(isinstance(n, _ALLOWED) for n in ast.walk(tree)):
        raise FacetFailedError(f"not allowed in a fragment: {source}")
    v = eval(compile(tree, "fragment", "eval"), {"__builtins__": {}}, dict(names))
    return f"{v:.1f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def _fill(fragment: str, names: Mapping[str, Any]) -> str:
    return _SLOT.sub(lambda m: _expression(m.group(1), names), fragment)


def _clamp(v: Any, low: float, high: float, default: float) -> float:
    try:
        number = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(number) else min(high, max(low, number))


def _mapping(v: Any) -> Mapping[str, Any]:
    return cast("Mapping[str, Any]", v) if isinstance(v, Mapping) else {}


def _viewbox(layers: str) -> list[float]:
    found = _VIEWBOX.search(layers)
    if found is None:
        raise FacetFailedError("the drawing has no viewBox")
    return [float(v) for v in found[1].split()]


def _extent(layers: str) -> tuple[float, float, float, float]:
    """The drawn extent of the plan in its own units (ink of every layer)."""
    import resvg_py

    vb = _viewbox(layers)
    png = bytes(resvg_py.svg_to_bytes(svg_string=layers, width=EXTENT_PX, background="#ffffff"))
    ink = np.asarray(Image.open(io.BytesIO(png)).convert("L")) < 140
    k = vb[2] / ink.shape[1]
    ys, xs = np.nonzero(ink)
    if not len(xs):
        return 0.0, 0.0, vb[2], vb[3]
    pad = 0.006 * vb[2]
    return (
        max(0.0, float(xs.min()) * k - pad),
        max(0.0, float(ys.min()) * k - pad),
        min(vb[2], float(xs.max()) * k + pad),
        min(vb[3], float(ys.max()) * k + pad),
    )


def _without(body: str, boxes: list[tuple[float, float, float, float]], height: float) -> str:
    """The layer without the subpaths that start inside a box (boxes in layer pixels; Potrace units are tenths, y up)"""

    def keep(d: str) -> str:
        out: list[str] = []
        sx, sy = 0.0, 0.0
        for sub in re.findall(r"[Mm][^Mm]*", d):
            m = re.match(r"[Mm]\s*(-?\d+\.?\d*)[\s,]+(-?\d+\.?\d*)", sub)
            if m is None:
                continue
            x, y = float(m.group(1)), float(m.group(2))
            if sub[0] == "m":
                x, y = sx + x, sy + y
            sx, sy = x, y
            px, py = x / 10, height - y / 10
            if not any(b[0] <= px <= b[2] and b[1] <= py <= b[3] for b in boxes):
                out.append(f"M{x:g} {y:g}" + sub[m.end() :])
        return " ".join(out)

    return re.sub(r'd="([^"]+)"', lambda m: f'd="{keep(m.group(1))}"', body)


def _colours(style: Mapping[str, Any], variant: Mapping[str, Any], spec: Mapping[str, Any]) -> dict[str, str]:
    col: dict[str, str] = dict(style["defaults"])
    col.update(cast("Mapping[str, str]", _mapping(variant.get("colours"))))
    picked = {
        k: v.upper()
        for k, v in _mapping(spec.get("colours")).items()
        if k in ("paper", "line", "line2", "accent") and isinstance(v, str) and HEXC.match(v)
    }
    trial = {**col, **picked}
    # a specification the sheet cannot carry falls back to the style's own scheme, never to an unreadable print
    if (
        _contrast(trial["paper"], trial["line"]) >= 2.2
        and _contrast(trial["paper"], trial["line2"]) >= 1.7
        and _contrast(trial["paper"], trial["accent"]) >= 1.15
    ):
        col = trial
    col["grid"] = _mix(col["paper"], col["line"], 0.38)
    return col


def render(
    layers_svg: str, sheet: Mapping[str, Any], recipe: Mapping[str, Any], style: Mapping[str, Any],
    variant: Mapping[str, Any], spec: Mapping[str, Any] | None, assets: Assets,
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """One variant of a sheet as a finished, self-contained SVG, and what it used: `colours`, `text`, `heat`, `accent`,
    `rotate`, `scale`, `orientation`, `renderer`, and the `title`, `plan` and `date` as set.

    `sheet` holds title, plan, date, place and `source` (the credit line); `spec` is the style answer for this variant
    plus the sheet-level `title` and `remove`, or None for the style's defaults."""
    spec = spec or {}
    layers = layers_svg
    vb = _viewbox(layers)
    orientation = "landscape" if vb[2] >= vb[3] else "portrait"
    width, height = cast("list[int]", recipe["canvas"][orientation])
    footer_top = height - recipe["footer"]["height"]
    heat = int(variant["heat"])
    col = _colours(style, variant, spec)
    text = cast("Mapping[str, str]", recipe["text"])
    # the one piece of geometry
    forms = cast("Mapping[str, Any]", style.get("accents") or {})
    asked = _mapping(spec.get("accent"))
    form = asked.get("form") if asked.get("form") in forms else (next(iter(forms)) if forms else None)
    accent_k, head_k = HEAT[heat]
    k = accent_k * _clamp(asked.get("size"), 0.7, 1.4, 1.0)
    accent = cast("Mapping[str, Any]", forms[str(form)]) if form and k > 0 else None
    # where the plan sits
    bx0, by0, bx1, by1 = style["plan_box"]
    lay = _mapping(spec.get("layout"))
    rot_min, rot_max, rot_default = style.get("rotate", [0, 0, 0])
    rot = _clamp(lay.get("rotate"), rot_min, rot_max, rot_default) if (rot_min or rot_max) else 0.0
    shrink = _clamp(lay.get("scale"), 0.8, 1.0, 1.0)
    x0, y0, x1, y1 = _extent(layers)
    pw, ph = x1 - x0, y1 - y0
    c, sn = abs(math.cos(math.radians(rot))), abs(math.sin(math.radians(rot)))
    aw, ah = (bx1 - bx0) * width, (by1 - by0) * footer_top
    s = shrink * min(aw / (pw * c + ph * sn), ah / (pw * sn + ph * c))
    cx, cy = (bx0 + bx1) / 2 * width, (by0 + by1) / 2 * footer_top
    # type: black or white on what it crosses
    over = bool(accent and accent.get("over_plan"))
    tx = _achromatic(text, col["paper"], col["accent"]) if over else _achromatic(text, col["paper"])
    ta = _achromatic(text, col["accent"])
    clip = ""
    if over and (
        min(_contrast(tx, col["accent"]), _contrast(tx, col["paper"])) < 2.4
        or _contrast(col["line"], col["accent"]) < 1.6
    ):
        # the geometry would swallow the drawing: it stops at the plan's edge instead
        tx = _achromatic(text, col["paper"])
        hw, hh = s * pw / 2, s * ph / 2
        clip = (
            f'<clipPath id="off-plan"><path clip-rule="evenodd" d="M0,0H{width}V{height}H0Z '
            f'M{cx - hw:.1f},{cy - hh:.1f}h{2 * hw:.1f}v{2 * hh:.1f}h{-2 * hw:.1f}Z" '
            f'transform="rotate({rot:.2f} {cx:.1f} {cy:.1f})"/></clipPath>'
        )
    t = _mapping(spec.get("title"))
    title = str(t.get("title") or sheet["title"]).strip()
    given = cast("list[Any]", t.get("lines")) if isinstance(t.get("lines"), list) else []
    lines = [str(x) for x in given if str(x).strip()][:3] or textwrap.wrap(title, 12)[:3]
    two = lines if len(lines) <= 2 else [lines[0], " ".join(lines[1:])]
    sub = str(t.get("sub") or sheet.get("plan") or "").strip()[:90]
    date = str((t.get("date") if "date" in t else sheet.get("date")) or "")
    place = str(sheet.get("place") or "")
    subline = " · ".join(x for x in (sub, date) if x)
    wrapped = textwrap.wrap(sub, 30)
    sub1, sub2 = ([*wrapped, "", ""])[:2] if len(wrapped) <= 2 else (wrapped[0], " ".join(wrapped[1:]))
    names: dict[str, Any] = dict(
        W=width, H=height, FY=footer_top, heat=heat, k=k if k > 0 else 1.0,
        hs=head_k * _clamp(spec.get("title_size"), 0.8, 1.3, 1.0), tx=tx, ta=ta, **col,
    )  # fmt: skip
    words = dict(
        title=title, t1=([*lines, "", "", ""])[0], t2=([*lines, "", "", ""])[1], t3=([*lines, "", "", ""])[2],
        T1=([*two, ""])[0].upper(), T2=([*two, ""])[1].upper(), sub1=sub1, sub2=sub2, subline=subline,
        dateline=" · ".join(x for x in (date, place) if x),
    )  # fmt: skip
    for key, v in words.items():
        names[key] = html.escape(v)
    names.update(
        TITLE=html.escape(title.upper()), SUBLINE=html.escape(subline.upper()), title_lower=html.escape(title.lower())
    )
    heads: list[str] = []
    for head in cast("list[Mapping[str, Any]]", style.get("head") or []):
        if heat in head["heat"]:
            names["th"] = ta if accent and _mapping(head.get("on")).get(str(form)) == "ta" else tx
            heads.append(_fill(str(head["svg"]), names))
    geo = _fill(str(accent["svg"]), names) if accent else ""
    if geo and clip:
        geo = f'<g clip-path="url(#off-plan)">{geo}</g>'
    # the linework
    found = {key: (tr, body) for key, tr, body in _LAYER.findall(layers)}
    full = _FULL.search(layers)
    boxes: list[tuple[float, float, float, float]] = []
    if full:  # what was never the draftsman's: stamps and registry marks boxed on the scan, as fractions of it
        fw, fh, ox, oy = (float(v) for v in full.groups())
        for b in cast("list[Any]", spec.get("remove") or [])[:8]:
            if not isinstance(b, (list, tuple)):
                continue
            box: list[Any] = list(cast("list[Any]", b))
            if (
                len(box) == 4
                and all(isinstance(v, (int, float)) for v in box)
                and (box[2] - box[0]) * (box[3] - box[1]) < 0.03
            ):
                boxes.append(
                    (box[0] * fw - ox - 0.006 * fw, box[1] * fh - oy - 0.006 * fw,
                     box[2] * fw - ox + 0.006 * fw, box[3] * fh - oy + 0.006 * fw)
                )  # fmt: skip
    if boxes:
        found = {
            key: (tr, body if key == "grid" else _without(body, boxes, vb[3])) for key, (tr, body) in found.items()
        }
    st = style["stroke"]
    ln = _mapping(spec.get("line"))
    wk = _clamp(ln.get("weight"), 0.7, 1.3, 1.0)
    hv = _clamp(ln.get("heavy"), 1.0, 2.0, 1.0)
    unit = 10 / s  # Potrace units per poster unit
    join = style["join"]

    def group(key: str, colour: str, w: float, extra: str = "") -> str:
        tr, body = found[key]
        cap = "round" if join == "round" else "butt"
        return (
            f'<g id="{key}{extra}" fill="{colour}" stroke="{colour}" stroke-width="{max(0.0, w) * unit:.1f}" '
            f'stroke-linejoin="{join}" stroke-linecap="{cap}" transform="{tr}">{body}</g>'
        )

    plan: list[str] = []
    if "grid" in found:
        plan.append(group("grid", col["grid"], st["grid"]))
    for key, colour, w in (
        ("dash", col["line2"], st["dash"] * wk),
        ("fine", col["line"], st["fine"] * wk),
        ("heavy", col["line"], st["heavy"] * wk * hv),
    ):
        if key not in found:
            continue
        plan.append(group(key, colour, w))
        if style.get("inline") and key != "dash":  # every line drawn as two fine parallel lines
            plan.append(group(key, col["paper"], w * 0.42, "-inline"))
    if "text" in found:
        plan.append(group("text", tx, st["text"]))
    mark_ink = ta if accent and accent.get("mark_on_accent") else _achromatic(text, col["paper"])
    note = html.escape(str(spec.get("note") or "")[:300], quote=True)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" data-variant="{variant["key"]}" '
        f'data-paper="{col["paper"]}" data-ink="{_achromatic(text, col["paper"])}" data-mark-ink="{mark_ink}" '
        f'data-accents="{col["line"]},{col["line2"]},{col["accent"]}" data-note="{note}">'
        f'<defs>{clip}</defs><rect width="{width}" height="{height}" fill="{col["paper"]}"/>'
        f'<g id="geometry">{geo}</g>'
        f'<g id="plan" transform="translate({cx:.2f},{cy:.2f}) rotate({rot:.2f}) scale({s:.5f}) '
        f'translate({-(x0 + x1) / 2:.1f},{-(y0 + y1) / 2:.1f})">{"".join(plan)}</g>'
        f'<g id="head">{"".join(heads)}</g></svg>'
    )
    out = assemble(svg, (width, height), str(sheet["source"]), assets.mark_svg, assets.fonts, str(style["credit_font"]),
                   recipe["footer"]["height"], recipe["footer"]["margin"])  # fmt: skip
    info: dict[str, Any] = {
        "colours": {key: col[key] for key in ("paper", "line", "line2", "accent")}, "heat": heat, "text": tx,
        "accent": form if accent else None, "rotate": round(rot, 1), "scale": round(s, 4),
        "orientation": orientation, "renderer": RENDERER_VERSION, "title": title, "plan": sub, "date": date or None,
    }  # fmt: skip
    return out, info


def pictures(svg: str, recipe: Mapping[str, Any], quality: int = 86) -> Pictures:
    """The print PNG at the recipe's paper size and the WebP preview, by resvg; the poster's text is outlines, so no
    system font is read."""
    import resvg_py

    vb = _viewbox(svg)
    short, long = (round(mm / 25.4 * int(recipe["print"]["dpi"])) for mm in PAPER_MM[str(recipe["print"]["size"])])
    width = long if vb[2] >= vb[3] else short
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=width, skip_system_fonts=True))
    Image.MAX_IMAGE_PIXELS = 400_000_000
    with Image.open(io.BytesIO(png)) as im:
        print_w, print_h = im.size
        preview_w = int(recipe["preview"]["width"])
        preview_h = round(print_h * preview_w / print_w)
        small = im.convert("RGB").resize((preview_w, preview_h), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="WEBP", quality=quality, method=5)
    return Pictures(png, print_w, print_h, out.getvalue(), preview_w, preview_h)
