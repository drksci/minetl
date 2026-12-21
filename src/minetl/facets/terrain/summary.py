"""`library:terrain_summary`: what the captured elevation windows say about each site.

The windows are captured by `jobs/capture.py` into one table (`imagery/terrain_products`); this folds its rows to one
row a site: how many surfaces, how many are LiDAR epochs, the finest cell, the latest epoch, and the relief and
steepest slope of the finest surface. Elevation is measured by the service; nothing is interpolated here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


@executor("library", "terrain_summary", uses=lambda p: [str(p["subject"]), str(p["products"])])
def terrain_summary(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    key_column = str(p.get("subject_key", "site_key"))
    by_point: dict[str, list[dict[str, Any]]] = {}
    for row in inputs[str(p["products"])].to_pylist():
        if row["status"] == "ok":
            by_point.setdefault(str(row["point"]), []).append(row)
    out: list[dict[str, Any]] = []
    for site_id, key in zip(
        inputs[str(p["subject"])]["site_id"].to_pylist(), inputs[str(p["subject"])][key_column].to_pylist(), strict=True
    ):
        rows = by_point.get(str(key).rsplit(":", 1)[-1])
        if not rows:
            continue
        finest = min(rows, key=lambda r: (r["ground_cell_m"] is None, r["ground_cell_m"] or 0.0))
        years = [r["epoch_year"] for r in rows if r["epoch_year"] is not None]
        out.append(
            {
                "site_id": site_id,
                "surfaces": len(rows),
                "lidar_epochs": sum(1 for r in rows if r["lidar"]),
                "finest_cell_m": finest["ground_cell_m"],
                "latest_epoch_year": max(years) if years else None,
                "relief_m": finest["relief_m"],
                "slope_max_deg": finest["slope_max_deg"],
            }
        )
    schema = pa.schema(
        [
            ("site_id", pa.string()),
            ("surfaces", pa.int64()),
            ("lidar_epochs", pa.int64()),
            ("finest_cell_m", pa.float64()),
            ("latest_epoch_year", pa.int64()),
            ("relief_m", pa.float64()),
            ("slope_max_deg", pa.float64()),
        ]
    )
    return pa.Table.from_pylist(sorted(out, key=lambda r: r["site_id"]), schema=schema)
