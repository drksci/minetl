"""`rule:plan_placement`: each digitised plan or section placed on the ground by a least-squares fit of its ties.

A digitised plan (`dossier/plan_digitise`) gives its workings in its own frame, in metres, and names its ties: points
of the drawing matched to something whose ground position is known. A tie's `ref` is one of
`site_point` (the site's recorded position), `opening:<feature id>` (a recorded mine opening), `mark:<id>` (a ground
mark read from imagery, `dossier/surface_reading`), or `element:<plan id>/<element id>` (a point of a plan already
placed). Positions are metres east and north of the site's recorded position, z metres from the surface (negative down).

- **Plans** (frame `plan`): with two or more ties, a 2D similarity (rotation, scale, shift) by least squares, each
  tie's residual in metres and their RMS; the scale is kept only when the drawing's stated scale is unknown, otherwise
  the fit is rigid (rotation and shift) and the similarity's scale is reported as a check. One tie and the drawing's
  north (`bearing_deg`): placed by that tie and that rotation, no residual. Otherwise unplaced, with the reason.
- **Sections** (frames `long_section`, `cross_section`): x along the section line's bearing, z down; placed by one tie
  of a point of the section (often the collar) and the bearing, or by two ties along the line (bearing fitted).

Elements of plans placed earlier can tie later ones (levels to the long section's shaft), so the plans are placed in
rounds until no more can be. Every output row carries the fit; nothing is moved by the model here.

With `overrides` (the `dossier/site_overrides` table) a reviewer's decisions apply: a held plan (by its id, its item id
or its document's URN) is not placed and its rows say why (`method: held`), so nothing ties to it; a tie hint is added
to its plan's own ties (`basis: reviewer`); a reviewer's ground mark is a tie target like a mark read from imagery.
With `registry` too (the whole `registry/sites`), the site's group members are tie targets: `site_point:<member site
id>` at the member's recorded position and the member's recorded openings as `opening:<feature id>` (the site's own
opening wins a shared id).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import numpy as np
import pyarrow as pa
import shapely

from minetl.facets.dossier.members import members_of
from minetl.facets.dossier.overrides import SiteOverrides, by_site
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

COLUMNS = ("site_id", "plan_id", "element_id", "kind", "name", "level", "path", "method", "n_ties", "rms_m",
           "residuals", "scale_check", "confidence", "placed", "reason", "evidence")  # fmt: skip
M_PER_DEG = 111_320.0


def _uses(p: Mapping[str, Any]) -> list[str]:
    return [
        "sites",
        str(p.get("plans") or "plans"),
        str(p.get("surface") or "surface"),
        str(p.get("openings") or "openings"),
        *([str(p["overrides"])] if p.get("overrides") else []),
        *([str(p["registry"])] if p.get("registry") else []),
    ]


def local(lon: float, lat: float, lon0: float, lat0: float) -> tuple[float, float]:
    """Metres east and north of (lon0, lat0): equirectangular, good to centimetres inside a few kilometres."""
    return (lon - lon0) * M_PER_DEG * math.cos(math.radians(lat0)), (lat - lat0) * M_PER_DEG


def fit_similarity(src: np.ndarray, dst: np.ndarray, *, with_scale: bool) -> tuple[float, float, float, float]:
    """(scale, rotation radians, tx, ty) minimising |s R src + t - dst|^2 (Umeyama); scale 1 when not `with_scale`."""
    mu_s, mu_d = src.mean(axis=0), dst.mean(axis=0)
    a, b = src - mu_s, dst - mu_d
    cov = b.T @ a / len(src)
    u, d, vt = cast("tuple[np.ndarray, np.ndarray, np.ndarray]", np.linalg.svd(cov))
    sign = np.diag([1.0, float(np.sign(np.linalg.det(u @ vt)) or 1.0)])
    r = u @ sign @ vt
    var = float((a**2).sum() / len(src))
    s = float(np.trace(np.diag(d) @ sign) / var) if var > 0 else 1.0
    scale = s if with_scale else 1.0
    t = mu_d - scale * r @ mu_s
    return scale, math.atan2(r[1, 0], r[0, 0]), float(t[0]), float(t[1])


def _apply(scale: float, rot: float, tx: float, ty: float, x: float, y: float) -> tuple[float, float]:
    c, s = math.cos(rot), math.sin(rot)
    return scale * (c * x - s * y) + tx, scale * (s * x + c * y) + ty


class _Known:
    """Ground positions a tie can name, filled as plans are placed."""

    def __init__(self, openings: Mapping[str, tuple[float, float]], marks: Mapping[str, tuple[float, float]]) -> None:
        self.points: dict[str, tuple[float, float, float | None]] = {"site_point": (0.0, 0.0, 0.0)}
        self.points |= {f"opening:{k}": (*v, 0.0) for k, v in openings.items()}
        self.points |= {f"mark:{k}": (*v, 0.0) for k, v in marks.items()}

    def get(self, ref: str) -> tuple[float, float, float | None] | None:
        return self.points.get(ref.strip())


def _place_plan(plan: Mapping[str, Any], known: _Known) -> tuple[dict[str, Any] | None, str]:
    ties = [t for t in cast("list[dict[str, Any]]", plan.get("ties") or []) if known.get(str(t.get("ref", "")))]
    frame = str(plan.get("frame") or "plan")
    bearing = plan.get("bearing_deg")
    if frame.startswith("plan"):
        if len(ties) >= 2:
            src = np.array([[float(t["plan"][0]), float(t["plan"][1])] for t in ties])
            dst = np.array([cast("tuple[float, float, Any]", known.get(t["ref"]))[:2] for t in ties])
            stated = bool(plan.get("scale")) and "unknown" not in str(plan.get("scale")).lower()
            free = fit_similarity(src, dst, with_scale=True)
            s, rot, tx, ty = fit_similarity(src, dst, with_scale=not stated)
            res = [math.dist(_apply(s, rot, tx, ty, *p), q) for p, q in zip(src.tolist(), dst.tolist(), strict=True)]
            return {"method": "similarity" if not stated else "rigid", "scale": s, "rot": rot, "t": (tx, ty),
                    "ties": ties, "residuals": res, "scale_check": free[0]}, ""  # fmt: skip
        if len(ties) == 1 and bearing is not None:
            rot = -math.radians(float(bearing))  # the drawing's north turned onto true north
            px, py = float(ties[0]["plan"][0]), float(ties[0]["plan"][1])
            gx, gy, _ = cast("tuple[float, float, Any]", known.get(ties[0]["ref"]))
            ax, ay = _apply(1.0, rot, 0.0, 0.0, px, py)
            return {"method": "one_tie_and_north", "scale": 1.0, "rot": rot, "t": (gx - ax, gy - ay), "ties": ties,
                    "residuals": [], "scale_check": None}, ""  # fmt: skip
        return None, f"{len(ties)} usable tie(s)" + ("" if bearing is not None else " and no north")
    # a section: x along the line (bearing), z up
    if ties and bearing is not None:
        b = math.radians(float(bearing))
        x0 = float(ties[0]["plan"][0])
        gx, gy, _ = cast("tuple[float, float, Any]", known.get(ties[0]["ref"]))
        return {"method": "section_one_tie", "bearing": b, "origin": (gx - x0 * math.sin(b), gy - x0 * math.cos(b)),
                "ties": ties, "residuals": [], "scale_check": None}, ""  # fmt: skip
    return None, "a section needs a tie and the line's bearing"


def _world(fit: Mapping[str, Any], frame: str, pt: Sequence[float]) -> list[float]:
    if frame.startswith("plan"):
        tx, ty = cast("tuple[float, float]", fit["t"])
        x, y = _apply(float(fit["scale"]), float(fit["rot"]), tx, ty, float(pt[0]), float(pt[1]))
        z = float(pt[2]) if len(pt) > 2 else None
        return [round(x, 2), round(y, 2)] + ([round(z, 2)] if z is not None else [])
    b, (ox, oy) = fit["bearing"], fit["origin"]
    along, z = float(pt[0]), float(pt[1]) if len(pt) > 1 else 0.0
    return [round(ox + along * math.sin(b), 2), round(oy + along * math.cos(b), 2), round(z, 2)]


def reviewed(plans: Sequence[Mapping[str, Any]], o: SiteOverrides) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The plans to place, each with the reviewer's tie hints added to its ties, and the held plans by id with the
    reviewer's reason."""
    todo: list[dict[str, Any]] = []
    held: dict[str, Any] = {}
    for plan in plans:
        pid, item = str(plan["id"]), str(plan.get("_item") or "")
        reason = o.held(pid, item)
        if reason is not None:
            held[pid] = {**plan, "_held": reason}
            continue
        hints = [{"plan": list(t["point"]), "ref": str(t["to"]), "basis": "reviewer", "note": t.get("note")}
                 for t in o.ties if str(t["plan"]) in (pid, item)]  # fmt: skip
        todo.append({**plan, "ties": [*cast("list[Any]", plan.get("ties") or []), *hints]} if hints else dict(plan))
    return todo, held


