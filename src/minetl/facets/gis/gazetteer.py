"""`gis:gazetteer`: a gazetteer of places from tagged points and administrative boundaries.

`points` is a table of named points (`osm_id`, `name`, a class tag, `lon`, `lat`, `wikidata`); `boundaries` is a table
of areas with their `admin_level`; `items` is a table of knowledge-base items with a population (`item`, `itemLabel`,
`coord` as WKT, `pop`). Each place gets the state and local government area that contain it. The same place is often
mapped twice (a point and the area around it), so rows of one name in one state within `merge_km` of each other are one
place: the best class in `order` stays, and takes the population, item and other names the others carry. A place with
no tagged population takes its item's: the item it names, else the nearest item of the same name within `match_km`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.geo import containing, haversine_km, polygons_from_wkb
from minetl.facets.linkrows import wkt_point
from minetl.facets.ports import RunContext
from minetl.facets.text import normalise


@executor("gis", "gazetteer", uses=lambda p: [str(p["points"]), str(p["boundaries"]), str(p["items"])])
def gazetteer(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    classes = cast("dict[str, str]", p["classes"])  # tag value -> feature class
    order = cast("list[str]", p["order"])  # feature classes, best first
    levels = cast("dict[str, str]", p["levels"])  # output column -> admin_level
    names_from = cast("list[str]", p["other_names"])
    merge_km = float(p["merge_km"])
    tag = str(p["class_column"])

    places: list[dict[str, Any]] = [
        {
            "place_id": r["osm_id"],
            "name": r["name"],
            "feature_class": classes[r[tag]],
            "lon": r["lon"],
            "lat": r["lat"],
            "source_id": str(p["source_id"]),
            "record_id": r.get("wikidata"),
            "population": _count(r.get("population")),
            "alt_names": {n.strip() for c in names_from for n in (r.get(c) or "").split(";") if n.strip()},
        }
        for r in inputs[str(p["points"])].to_pylist()
        if r["name"] and r[tag] in classes
    ]

    boundaries = inputs[str(p["boundaries"])]
    for column, level in levels.items():
        rows = [r for r in boundaries.to_pylist() if r["admin_level"] == level and r["name"]]
        shapes, tree = polygons_from_wkb([cast("bytes", r["geometry_wkb"]) for r in rows])
        for place in places:
            hit = containing(tree, shapes, place["lon"], place["lat"])
            smallest = min(hit, key=lambda i: cast("Any", shapes[i]).area) if hit else None
            place[column] = None if smallest is None else rows[smallest]["name"]

    groups: dict[tuple[str, str | None], list[dict[str, Any]]] = defaultdict(list)
    for place in places:
        groups[(normalise(place["name"]), place.get("state"))].append(place)
    kept: list[dict[str, Any]] = []
    for group in groups.values():
        group.sort(key=lambda r: (order.index(r["feature_class"]), r["population"] is None, r["place_id"]))
        chosen: list[dict[str, Any]] = []
        for place in group:
            near = next((c for c in chosen if _km(c, place) <= merge_km), None)
            if near is None:
                chosen.append(place)
                continue
            near["population"] = place["population"] if near["population"] is None else near["population"]
            near["record_id"] = near["record_id"] or place["record_id"]
            near["alt_names"] |= place["alt_names"]
        kept += chosen

    _populate(kept, inputs[str(p["items"])], float(p["match_km"]))
    kept.sort(key=lambda r: r["place_id"])
    for place in kept:
        place["alt_names"] = "; ".join(sorted(place["alt_names"] - {place["name"]})) or None
    text = ["place_id", "name", "feature_class", *levels, "source_id", "record_id", "alt_names"]
    schema = pa.schema([(c, pa.string()) for c in text] + [(c, pa.float64()) for c in ("lon", "lat", "population")])
    return pa.Table.from_pylist(kept, schema=schema)


def _populate(places: list[dict[str, Any]], items: pa.Table, match_km: float) -> None:
    by_item: dict[str, float] = {}
    by_name: dict[str, list[tuple[float, float, str, float]]] = defaultdict(list)
    for r in items.to_pylist():
        item, population, point = str(r["item"]).rsplit("/", 1)[-1], _count(r["pop"]), wkt_point(r["coord"])
        if population is None:
            continue
        by_item[item] = population
        if point is not None:
            by_name[normalise(r["itemLabel"])].append((point[0], point[1], item, population))
    for place in places:
        if place["population"] is not None:
            continue
        if place["record_id"] in by_item:
            place["population"] = by_item[place["record_id"]]
            continue
        near = [(_km(place, {"lon": c[0], "lat": c[1]}), c[2], c[3]) for c in by_name.get(normalise(place["name"]), [])]
        best = min((c for c in near if c[0] <= match_km), default=None)
        if best is not None:
            place["record_id"], place["population"] = place["record_id"] or best[1], best[2]


def _km(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    return float(haversine_km(a["lon"], a["lat"], np.array([b["lon"]]), np.array([b["lat"]]))[0])


def _count(value: str | None) -> float | None:
    """A stated population: a whole number, with or without thousands separators; anything else is unknown."""
    digits = (value or "").replace(",", "").replace(" ", "").removesuffix(".0")
    return float(digits) if digits.isdigit() else None
