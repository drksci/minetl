"""`gis:near`: for each subject (a site, a place), the targets (places, sites) within a distance, nearest first.

Generic over both sides: `subject` and `target` name input bindings with an id column and `lon`, `lat`; `k` caps how
many a subject gets, `max_km` bounds how far, `classes` (with `class_column`) and `min_population` choose which
targets count, `exclude_self` drops a subject that is also a target (neighbours of the same table). Distances are
great-circle (haversine); the bearing is the initial bearing from the subject to the target in degrees and a 16-point
compass name. Output columns are named by `columns` so one executor serves every "near" table of the data layer;
`carry: {out: target_column}` copies columns of the target row (its position, its source) and `omit` drops standard
columns a table does not publish (`rank`, `bearing_deg`, `edition`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]
import shapely
from shapely import STRtree

from minetl.facets.executors import executor
from minetl.facets.geo import bearing, haversine_km
from minetl.facets.ports import RunContext

_KM_PER_DEGREE = 111.32
_STANDARD = (
    "subject_id",
    "rank",
    "target_id",
    "target_name",
    "target_class",
    "distance_km",
    "bearing_deg",
    "bearing",
    "edition",
)


@executor("gis", "near", uses=lambda p: [str(p["subject"]), str(p["target"])])
def near(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    subjects, targets = inputs[str(p["subject"])], inputs[str(p["target"])]
    k = int(p.get("k", 3))
    max_km = float(p["max_km"]) if p.get("max_km") is not None else None
    classes = cast("list[str] | None", p.get("classes"))
    class_col = str(p.get("class_column", "feature_class"))
    if classes:
        targets = targets.filter(pc.is_in(targets[class_col], pa.array(classes)))  # pyright: ignore[reportUnknownMemberType]
    if p.get("min_population") is not None:
        pops = [0.0 if v is None else float(v) for v in targets["population"].to_pylist()]
        floor = float(p["min_population"])
        targets = targets.filter(pa.array([v >= floor for v in pops]))
    sid_col, tid_col = str(p.get("subject_id", "site_id")), str(p.get("target_id", "place_id"))
    name_col = p.get("target_name")
    tlon = np.array(targets["lon"].to_pylist(), dtype="float64")
    tlat = np.array(targets["lat"].to_pylist(), dtype="float64")
    tid = cast("list[str]", targets[tid_col].to_pylist())
    tname = cast("list[str | None]", targets[str(name_col)].to_pylist() if name_col else [None] * len(tid))
    tcls = cast(
        "list[str | None]", targets[class_col].to_pylist() if class_col in targets.column_names else [None] * len(tid)
    )
    edition = str(p.get("edition") or "")
    carry = cast("dict[str, str]", p.get("carry") or {})
    carried = {c: cast("list[Any]", targets[src].to_pylist()) for c, src in carry.items()}
    extra: dict[str, list[Any]] = {c: [] for c in carry}
    tree = STRtree(cast("Any", shapely.points(tlon, tlat))) if len(tid) else None
    out: dict[str, list[Any]] = {c: [] for c in _STANDARD}
    for sid, lon, lat in zip(
        subjects[sid_col].to_pylist(), subjects["lon"].to_pylist(), subjects["lat"].to_pylist(), strict=True
    ):
        if lon is None or lat is None or tree is None:
            continue
        if max_km is not None:  # a box in degrees that cannot miss, refined by great-circle distance
            dlat = max_km / _KM_PER_DEGREE
            dlon = max_km / (_KM_PER_DEGREE * max(np.cos(np.radians(min(abs(lat) + dlat, 89.0))), 0.01))
            box = cast("Any", shapely.box(lon - dlon, lat - dlat, lon + dlon, lat + dlat))
            idx = np.asarray(tree.query(box), dtype=int)
        else:
            idx = np.arange(len(tid))
        if idx.size == 0:
            continue
        d = haversine_km(lon, lat, tlon[idx], tlat[idx])
        order = np.argsort(d, kind="stable")
        rank = 0
        for j in order:
            i = int(idx[j])
            if p.get("exclude_self") and tid[i] == sid:
                continue
            if max_km is not None and d[j] > max_km:
                break
            rank += 1
            if rank > k:
                break
            deg, compass = bearing(lon, lat, float(tlon[i]), float(tlat[i]))
            for c, v in zip(
                _STANDARD,
                (sid, rank, tid[i], tname[i], tcls[i], round(float(d[j]), 3), deg, compass, edition),
                strict=True,
            ):
                out[c].append(v)
            for c in carry:
                extra[c].append(carried[c][i])
    names = cast("dict[str, str]", p.get("columns") or {})
    types = {"rank": pa.int64(), "distance_km": pa.float64(), "bearing_deg": pa.float64()}
    omit = set(cast("list[str]", p.get("omit") or []))
    columns = {names.get(c, c): pa.array(v, type=types.get(c, pa.string())) for c, v in out.items() if c not in omit}
    for c, v in extra.items():
        columns[c] = pa.array(v)
    return pa.Table.from_pydict(columns)