def place_site(
    plans: Sequence[Mapping[str, Any]], known: _Known, site_id: str, held: Mapping[str, Mapping[str, Any]] | None = None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pid, plan in (held or {}).items():
        for e in cast("list[dict[str, Any]]", plan.get("elements") or []):
            row = _row(site_id, pid, e, [], None, None, plan, placed=False, reason=f"held: {plan['_held']}")
            rows.append({**row, "method": "held"})
    todo = {str(p["id"]): p for p in plans}
    while todo:
        placed_now = False
        for pid, plan in list(todo.items()):
            fit, why = _place_plan(plan, known)
            if fit is None:
                continue
            frame = str(plan.get("frame") or "plan")
            res = cast("list[float]", fit["residuals"])
            rms = math.sqrt(sum(r * r for r in res) / len(res)) if res else None
            for e in cast("list[dict[str, Any]]", plan.get("elements") or []):
                path = [_world(fit, frame, pt) for pt in cast("list[list[float]]", e.get("path") or [])]
                for i, pt in enumerate(path):
                    known.points[f"element:{pid}/{e['id']}" + (f"#{i}" if i else "")] = (
                        pt[0],
                        pt[1],
                        pt[2] if len(pt) > 2 else None,
                    )
                rows.append(_row(site_id, pid, e, path, fit, rms, plan, placed=True, reason=""))
            del todo[pid]
            placed_now = True
        if not placed_now:
            break
    for pid, plan in todo.items():
        _, why = _place_plan(plan, known)
        for e in cast("list[dict[str, Any]]", plan.get("elements") or []):
            rows.append(_row(site_id, pid, e, [], None, None, plan, placed=False, reason=why))
    return rows


def _row(site_id: str, pid: str, e: Mapping[str, Any], path: list[list[float]], fit: Mapping[str, Any] | None,
         rms: float | None, plan: Mapping[str, Any], *, placed: bool, reason: str) -> dict[str, Any]:  # fmt: skip
    conf = float(e.get("confidence") or 0.5) * float(plan.get("confidence") or 1.0)
    if rms is not None:
        conf *= 1.0 / (1.0 + rms / 10.0)  # a fit 10 m out halves it
    return {
        "site_id": site_id, "plan_id": pid, "element_id": str(e["id"]), "kind": e.get("kind"), "name": e.get("name"),
        "level": e.get("level") or e.get("depth_label"), "path": json.dumps(path),
        "method": fit["method"] if fit else None,
        "n_ties": len(fit["ties"]) if fit else 0, "rms_m": round(rms, 2) if rms is not None else None,
        "residuals": json.dumps([round(r, 2) for r in fit["residuals"]] if fit else []),
        "scale_check": round(fit["scale_check"], 4) if fit and fit.get("scale_check") is not None else None,
        "confidence": round(conf, 3), "placed": placed, "reason": reason,
        "evidence": json.dumps(
            {"plan": pid, "title": plan.get("title"), "page": plan.get("page"), "item": plan.get("_item")}
        ),
    }  # fmt: skip


def _payloads(table: pa.Table) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in table.to_pylist():
        p = json.loads(str(r["payload"]))
        out.setdefault(str(r["site_id"]), []).append({**p, "_item": r.get("item_id")})
    return out


@executor("rule", "plan_placement", uses=_uses)
def _point(row: Mapping[str, Any]) -> tuple[float, float] | None:
    """An opening's lon, lat: the source's `geometry_wkb` (the connector contract), or a WKT `geometry` point."""
    if isinstance(wkb := row.get("geometry_wkb"), bytes):
        g = shapely.from_wkb(wkb)
        return (float(g.x), float(g.y)) if g.geom_type == "Point" else None
    m = re.match(r"POINT \(([-\d.]+) ([-\d.]+)\)", str(row.get("geometry") or ""))
    return (float(m.group(1)), float(m.group(2))) if m else None


def plan_placement(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    sites = {str(r["site_id"]): r for r in inputs["sites"].to_pylist()}
    plans = _payloads(inputs[str(p.get("plans") or "plans")])
    surface = _payloads(inputs[str(p.get("surface") or "surface")])
    openings: dict[str, dict[str, tuple[float, float]]] = {}
    for o in inputs[str(p.get("openings") or "openings")].to_pylist():
        if (pt := _point(o)) is not None:
            openings.setdefault(str(o.get("minocc_id")), {})[str(o.get("feature_id"))] = pt
    overrides = by_site(inputs[str(p["overrides"])]) if p.get("overrides") else {}
    groups = (
        members_of(inputs[str(p["overrides"])], inputs[str(p["registry"])], sites)
        if p.get("overrides") and p.get("registry")
        else {}
    )
    out: dict[str, list[Any]] = {c: [] for c in COLUMNS}
    for sid, answers in sorted(plans.items()):
        site = sites.get(sid)
        if site is None or site.get("lon") is None:
            continue
        lon0, lat0 = float(site["lon"]), float(site["lat"])
        ops: dict[str, tuple[float, float]] = {}
        points: dict[str, tuple[float, float]] = {}
        for m in groups.get(sid, []):  # a group member's position and openings, under the lead's own
            if m.row is None or m.east_m is None or m.north_m is None:
                continue
            points[f"site_point:{m.site_id}"] = (m.east_m, m.north_m)
            ops |= {k: local(*v, lon0, lat0) for k, v in openings.get(str(m.row.get("site_key")), {}).items()}
        ops |= {k: local(*v, lon0, lat0) for k, v in openings.get(str(site.get("site_key")), {}).items()}
        notes = [a for s in surface.get(sid, []) for a in cast("list[dict[str, Any]]", s.get("annotations") or [])]
        marks = {str(a["id"]): (float(a["x_m"]), float(a["y_m"])) for a in notes if a.get("x_m") is not None}
        o = overrides.get(sid, SiteOverrides())
        marks |= {str(m["id"]): (float(m["x_m"]), float(m["y_m"])) for m in o.marks}  # a reviewer's mark wins its id
        all_plans = [
            {**pl, "_item": a.get("_item")}
            for a in answers
            for pl in cast("list[dict[str, Any]]", a.get("plans") or [a])
        ]
        todo, held = reviewed(all_plans, o)
        known = _Known(ops, marks)
        known.points |= {k: (*v, 0.0) for k, v in points.items()}
        for row in place_site(todo, known, sid, held):
            for c in COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out)
