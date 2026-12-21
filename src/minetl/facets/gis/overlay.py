"""`gis:overlay`: for each site, every polygon of the listed layers that contains it, as rows of one land table.

`gis:overlaps` makes link rows (a record about a site); this makes the facts of the ground under a site: which
reserve, tenement, designated area. Generic: a layer is any source table with `geometry_wkb`, and each output column
is declared per layer as a value spec, so no source, publisher or consumer is named here.

A value spec is a column name, or a mapping with one of
    constant: text                       the same value for every row of the layer
    column | columns: [..]               the first non-empty of these columns, then optionally
        map: {raw: out}, default: x      a value map (an unmapped value is kept unless `default` is given)
        pattern: regex                   the first group of the first match (a link inside markup)
        only_matching: regex             the value only if every `;`-separated part matches (a holder is published
                                         only when it is a company; anything that could name a person is null)
Dates are written as ISO dates. The columns are the same for every layer, so layers stack into one table.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.geo import containing, polygons_from_wkb
from minetl.facets.ports import RunContext

COLUMNS = (
    "site_id", "layer", "area_id", "name", "class", "status", "holder", "date_from", "date_to", "source_id",
    "retrieved", "url",
)  # fmt: skip
_FIELDS = ("area_id", "name", "class", "status", "holder", "date_from", "date_to", "url")
_DATES = frozenset({"date_from", "date_to"})


def _text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def _value(spec: object, row: Mapping[str, Any]) -> str | None:
    if spec is None:
        return None
    if isinstance(spec, str):
        return _text(row.get(spec))
    s = cast("Mapping[str, Any]", spec)
    if "constant" in s:
        return _text(s["constant"])
    columns = cast("list[str]", s.get("columns") or [s["column"]])
    found = next((t for t in (_text(row.get(c)) for c in columns) if t), None)
    if found is None:
        return _text(s.get("default"))
    if "map" in s:
        mapping = cast("Mapping[str, str]", s["map"])
        return _text(mapping.get(found, s.get("default", found)))
    if "pattern" in s:
        m = re.search(str(s["pattern"]), found)
        return m.group(1) if m else None
    if "only_matching" in s:
        parts = [p.strip() for p in found.split(";") if p.strip()]
        ok = bool(parts) and all(re.search(str(s["only_matching"]), p, re.I) for p in parts)
        return found if ok else None
    return found


@executor("gis", "overlay", uses=lambda p: ["sites", *(str(layer["binding"]) for layer in p["layers"])])
def overlay(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    layers = cast("list[Mapping[str, Any]]", ctx.params["layers"])
    sites = inputs["sites"]
    points = list(zip(*(sites[c].to_pylist() for c in ("site_id", "lon", "lat")), strict=True))
    out: dict[str, list[str | None]] = {c: [] for c in COLUMNS}
    for layer in layers:
        table = inputs[str(layer["binding"])]
        shapes, tree = polygons_from_wkb(cast("list[bytes | None]", table["geometry_wkb"].to_pylist()))
        rows = table.drop(["geometry_wkb"]).to_pylist()
        for site_id, lon, lat in points:
            if lon is None or lat is None:
                continue
            for i in sorted(containing(tree, shapes, lon, lat)):
                row = rows[i]
                values = {f: _value(layer.get(f), row) for f in _FIELDS}
                if values["area_id"] is None:
                    continue
                values.update(site_id=str(site_id), layer=str(layer["layer"]), source_id=str(layer["source_id"]),
                              retrieved=_text(layer.get("retrieved")))  # fmt: skip
                for c in COLUMNS:
                    out[c].append(values.get(c))
    return pa.Table.from_pydict({c: pa.array(v, type=pa.string()) for c, v in out.items()})
