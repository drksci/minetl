"""Which files of a collection are asked for, and in what order.

The catalogue entry says (`options.select`): `near` names a facet in the store, and files are ordered by their distance
from its points and, with `within_km`, bounded by it. `has` names a column a row must have a value above zero in to
count; without it every row with a point counts. A file's distance is its record's footprint, from the listing source's
`documents` table. Without `select` the order is by record and file id. Nothing here is part of a snapshot's identity.

Distances are approximate: a degree of longitude is shortened by the cosine of the mean latitude of the footprints
being scored, which is good within one publisher's region and not across a continent.

A file that failed before goes to the end, fewest failures first, so a few dead ones at the head never hold up the rest.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

import pyarrow.parquet as pq
import shapely

from minetl.connectors.ckan import DOCUMENTS
from minetl.contracts import facet_prefix, table_resource, tables_prefix
from minetl.landing.collection import CollectionAdapter
from minetl.landing.ports import FetchUnit
from minetl.store.files import Files

KM_PER_DEGREE = 111.2


async def _parquet(store: Files, path: str) -> Any:
    return store.local_path(path) or io.BytesIO(await store.read(path))


async def anchor_points(store: Files, facet: str, has: str | None) -> list[tuple[float, float]]:
    """(lon, lat) of the facet's rows; with `has`, only of rows whose value in that column is above zero."""
    points: list[tuple[float, float]] = []
    for path in await store.list(facet_prefix(facet)):
        if not path.endswith(".parquet"):
            continue
        read = await _parquet(store, path)
        for row in pq.read_table(read, columns=["lon", "lat", *([has] if has else [])]).to_pylist():
            if row["lon"] is not None and row["lat"] is not None and (not has or (row[has] or 0) > 0):
                points.append((row["lon"], row["lat"]))
    return points


def scores(boxes: Sequence[Sequence[float] | None], points: Sequence[tuple[float, float]]) -> list[float]:
    """For each footprint: km to the nearest point plus half its diagonal, so a report about one mine comes before
    one whose footprint is half the state and only happens to cover it. No footprint: inf."""
    out = [math.inf] * len(boxes)
    have = [i for i, b in enumerate(boxes) if b]
    if not have:
        return out
    corners = [b for b in boxes if b]
    k = math.cos(math.radians(sum(y0 + y1 for _, y0, _, y1 in corners) / (2 * len(corners))))
    shapes = [shapely.box(x0 * k, y0, x1 * k, y1) for x0, y0, x1, y1 in corners]
    tree = shapely.STRtree(shapely.points([(x * k, y) for x, y in points]))
    nearest: Any = cast("Any", tree).query_nearest(shapes, return_distance=True, all_matches=False)
    found, degrees = cast("list[int]", nearest[0][0].tolist()), cast("list[float]", nearest[1].tolist())
    for n, d in zip(found, degrees, strict=True):
        x0, y0, x1, y1 = corners[n]
        out[have[n]] = (d + math.hypot((x1 - x0) * k, y1 - y0) / 2) * KM_PER_DEGREE
    return out


async def record_scores(store: Files, source: str, near: str, has: str | None) -> dict[str, float]:
    """Record id -> score, from the footprints in the listing source's `documents` table."""
    points = await anchor_points(store, near, has)
    if not points:  # every footprint would be at no distance, and the bound would let in the whole set
        raise ValueError(f"the facet {near} has no points to measure from")
    boxes: dict[str, Any] = {}
    for path in await store.list(tables_prefix(source)):
        if path.endswith(".parquet") and table_resource(path) == DOCUMENTS:
            for row in pq.read_table(await _parquet(store, path), columns=["native_id", "bbox"]).to_pylist():
                boxes[row["native_id"]] = row["bbox"]
    return dict(zip(boxes, scores(list(boxes.values()), points), strict=True))


async def selection(
    store: Files, collection: CollectionAdapter, failures: Mapping[str, int]
) -> Callable[[list[FetchUnit]], list[FetchUnit]]:
    """What `land.land_collection` is given to pick and order the listed files."""
    pick = collection.options.select
    near, within_km = (pick.near, pick.within_km) if pick else (None, None)
    score = await record_scores(store, collection.options.from_source, pick.near, pick.has) if pick else {}

    def select(units: list[FetchUnit]) -> list[FetchUnit]:
        def key(u: FetchUnit) -> tuple[int, float, str, str]:
            record = u.record or ""
            return (failures.get(u.unit_id, 0), score.get(record, math.inf) if near else 0.0, record, u.unit_id)

        kept = [u for u in units if within_km is None or score.get(u.record or "", math.inf) <= within_km]
        return sorted(kept, key=key)

    return select
