"""`rule:match_near`: attach a value from a record that has the same name and lies close.

For each subject row (a place), the nearest record whose normalised name equals the subject's and that lies within
`max_km`; the output carries the chosen record's `take` columns, the distance and the record's id. Generic: Wikidata
population onto a gazetteer, a second gazetteer's class onto the first. A subject with no such record is absent from
the output, never filled with a guess.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.geo import haversine_km
from minetl.facets.linkrows import wkt_point
from minetl.facets.ports import RunContext
from minetl.facets.text import normalise


@executor("rule", "match_near", uses=lambda p: [str(p["subject"]), str(p["records"])])
def match_near(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    subjects, records = inputs[str(p["subject"])], inputs[str(p["records"])]
    max_km = float(p["max_km"])
    take = cast("dict[str, str]", p["take"])  # output column -> record column
    by_name: dict[str, list[int]] = defaultdict(list)
    names = cast("list[str | None]", records[str(p["record_name"])].to_pylist())
    for i, n in enumerate(names):
        if n:
            by_name[normalise(n)].append(i)
    coords = cast("list[Any]", records[str(p["record_wkt"])].to_pylist())
    pts = [wkt_point(c) for c in coords]
    sid_col = str(p.get("subject_id", "place_id"))
    carry = cast("list[str]", p.get("carry") or [sid_col])
    out: dict[str, list[Any]] = {
        **{c: [] for c in carry},
        "record_id": [],
        "match_distance_km": [],
        **{c: [] for c in take},
    }
    taken = {c: cast("list[Any]", records[src].to_pylist()) for c, src in take.items()}
    rid = cast("list[Any]", records[str(p["record_id"])].to_pylist())
    carried = {c: cast("list[Any]", subjects[c].to_pylist()) for c in carry}
    for n, (name, lon, lat) in enumerate(
        zip(
            subjects[str(p.get("subject_name", "name"))].to_pylist(),
            subjects["lon"].to_pylist(),
            subjects["lat"].to_pylist(),
            strict=True,
        )
    ):
        for c in carry:
            out[c].append(carried[c][n])
        cand = (
            [i for i in by_name.get(normalise(name), []) if pts[i] is not None]
            if lon is not None and lat is not None
            else []
        )
        best: tuple[int, float] | None = None
        if cand:
            lons = np.array([cast("tuple[float, float]", pts[i])[0] for i in cand])
            lats = np.array([cast("tuple[float, float]", pts[i])[1] for i in cand])
            d = haversine_km(cast("float", lon), cast("float", lat), lons, lats)
            j = int(np.argmin(d))
            if d[j] <= max_km:
                best = (cand[j], round(float(d[j]), 3))
        out["record_id"].append(None if best is None else str(rid[best[0]]))
        out["match_distance_km"].append(None if best is None else best[1])
        for c in take:
            out[c].append(None if best is None else taken[c][best[0]])
    take_types = cast("dict[str, str]", p.get("types") or {})
    arrays: dict[str, pa.Array[Any]] = {}
    for c, v in out.items():
        if c in carried:
            arrays[c] = pa.array(v, type=subjects.schema.field(c).type)
        elif c == "match_distance_km" or take_types.get(c) == "float":
            arrays[c] = pa.array([None if x is None else float(x) for x in v], type=pa.float64())
        else:
            arrays[c] = pa.array(v, type=pa.string())
    return pa.Table.from_pydict(arrays)
