"""Point-in-polygon, two generic executors on shapely (D151 `gis`).

`gis:areas_of`: for each site, the polygon of each listed layer that contains it, as columns (state, local government
area, locality, mining district: one row a site, null where no polygon contains it). Every layer carries its edition
(the publisher's own release string, from the catalogue), stamped beside the value so a boundary change is visible.

`gis:overlaps`: for each site, every polygon of one layer that contains it, as link rows (tenements: a site can lie in
several). A layer is an ordinary source table with a `geometry_wkb` column (`sources/arcgis_table.py`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core.links import LinkLevel, LinkMethod
from minetl.facets.executors import executor
from minetl.facets.geo import containing, polygons_from_wkb
from minetl.facets.linkrows import LinkRows, fill_template
from minetl.facets.ports import RunContext


def _site_points(sites: pa.Table) -> list[tuple[str, float | None, float | None]]:
    ids = cast("list[str]", sites["site_id"].to_pylist())
    lon = cast("list[float | None]", sites["lon"].to_pylist())
    lat = cast("list[float | None]", sites["lat"].to_pylist())
    return list(zip(ids, lon, lat, strict=True))


def _uses_areas(p: Mapping[str, Any]) -> list[str]:
    return ["sites", *(str(layer["binding"]) for layer in cast("list[dict[str, Any]]", p["layers"]))]


@executor("gis", "areas_of", uses=_uses_areas)
def areas_of(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    layers = cast("list[dict[str, Any]]", ctx.params["layers"])
    sites = _site_points(inputs["sites"])
    columns: dict[str, list[Any]] = {"site_id": [s[0] for s in sites]}
    for layer in layers:
        table = inputs[str(layer["binding"])]
        shapes, tree = polygons_from_wkb(cast("list[bytes | None]", table["geometry_wkb"].to_pylist()))
        names = cast("list[Any]", table[str(layer["name_column"])].to_pylist())
        codes = cast("list[Any]", table[str(layer["code_column"])].to_pylist()) if layer.get("code_column") else None
        name_out, code_out, edition_out = layer["name_out"], layer.get("code_out"), layer.get("edition_out")
        columns[name_out] = []
        if code_out:
            columns[code_out] = []
        for _, lon, lat in sites:
            hit = containing(tree, shapes, lon, lat) if lon is not None and lat is not None else []
            first = (
                min(hit, key=lambda i: cast("Any", shapes[i]).area) if hit else None
            )  # the smallest polygon that holds it
            columns[name_out].append(None if first is None else str(names[first]))
            if code_out:
                columns[code_out].append(None if first is None or codes is None else str(codes[first]))
        if edition_out:
            columns[edition_out] = [str(layer.get("edition") or "")] * len(sites)
    return pa.Table.from_pydict({k: pa.array(v, type=pa.string()) for k, v in columns.items()})


@executor("gis", "overlaps", uses=lambda p: ["sites", str(p["polygons"])])
def overlaps(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    table = inputs[str(p["polygons"])]
    shapes, tree = polygons_from_wkb(cast("list[bytes | None]", table["geometry_wkb"].to_pylist()))
    rows = table.drop(["geometry_wkb"]).to_pylist()
    out = LinkRows()
    for sid, lon, lat in _site_points(inputs["sites"]):
        if lon is None or lat is None:
            continue
        for i in containing(tree, shapes, lon, lat):
            row = rows[i]
            out.add(
                site_id=sid, source_id=str(p["source_id"]), record_kind=str(p["record_kind"]),
                record_id=str(row[str(p["record_id"])]),
                title=fill_template(cast("str | None", p.get("title")), row),
                url=fill_template(cast("str | None", p.get("url")), row),
                link_method=LinkMethod.POSITION.value, link_level=LinkLevel(str(p.get("level", "site"))).value,
                confidence=float(p.get("confidence", 0.7)), evidence="site lies inside the record's polygon",
                distance_km=0.0,
            )  # fmt: skip
    return out.table()
