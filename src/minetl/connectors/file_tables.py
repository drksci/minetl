"""Tables of the document-shaped sources, as served: every field a string, every name as the publisher spelled it.

`source/` keeps what was published (ARCHITECTURE section 2): nothing is typed, mapped or dropped here, so the
heritage XML, the CSVs and the SPARQL answer each become one table whose columns are the publisher's
own. Repeated XML elements become a list of strings. Typing and meaning are the business of harmonise and facets.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import csv
import io
import json
import xml.etree.ElementTree as ET
from typing import Any, cast

import pyarrow as pa
import shapely
from pydantic import BaseModel, ConfigDict
from pyproj import Transformer

from minetl.core.errors import ChangedShapeError


class Position(BaseModel):
    """Where a csv row's point is: `lon` and `lat` columns, or the `easting`, `northing` and `zone` of a grid
    (the zone added to `epsg_base`, 28300 for MGA94, is the grid's EPSG code)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lon: str | None = None
    lat: str | None = None
    easting: str | None = None
    northing: str | None = None
    zone: str | None = None
    epsg_base: int | None = None


def _number(value: object) -> float | None:
    try:
        return float(str(value)) if value is not None else None
    except ValueError:
        return None


def point_column(table: pa.Table, position: Position, crs: str | None) -> pa.Array:
    """`geometry_wkb` for a csv table: a point per row, null where a coordinate is missing or not a number."""
    p = position

    def column(name: str) -> list[object]:
        return cast("list[object]", table[name].to_pylist())

    if p.lon and p.lat:
        xs, ys = [_number(v) for v in column(p.lon)], [_number(v) for v in column(p.lat)]
    elif p.easting and p.northing and p.zone and p.epsg_base and crs and crs.startswith("EPSG:"):
        east, north, zone = column(p.easting), column(p.northing), column(p.zone)
        xs, ys = [None] * table.num_rows, [None] * table.num_rows
        transformers: dict[int, Transformer] = {}
        for i in range(table.num_rows):
            e, n, z = _number(east[i]), _number(north[i]), _number(zone[i])
            if e is None or n is None or z is None:
                continue
            code = p.epsg_base + int(z)
            tr = transformers.setdefault(code, Transformer.from_crs(code, int(crs[5:]), always_xy=True))
            xs[i], ys[i] = tr.transform(e, n)
    else:
        raise ChangedShapeError(
            "options.position needs lon and lat, or easting, northing, zone and epsg_base with a crs"
        )
    return pa.array(
        [
            None if x is None or y is None else bytes(shapely.to_wkb(shapely.Point(x, y), byte_order=1))
            for x, y in zip(xs, ys, strict=True)
        ],
        type=pa.binary(),
    )


def _table(columns: dict[str, list[Any]], lists: set[str]) -> pa.Table:
    arrays = {
        name: pa.array(values, type=pa.list_(pa.string()) if name in lists else pa.string())
        for name, values in columns.items()
    }
    return pa.Table.from_pydict(arrays)


def csv_table(body: bytes, *, encoding: str = "utf-8-sig", pad_short_rows: bool = False) -> pa.Table:
    reader = csv.reader(io.StringIO(body.decode(encoding)))
    try:
        header = next(reader)
    except StopIteration:
        raise ChangedShapeError("the CSV is empty") from None
    if len(set(header)) != len(header) or not all(header):
        raise ChangedShapeError("the CSV header has an empty or repeated column name")
    columns: dict[str, list[Any]] = {h: [] for h in header}
    for row in reader:
        if not row:
            continue
        if pad_short_rows and len(row) < len(header):
            row = [*row, *[""] * (len(header) - len(row))]
        if len(row) != len(header):
            raise ChangedShapeError(f"a CSV row has {len(row)} cells, the header {len(header)}")
        for h, cell in zip(header, row, strict=True):
            columns[h].append(cell if cell != "" else None)
    return _table(columns, set())


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def xml_table(body: bytes, *, record_tag: str) -> pa.Table:
    """One row per `record_tag` element; each child element a column, text stripped, repeats a list."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise ChangedShapeError(f"the XML does not parse: {exc}") from None
    records = [e for e in root.iter() if _local(e.tag) == record_tag]
    if not records:
        raise ChangedShapeError(f"the XML has no <{record_tag}> elements")
    rows: list[dict[str, list[str]]] = []
    names: dict[str, None] = {}
    for rec in records:
        row: dict[str, list[str]] = {}
        for child in rec:
            text = " ".join("".join(child.itertext()).split())
            row.setdefault(_local(child.tag), []).append(text)
            names.setdefault(_local(child.tag))
        rows.append(row)
    repeated = {n for r in rows for n, v in r.items() if len(v) > 1}
    columns: dict[str, list[Any]] = {}
    for name in sorted(names):
        if name in repeated:
            columns[name] = [r.get(name, []) for r in rows]
        else:
            columns[name] = [(r[name][0] or None) if name in r else None for r in rows]
    return _table(columns, repeated)


def sparql_json_table(body: bytes) -> pa.Table:
    """One row per binding; each variable a column holding the bound value (a `uri` or a literal) as a string."""
    try:
        data = cast("dict[str, Any]", json.loads(body))
        variables = cast("list[str]", data["head"]["vars"])
        bindings = cast("list[dict[str, dict[str, Any]]]", data["results"]["bindings"])
    except (ValueError, KeyError) as exc:
        raise ChangedShapeError(f"not a SPARQL JSON result: {type(exc).__name__}") from None
    columns: dict[str, list[Any]] = {v: [] for v in variables}
    for b in bindings:
        for v in variables:
            columns[v].append(str(b[v]["value"]) if v in b else None)
    return _table(columns, set())
