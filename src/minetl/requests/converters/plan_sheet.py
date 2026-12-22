# ruff: noqa: E501
"""`plan_sheet`: a site's workings as one semantic, unstyled SVG of print sheets, for any site with a workings section.

The source is a workings sheet document (`SHEET_JSON`): the site (id, name, recorded lon/lat), the `workings`
section of its dossier (elements in metres east, north and up from the recorded position, each with basis,
confidence and evidence; `unplaced`; `lode`), the documents it was drawn from, and its review state. The target is
one SVG whose top-level children are sheets (`<svg class="mp-sheet" data-sheet="...">`, each a full A1 landscape
page in millimetres): the plan of all workings, one plan for each level, a longitudinal section along the lode and
a cross section across it. Each keeps its cartography: a true-scale drawing, an MGA grid in eastings and northings
(plans) or depth below the collar (sections), a scale bar, a north arrow, level labels, a legend, a title block,
the sources and notes.

No colour is chosen here. Everything drawn carries classes and data attributes for what it is (`mp-el kind-shaft
basis-model est level-band-3`, `data-id`, `data-depth-m`, `data-confidence`; `mp-grid`, `mp-title-field`), and the
embedded stylesheet (`plan_sheet.css`, the theme contract) maps them to CSS custom properties (`--mp-shaft`,
`--mp-level-3`, ...) with black-on-white fallbacks. A consumer themes a sheet by setting variables; the raw file
still prints. Stroke weights are in sheet millimetres (hairline grid, fine fills, medium levels, heavy shafts), so
they hold from A3 to A1. Written with the standard library's ElementTree, which keeps exact control of ids, classes
and attributes; the output is deterministic (sorted attributes, no timestamps).
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping, Sequence
from importlib import resources
from typing import Any, cast

from pyproj import Transformer

from minetl.requests.renditions import ConversionError

SHEET_JSON = "application/vnd.minetl.workings-sheet+json"
SVG = "image/svg+xml"
SVG_NS = "http://www.w3.org/2000/svg"
PAGE = (841.0, 594.0)  # A1 landscape, millimetres
SCALES = (200, 250, 500, 1000, 1250, 2000, 2500, 5000, 10000)
LEVEL_BANDS = 8
FILLED = ("stope", "orebody", "open_cut", "pit", "subsidence", "dump")
POINT_KINDS = ("shaft", "winze", "opening", "adit")
KIND_ORDER = ("shaft", "winze", "incline", "decline", "level", "drive", "crosscut", "adit", "stope", "orebody",
              "open_cut", "pit", "subsidence", "dump", "opening")  # fmt: skip
KIND_NAMES = {"shaft": "Shaft", "winze": "Winze or rise", "incline": "Incline", "decline": "Decline",
              "level": "Level", "drive": "Drive", "crosscut": "Crosscut", "adit": "Adit", "stope": "Stoped ground",
              "orebody": "Orebody", "open_cut": "Open cut", "pit": "Pit", "subsidence": "Subsidence or collapse",
              "dump": "Mullock dump", "opening": "Opening"}  # fmt: skip
# drawing window, legend and notes column, in sheet millimetres
DRAW = (28.0, 26.0, 590.0, 470.0)
SIDE_X = 640.0


def stylesheet() -> str:
    return resources.files("minetl.requests.converters").joinpath("plan_sheet.css").read_text()


class PlanSheetConverter:
    """`convert` is pure: the same sheet document gives the same bytes."""

    sources = frozenset({SHEET_JSON})
    target = SVG
    version = "3"

    def convert(self, data: bytes, source_media_type: str) -> bytes:
        try:
            doc = cast("dict[str, Any]", json.loads(data))
        except ValueError:
            raise ConversionError("the workings sheet document is not JSON") from None
        workings = cast("dict[str, Any]", doc.get("workings") or {})
        els = [g for e in cast("list[dict[str, Any]]", workings.get("elements") or []) if (g := _geometry(e))]
        if not els:
            raise ConversionError("the workings section has no element to draw", code="nothing_to_draw")
        ET.register_namespace("", SVG_NS)
        root = ET.Element("svg", {"class": "mp-sheets", "data-site": str(doc["site"].get("id")),
                                  "data-schema": "minetl.plan_sheet/3"})  # fmt: skip
        ET.SubElement(root, "style").text = stylesheet()
        for sheet in _sheets(doc, workings, els):
            root.append(sheet)
        ET.indent(root, space=" ")
        body = ET.tostring(root, encoding="unicode").replace("<svg ", f'<svg xmlns="{SVG_NS}" ', 1)
        return ('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n").encode()


# --- geometry ---------------------------------------------------------------------------------------------------


def _estimated(e: Mapping[str, Any]) -> bool:
    notes = " ".join(str(v.get("note") or "") for v in cast("list[dict[str, Any]]", e.get("evidence") or []))
    return bool(e.get("estimate")) or "estimate:" in notes or float(e.get("confidence") or 0) < 0.5


def _basis(e: Mapping[str, Any]) -> str:
    values = {str(v) for v in cast("dict[str, Any]", e.get("basis") or {}).values()}
    if values and all(v == "recorded" for v in values):
        return "recorded"
    if any(v.startswith("rule") for v in values):
        return "rule"
    return "model"


def _geometry(e: Mapping[str, Any]) -> dict[str, Any] | None:
    """An element as 3D polylines in metres (x east, y north, z up), whatever form it came in."""
    x, y, z = float(e.get("x") or 0), float(e.get("y") or 0), float(e.get("z") or 0)
    path = [tuple(float(v) for v in p) for p in cast("list[list[float]]", e.get("path") or []) if len(p) == 3]
    kind = str(e.get("kind"))
    if not path:
        depth, length = e.get("depth_m"), e.get("length_m")
        az, dip = math.radians(float(e.get("azimuth_deg") or 0)), math.radians(float(e.get("dip_deg") or 0))
        if kind in ("shaft", "winze") and depth:
            path = [(x, y, z), (x, y, z - float(depth))]
        elif length and kind not in FILLED:
            h = float(length) * math.cos(dip)
            path = [(x, y, z), (x + h * math.sin(az), y + h * math.cos(az), z - float(length) * math.sin(dip))]
        else:
            path = [(x, y, z)]
    rings = [[(float(a), float(b)) for a, b in r] for r in cast("list[list[list[float]]]", e.get("rings") or [])]
    return {"id": str(e.get("id")), "kind": kind, "name": e.get("name"), "path": path, "rings": rings,
            "est": _estimated(e), "basis": _basis(e), "confidence": e.get("confidence"),
            "depth": max(0.0, -min(p[2] for p in path))}  # fmt: skip


def _strike(workings: Mapping[str, Any], els: Sequence[Mapping[str, Any]]) -> float:
    lode = cast("dict[str, Any]", workings.get("lode") or {})
    if lode.get("strike_deg") is not None:
        return float(lode["strike_deg"]) % 180
    pts = [(p[0], p[1]) for g in els for p in g["path"]]
    mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    if sxx + syy < 1e-6:
        return 0.0
    return (90 - math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))) % 180  # the principal axis, as a bearing


def _hull(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    ps = sorted(set(pts))
    if len(ps) < 3:
        return list(ps)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    upper: list[tuple[float, float]] = []
    for p in ps:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(ps):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _nice_scale(extent_w: float, extent_h: float, w_mm: float, h_mm: float) -> int:
    for s in SCALES:
        if extent_w * 1000 / s <= w_mm and extent_h * 1000 / s <= h_mm:
            return s
    return SCALES[-1]


def _step(span_m: float, parts: int = 8) -> float:
    raw = span_m / parts
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)


def _f(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


# --- drawing ----------------------------------------------------------------------------------------------------


class _View:
    """A drawing window: world metres (u right, v up) to sheet millimetres at a true scale."""

    def __init__(self, us: Sequence[float], vs: Sequence[float], scale: int) -> None:
        self.x, self.y, self.w, self.h = DRAW
        self.scale, self.k = scale, 1000 / scale
        self.u0 = (min(us) + max(us)) / 2 - self.w / 2 / self.k
        self.v1 = (min(vs) + max(vs)) / 2 + self.h / 2 / self.k

    def __call__(self, u: float, v: float) -> tuple[float, float]:
        return self.x + (u - self.u0) * self.k, self.y + (self.v1 - v) * self.k

    @property
    def u_range(self) -> tuple[float, float]:
        return self.u0, self.u0 + self.w / self.k

    @property
    def v_range(self) -> tuple[float, float]:
        return self.v1 - self.h / self.k, self.v1


def _el(parent: ET.Element, tag: str, attrs: Mapping[str, Any] | None = None, text: str | None = None) -> ET.Element:
    e = ET.SubElement(parent, tag, {k: str(v) for k, v in sorted((attrs or {}).items()) if v is not None})
    if text is not None:
        e.text = text
    return e


def _points(pts: Iterable[tuple[float, float]]) -> str:
    return " ".join(f"{_f(a)},{_f(b)}" for a, b in pts)


def _classes(g: Mapping[str, Any], band: int | None) -> str:
    out = ["mp-el", f"kind-{g['kind']}", f"basis-{g['basis']}"]
    if g["est"]:
        out.append("est")
    if band is not None:
        out.append(f"level-band-{band}")
    return " ".join(out)


Proj = Callable[[Sequence[float]], tuple[float, float]]


def _draw(group: ET.Element, els: Iterable[Mapping[str, Any]], proj: Proj, view: _View, *, plan: bool,
          bands: Mapping[str, int], labels: ET.Element) -> None:  # fmt: skip
    order = {"dump": 0, "open_cut": 1, "pit": 1, "subsidence": 1, "stope": 2, "orebody": 2}
    placed: list[tuple[float, float]] = []
    for g in sorted(els, key=lambda g: (order.get(g["kind"], 5), g["id"])):
        attrs = {"class": _classes(g, bands.get(g["id"])), "data-id": g["id"], "data-kind": g["kind"],
                 "data-name": g.get("name"), "data-basis": g["basis"], "data-confidence": g.get("confidence"),
                 "data-depth-m": _f(g["depth"])}  # fmt: skip
        pts = [view(*proj(p)) for p in g["path"]]
        if plan and g["kind"] in ("stope", "orebody") and len(pts) >= 3:
            pts = _hull(pts)  # a stope traced in a section shows in plan as its footprint
        if plan and g["rings"]:
            for ring in g["rings"]:
                _el(group, "polygon", {**attrs, "points": _points(view(u, v) for u, v in ring)})
        elif g["kind"] in FILLED and len(pts) >= 3:
            _el(group, "polygon", {**attrs, "points": _points(pts)})
        elif len(pts) >= 2:
            _el(group, "polyline", {**attrs, "points": _points(pts)})
        if g["kind"] in POINT_KINDS or len(pts) == 1:
            cx, cy = pts[0]
            mk = {"class": f"mp-marker kind-{g['kind']}" + (" est" if g["est"] else ""), "data-id": g["id"]}
            if g["kind"] == "shaft":
                _el(group, "rect", {**mk, "x": _f(cx - 1.2), "y": _f(cy - 1.2), "width": "2.4", "height": "2.4"})
            else:
                _el(group, "circle", {**mk, "cx": _f(cx), "cy": _f(cy), "r": "0.9"})
        if plan and g.get("name") and g["kind"] in ("shaft", "adit", "open_cut", "dump", "subsidence", "opening"):
            ax, ay = pts[0] if g["kind"] in POINT_KINDS else _centroid(pts)
            lx, ly = ax + 2.4, ay - 1.8
            while any(abs(lx - px) < 30 and abs(ly - py) < 3.4 for px, py in placed):
                ly -= 3.6  # step clear of a label already placed
            placed.append((lx, ly))
            _el(labels, "text", {"class": "mp-label", "x": _f(lx), "y": _f(ly), "data-for": g["id"]}, str(g["name"]))


def _centroid(pts: Sequence[tuple[float, float]]) -> tuple[float, float]:
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def _clip(parent: ET.Element, cid: str, view: _View) -> ET.Element:
    cp = _el(_el(parent, "defs"), "clipPath", {"id": cid})
    _el(cp, "rect", {"x": _f(view.x), "y": _f(view.y), "width": _f(view.w), "height": _f(view.h)})
    return _el(parent, "g", {"clip-path": f"url(#{cid})", "class": "mp-drawing"})


def _grid(parent: ET.Element, view: _View, label_u: Callable[[float], str], label_v: Callable[[float], str]) -> None:
    g = _el(parent, "g", {"class": "mp-grid"})
    step = _step(view.w / view.k)
    u0, u1 = view.u_range
    v0, v1 = view.v_range
    u = math.ceil(u0 / step) * step
    while u <= u1 + 1e-9:
        x, _ = view(u, 0)
        _el(g, "line", {"x1": _f(x), "y1": _f(view.y), "x2": _f(x), "y2": _f(view.y + view.h)})
        _el(g, "text", {"x": _f(x), "y": _f(view.y + view.h + 4.2), "text-anchor": "middle"}, label_u(u))
        u += step
    v = math.ceil(v0 / step) * step
    while v <= v1 + 1e-9:
        _, y = view(0, v)
        _el(g, "line", {"x1": _f(view.x), "y1": _f(y), "x2": _f(view.x + view.w), "y2": _f(y)})
        _el(g, "text", {"x": _f(view.x - 2), "y": _f(y + 0.8), "text-anchor": "end"}, label_v(v))
        v += step


def _scale_bar(parent: ET.Element, view: _View) -> None:
    x, y = view.x + 12, view.y + view.h - 14
    g = _el(parent, "g", {"class": "mp-scalebar", "data-scale": view.scale})
    length = _step(view.w / view.k, 5)
    seg = length / 4 * view.k
    for i in range(4):
        _el(g, "rect", {"class": "on" if i % 2 == 0 else "off", "x": _f(x + i * seg), "y": _f(y), "width": _f(seg),
                        "height": "1.4"})  # fmt: skip
    for i in (0, 2, 4):
        value = length * i / 4
        _el(g, "text", {"x": _f(x + i * seg), "y": _f(y - 1.4), "text-anchor": "middle"},
            f"{value:g} m" if i == 4 else f"{value:g}")  # fmt: skip
    _el(g, "text", {"x": _f(x), "y": _f(y + 5), "text-anchor": "start"}, f"Scale 1:{view.scale:,}")


def _north(parent: ET.Element, view: _View) -> None:
    x, y = view.x + view.w - 16, view.y + 12
    g = _el(parent, "g", {"class": "mp-north"})
    _el(g, "path", {"class": "on", "d": f"M{_f(x)},{_f(y)} L{_f(x + 3.6)},{_f(y + 13)} L{_f(x)},{_f(y + 10)} z"})
    _el(g, "path", {"class": "off", "d": f"M{_f(x)},{_f(y)} L{_f(x - 3.6)},{_f(y + 13)} L{_f(x)},{_f(y + 10)} z"})
    _el(g, "text", {"x": _f(x), "y": _f(y - 2.2), "text-anchor": "middle"}, "N")


def _mga(lon: float, lat: float) -> tuple[Transformer, int]:
    zone = int((lon + 180) // 6) + 1
    epsg = 7800 + zone if lat < 0 else 32600 + zone  # MGA (GDA2020) in Australia's zones; UTM north elsewhere
    return Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True), zone


def _frame(s: ET.Element, view: _View, pts: Iterable[tuple[float, float]], drawn: Iterable[Mapping[str, Any]]) -> None:
    """The drawing's own extent on the sheet (`data-frame`: x y width height in the sheet's viewBox millimetres,
    inside the drawing window), so a thumbnail can crop to the workings and leave out the title block; and the
    digitised plans the drawn elements come from (`data-plans`, the `<plan id>` of `<plan id>/<element id>`)."""
    xy = [view(u, v) for u, v in pts]
    if xy:
        pad = 4.0
        x0 = max(view.x, min(x for x, _ in xy) - pad)
        y0 = max(view.y, min(y for _, y in xy) - pad)
        x1 = min(view.x + view.w, max(x for x, _ in xy) + pad)
        y1 = min(view.y + view.h, max(y for _, y in xy) + pad)
        s.set("data-frame", " ".join(_f(v) for v in (x0, y0, x1 - x0, y1 - y0)))
    plans = sorted({str(g["id"]).split("/", 1)[0] for g in drawn if "/" in str(g["id"])})
    if plans:
        s.set("data-plans", " ".join(plans))


def _page(sheet_id: str, title: str) -> ET.Element:
    w, h = PAGE
    s = ET.Element("svg", {"class": "mp-sheet", "data-sheet": sheet_id, "data-title": title, "id": f"sheet-{sheet_id}",
                           "viewBox": f"0 0 {_f(w)} {_f(h)}", "width": f"{_f(w)}mm", "height": f"{_f(h)}mm"})  # fmt: skip
    _el(s, "rect", {"class": "mp-paper", "x": "0", "y": "0", "width": _f(w), "height": _f(h)})
    _el(s, "rect", {"class": "mp-border", "x": "12", "y": "12", "width": _f(w - 24), "height": _f(h - 24)})
    return s


def _legend(parent: ET.Element, kinds: Sequence[str], levels: Sequence[tuple[int, str]]) -> float:
    x, y = SIDE_X, 40.0
    g = _el(parent, "g", {"class": "mp-legend"})
    _el(g, "text", {"class": "mp-heading", "x": _f(x), "y": _f(y)}, "LEGEND")
    yy = y + 3
    for kind in kinds:
        yy += 5
        demo = {"class": f"mp-el kind-{kind}", "data-legend": kind}
        if kind in FILLED:
            _el(g, "rect", {**demo, "x": _f(x), "y": _f(yy - 2.8), "width": "9", "height": "3.4", "rx": "0.6"})
        else:
            _el(g, "line", {**demo, "x1": _f(x), "y1": _f(yy - 1.1), "x2": _f(x + 9), "y2": _f(yy - 1.1)})
        _el(g, "text", {"x": _f(x + 13), "y": _f(yy)}, KIND_NAMES.get(kind, kind))
    yy += 5
    _el(
        g,
        "line",
        {"class": "mp-el kind-level est", "x1": _f(x), "y1": _f(yy - 1.1), "x2": _f(x + 9), "y2": _f(yy - 1.1)},
    )
    _el(g, "text", {"x": _f(x + 13), "y": _f(yy)}, "Estimated, not read from a source")
    if levels:
        yy += 9
        _el(g, "text", {"class": "mp-heading", "x": _f(x), "y": _f(yy)}, "LEVELS")
        yy += 3
        for i, (band, label) in enumerate(levels):
            col, r = divmod(i, 6)
            lx, ly = x + col * 46, yy + 5 + r * 5
            _el(g, "line", {"class": f"mp-el kind-level level-band-{band}", "x1": _f(lx), "y1": _f(ly - 1.1),
                            "x2": _f(lx + 9), "y2": _f(ly - 1.1)})  # fmt: skip
            _el(g, "text", {"class": "mp-coord", "x": _f(lx + 13), "y": _f(ly)}, label)
        yy += 5 + min(6, len(levels)) * 5
    return yy


def _title_block(parent: ET.Element, doc: Mapping[str, Any], sheet_title: str, scale: int) -> None:
    w, h = PAGE
    bw, bh = 178.0, 70.0
    x, y = w - 12 - 8 - bw, h - 12 - 8 - bh
    g = _el(parent, "g", {"class": "mp-title-block"})
    _el(g, "rect", {"class": "mp-frame", "x": _f(x), "y": _f(y), "width": _f(bw), "height": _f(bh)})
    site = cast("dict[str, Any]", doc["site"])
    _el(g, "text", {"class": "mp-title-field mp-title-name", "data-field": "site_name", "x": _f(x + 6),
                    "y": _f(y + 13)}, str(site.get("name") or "").upper())  # fmt: skip
    _el(g, "text", {"class": "mp-title-field mp-title-sub", "data-field": "sheet_title", "x": _f(x + 6),
                    "y": _f(y + 20.5)}, sheet_title)  # fmt: skip
    _el(g, "line", {"x1": _f(x), "y1": _f(y + 25), "x2": _f(x + bw), "y2": _f(y + 25)})
    reviewed = doc.get("review_state") == "accepted"
    rows = [("site_id", "Site", str(site.get("id") or "")),
            ("scale", "Scale", f"1:{scale:,} on A1; 1:{scale * 2:,} on A3"),
            ("state", "State", "reviewed" if reviewed else "a reconstruction for review, not a survey"),
            ("basis", "Basis", str(doc.get("basis") or "")),
            ("datum", "Datum", "MGA (GDA2020); depths below the main shaft collar"),
            ("built_by", "Drawn by", "minetl plan_sheet, from the sources listed")]  # fmt: skip
    for i, (field, key, value) in enumerate(rows):
        yy = y + 32 + i * 6
        _el(g, "text", {"class": "mp-muted", "x": _f(x + 6), "y": _f(yy), "font-size": "2.5"}, key)
        _el(g, "text", {"class": "mp-title-field", "data-field": field, "x": _f(x + 30), "y": _f(yy),
                        "font-size": "2.5"}, value)  # fmt: skip


def _wrap(text: str, width: int) -> list[str]:
    out: list[str] = []
    line = ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return [*out, line] if line else out


def _notes(parent: ET.Element, doc: Mapping[str, Any], workings: Mapping[str, Any], y: float) -> None:
    g = _el(parent, "g", {"class": "mp-notes"})
    lines: list[tuple[str, str]] = [("mp-heading", "SOURCES")]
    for s in cast("list[dict[str, Any]]", doc.get("sources") or [])[:6]:
        for i, part in enumerate(_wrap(f"{s.get('record_id') or ''}  {s.get('title') or ''}", 95)[:2]):
            lines.append(("mp-text", part if i == 0 else f"      {part}"))
    unplaced = cast("list[dict[str, Any]]", workings.get("unplaced") or [])
    if unplaced:
        lines += [("gap", ""), ("mp-heading", "NOT DRAWN IN PLACE")]
        for u in unplaced[:5]:
            for i, part in enumerate(_wrap(f"{u.get('name') or u.get('kind')}: {u.get('why') or ''}", 95)[:2]):
                lines.append(("mp-text", part if i == 0 else f"      {part}"))
    if doc.get("notice"):
        lines += [("gap", "")] + [("mp-text mp-accent", part) for part in _wrap(str(doc["notice"]), 95)[:2]]
    yy = y
    for cls, text in lines:
        yy += 4.6 if cls == "mp-heading" else 3.3
        if cls != "gap":
            _el(g, "text", {"class": cls, "x": _f(SIDE_X), "y": _f(yy)}, text)


def _sheets(doc: Mapping[str, Any], workings: Mapping[str, Any], els: list[dict[str, Any]]) -> list[ET.Element]:
    site = cast("dict[str, Any]", doc["site"])
    lon, lat = float(site.get("lon") or 0), float(site.get("lat") or 0)
    tr, zone = _mga(lon, lat)
    e0, n0 = tr.transform(lon, lat)
    levels = sorted((g for g in els if g["kind"] in ("level", "drive")), key=lambda g: g["depth"])
    bands = {g["id"]: min(LEVEL_BANDS - 1, i * LEVEL_BANDS // max(1, len(levels))) for i, g in enumerate(levels)}
    level_legend = [(bands[g["id"]], str(g.get("name") or f"{g['depth']:.0f} m")) for g in levels]
    kinds = sorted({g["kind"] for g in els}, key=lambda k: KIND_ORDER.index(k) if k in KIND_ORDER else 99)
    out: list[ET.Element] = []

    def furniture(s: ET.Element, view: _View, title: str, *, north: bool) -> None:
        _el(s, "rect", {"class": "mp-frame", "x": _f(view.x), "y": _f(view.y), "width": _f(view.w),
                        "height": _f(view.h)})  # fmt: skip
        if north:
            _north(s, view)
        _scale_bar(s, view)
        notes_y = _legend(s, kinds, level_legend)
        _notes(s, doc, workings, notes_y + 4)
        _title_block(s, doc, title, view.scale)

    def plan(sheet_id: str, title: str, subset: list[dict[str, Any]], context: list[dict[str, Any]]) -> None:
        pts = [p for g in subset + context for p in g["path"]]
        pts += [(a, b, 0.0) for g in subset + context for r in g["rings"] for a, b in r]
        pad = 12.0
        us = [p[0] for p in pts] + [min(p[0] for p in pts) - pad, max(p[0] for p in pts) + pad]
        vs = [p[1] for p in pts] + [min(p[1] for p in pts) - pad, max(p[1] for p in pts) + pad]
        view = _View(us, vs, _nice_scale(max(us) - min(us), max(vs) - min(vs), DRAW[2], DRAW[3]))
        s = _page(sheet_id, title)
        _el(s, "text", {"class": "mp-heading", "x": _f(view.x), "y": _f(view.y - 4)}, title.upper())
        _el(s, "text", {"class": "mp-coord", "x": _f(view.x + view.w), "y": _f(view.y - 4), "text-anchor": "end"},
            f"MGA zone {zone} (GDA2020) · grid north · metres from the recorded position")  # fmt: skip
        _grid(s, view, lambda u: f"{e0 + u:,.0f} E", lambda v: f"{n0 + v:,.0f} N")
        g = _clip(s, f"clip-{sheet_id}", view)
        labels = _el(s, "g", {"class": "mp-labels"})
        _draw(_el(g, "g", {"class": "mp-context"}), context, lambda p: (p[0], p[1]), view, plan=True, bands=bands,
              labels=labels)  # fmt: skip
        _draw(_el(g, "g", {"class": "mp-workings"}), subset, lambda p: (p[0], p[1]), view, plan=True, bands=bands,
              labels=labels)  # fmt: skip
        rx, ry = view(0, 0)
        rec = _el(g, "g", {"class": "mp-recorded-position", "data-lon": _f(lon), "data-lat": _f(lat)})
        _el(rec, "path", {"class": "mp-recorded", "d": f"M{_f(rx - 2.6)},{_f(ry)} h5.2 M{_f(rx)},{_f(ry - 2.6)} v5.2"})
        _el(rec, "text", {"class": "mp-recorded-label", "x": _f(rx + 3), "y": _f(ry + 4)}, "recorded position")
        furniture(s, view, title, north=True)
        _frame(s, view, [(p[0], p[1]) for p in pts], subset)
        out.append(s)

    plan("plan", "Plan of workings", els, [])
    for lv in levels:
        context = [e for e in els if e["kind"] in ("shaft", "winze", "open_cut", "subsidence", "dump")]
        plan(f"level-{lv['id']}", f"Plan of the {lv.get('name') or lv['id']}", [lv], context)

    strike = _strike(workings, els)
    for sheet_id, name, bearing in (("long-section", "Longitudinal section", strike),
                                    ("cross-section", "Cross section", (strike + 90) % 180)):  # fmt: skip
        b = math.radians(bearing)

        def proj(p: Sequence[float], ux: float = math.sin(b), uy: float = math.cos(b)) -> tuple[float, float]:
            return p[0] * ux + p[1] * uy, p[2]

        pts = [proj(p) for g in els for p in g["path"]]
        pad = 10.0
        us = [q[0] for q in pts] + [min(q[0] for q in pts) - pad, max(q[0] for q in pts) + pad]
        vs = [q[1] for q in pts] + [8.0, min(q[1] for q in pts) - pad]
        view = _View(us, vs, _nice_scale(max(us) - min(us), max(vs) - min(vs), DRAW[2], DRAW[3]))
        title = f"{name}, along {bearing:03.0f}°, looking {(bearing + 270) % 360:03.0f}°"
        s = _page(sheet_id, title)
        _el(s, "text", {"class": "mp-heading", "x": _f(view.x), "y": _f(view.y - 4)}, title.upper())
        _grid(s, view, lambda u: f"{u:.0f} m", lambda v: "0" if abs(v) < 1e-6 else f"{-v:.0f} m")
        g = _clip(s, f"clip-{sheet_id}", view)
        x0, y0 = view(view.u_range[0], 0)
        x1, _ = view(view.u_range[1], 0)
        _el(g, "line", {"class": "mp-datum", "x1": _f(x0), "y1": _f(y0), "x2": _f(x1), "y2": _f(y0)})
        labels = _el(s, "g", {"class": "mp-labels"})
        _el(labels, "text", {"class": "mp-label mp-muted", "x": _f(view.x + 3), "y": _f(y0 - 1.4)}, "collar datum, 0 m")
        _draw(_el(g, "g", {"class": "mp-workings"}), els, proj, view, plan=False, bands=bands, labels=labels)
        for lv in levels:
            u, v = max((proj(p) for p in lv["path"]), key=lambda t: t[0])
            lx, ly = view(u, v)
            _el(labels, "text", {"class": f"mp-level-label level-band-{bands[lv['id']]}", "x": _f(lx + 2.4),
                                 "y": _f(ly + 0.8), "data-for": lv["id"]}, str(lv.get("name") or ""))  # fmt: skip
        _el(s, "text", {"class": "mp-coord", "x": _f(view.x - 15), "y": _f(view.y + view.h / 2), "text-anchor": "middle",
                        "transform": f"rotate(-90 {_f(view.x - 15)} {_f(view.y + view.h / 2)})"}, "depth below collar")  # fmt: skip
        furniture(s, view, title, north=False)
        _frame(s, view, pts, els)
        out.append(s)
    return out
