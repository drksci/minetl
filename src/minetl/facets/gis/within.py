"""`gis:within_areas`: the points of a table that lie inside, or within a margin of, each named area.

An area is declared in a catalogue file (`catalog/minetl/study_areas.yaml`, bound as a `catalogue:` input): explicit
`envelopes` (lon0, lat0, lon1, lat1) and `points` with a `buffer_km`. A point counts when its great-circle distance to
the nearest box of the area is at most `margin_km` (zero inside). Generic: the points are any bound table with an id,
`lon` and `lat`; `carry: {out: column}` names the columns copied to the output and `area_column` the one holding
the area.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa
import yaml

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import executor
from minetl.facets.geo import haversine_km
from minetl.facets.ports import RunContext

_KM_PER_DEGREE = 111.32


def _boxes(area: Mapping[str, Any]) -> list[tuple[float, float, float, float]]:
    boxes = [tuple(float(v) for v in b) for b in cast("list[list[float]]", area.get("envelopes") or [])]
    buffer_km = float(area.get("buffer_km", 0.0))
    for lon, lat in cast("dict[str, list[float]]", area.get("points") or {}).values():
        dlat = buffer_km / _KM_PER_DEGREE
        dlon = buffer_km / (_KM_PER_DEGREE * max(math.cos(math.radians(lat)), 0.01))
        boxes.append((lon - dlon, lat - dlat, lon + dlon, lat + dlat))
    return cast("list[tuple[float, float, float, float]]", boxes)


@executor("gis", "within_areas", uses=lambda p: [str(p["points"]), str(p["areas"])])
def within_areas(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    files = dict(
        zip(
            cast("list[str]", inputs[str(p["areas"])]["file"].to_pylist()),
            cast("list[str]", inputs[str(p["areas"])]["text"].to_pylist()),
            strict=True,
        )
    )
    if p["file"] not in files:
        raise FacetFailedError(f"within_areas: no file {p['file']!r} in the catalogue binding")
    areas = cast("dict[str, Mapping[str, Any]]", yaml.safe_load(files[p["file"]]))
    names = cast("list[str]", p.get("only") or sorted(areas))
    missing = [n for n in names if n not in areas]
    if missing:
        raise FacetFailedError(f"within_areas: no such areas {missing}")
    table = inputs[str(p["points"])]
    margin = float(p.get("margin_km", 0.0))
    lon = np.array(table["lon"].to_pylist(), dtype="float64")
    lat = np.array(table["lat"].to_pylist(), dtype="float64")
    carry = cast("dict[str, str]", p["carry"])
    carried = {c: cast("list[Any]", table[src].to_pylist()) for c, src in carry.items()}
    area_column = str(p.get("area_column", "area_id"))
    out: dict[str, list[Any]] = {area_column: [], **{c: [] for c in carry}}
    for name in names:
        near = np.zeros(len(lon), dtype=bool)
        for x0, y0, x1, y1 in _boxes(areas[name]):
            cx, cy = np.clip(lon, x0, x1), np.clip(lat, y0, y1)
            candidate = (np.abs(lat - cy) < margin / _KM_PER_DEGREE + 1.0) & (np.abs(lon - cx) < 5.0)
            for i in np.flatnonzero(candidate & ~near):
                if haversine_km(float(lon[i]), float(lat[i]), np.array([cx[i]]), np.array([cy[i]]))[0] <= margin:
                    near[i] = True
        for i in np.flatnonzero(near):
            out[area_column].append(name)
            for c in carry:
                out[c].append(carried[c][int(i)])
    return pa.Table.from_pydict({c: pa.array(v) for c, v in out.items()})
