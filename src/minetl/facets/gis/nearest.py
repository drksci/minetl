"""`gis:nearest_geometry`: for each site, the nearest feature of a layer of lines or polygons, in metres.

`gis:near` measures point to point by great circle; a stream or a boundary is a line, so the distance is measured to
the geometry in a metric CRS (`core.spatial.nearest`). Generic: the layer is any source table with `geometry_wkb`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core import spatial
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


@executor("gis", "nearest_geometry", uses=lambda p: [str(p["subject"]), str(p["target"])])
def nearest_geometry(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    sites, layer = inputs[str(p["subject"])], inputs[str(p["target"])]
    located = [
        (sid, lon, lat)
        for sid, lon, lat in zip(*(sites[c].to_pylist() for c in ("site_id", "lon", "lat")), strict=True)
        if lon is not None and lat is not None
    ]
    ids = [str(s[0]) for s in located]
    lons, lats = [float(s[1]) for s in located], [float(s[2]) for s in located]
    wkb = cast("list[bytes | None]", layer["geometry_wkb"].to_pylist())
    names = layer[str(p["name_column"])].to_pylist() if p.get("name_column") else [None] * len(wkb)
    keys = layer[str(p["id_column"])].to_pylist()
    hits = spatial.nearest(
        lons, lats, wkb, source_crs=str(p.get("crs", "EPSG:4283")), max_distance_m=float(p["max_km"]) * 1000
    )
    rows: list[dict[str, Any]] = [
        {
            "site_id": ids[h.point],
            "feature_id": str(keys[h.feature]),
            "feature_name": names[h.feature],
            "distance_m": round(h.distance_m, 1),
            "edition": str(p.get("edition") or ""),
        }
        for h in hits
    ]
    rows.sort(key=lambda r: r["site_id"])
    schema = pa.schema(
        [
            ("site_id", pa.string()),
            ("feature_id", pa.string()),
            ("feature_name", pa.string()),
            ("distance_m", pa.float64()),
            ("edition", pa.string()),
        ]
    )
    return pa.Table.from_pylist(rows, schema=schema)
