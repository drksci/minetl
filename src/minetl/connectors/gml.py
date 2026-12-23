"""WFS pages in GML, for a service that answers no GeoJSON.

GDAL reads the GML (through `pyogrio`), told to report every value as the text served: it guesses no types. Columns are
those GDAL names from the elements and attributes, a repeated element is a list of strings, and the feature's `gml:id`
is `feature_id`. Coordinates come out as x = longitude or easting, whatever axis order the CRS declares. Nothing is
reprojected: a `srsName` that is not the entry's `crs` refuses the page.

GDAL reads a coordinate that is not a number as zero, so the coordinates are checked here first: such a feature has a
null `geometry_wkb` and the reason in `geometry_error`.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio and pyarrow ship partial types)
import re
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import pyarrow as pa

from minetl.core.errors import ChangedShapeError, TransientError

GML_MEDIA = "application/gml+xml"
_GML_CONFIG = {
    "GML_FIELDTYPES": "ALWAYS_STRING",
    "GML_ATTRIBUTES_TO_OGR_FIELDS": "YES",
    "GML_DOWNLOAD_SCHEMA": "NO",  # GDAL would otherwise request the page's schema itself, past the project's client
    "GML_SKIP_RESOLVE_ELEMS": "ALL",
}
_COORDINATES = ("pos", "posList", "coordinates", "X", "Y", "Z", "lowerCorner", "upperCorner")
_GEOMETRIES = (
    *("Point", "LineString", "Curve", "Polygon", "Surface", "CompositeSurface", "CompositeCurve"),
    *("MultiPoint", "MultiLineString", "MultiCurve", "MultiPolygon", "MultiSurface", "MultiGeometry"),
)


class Feature(NamedTuple):
    fid: str | None
    error: str | None  # why its geometry cannot be read
    has_geometry: bool


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def gml_page(body: bytes) -> tuple[ET.Element, list[ET.Element]]:
    """A GML feature collection's root and features; an exception report or any other body is refused."""
    if body.lstrip()[:1] != b"<":
        raise ChangedShapeError(f"a WFS page is not GML: {body[:200]!r}")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise TransientError(f"a WFS page is cut short: {exc}") from None
    if _local(root.tag) != "FeatureCollection":
        raise ChangedShapeError(f"a WFS page is not a GML FeatureCollection: {body[:200]!r}")
    members = [c for c in root if _local(c.tag) in ("member", "featureMember", "featureMembers")]
    return root, [feature for member in members for feature in member]


def matched(root: ET.Element) -> int | None:
    value = root.get("numberMatched", "")
    return int(value) if value.isdigit() else None


def _geometries(element: ET.Element) -> Iterator[ET.Element]:
    """The outermost geometries under a feature; its envelope is not one."""
    for child in element:
        if _local(child.tag) in _GEOMETRIES:
            yield child
        elif _local(child.tag) != "boundedBy":
            yield from _geometries(child)


def _numbers(geometry: ET.Element) -> bool:
    for element in geometry.iter():
        if _local(element.tag) in _COORDINATES and len(element) == 0:
            tokens = re.split(r"[\s,]+", (element.text or "").strip())
            try:
                for token in tokens:
                    float(token)
            except ValueError:
                return False
    return True


def _feature(element: ET.Element, code: str | None) -> Feature:
    found = list(_geometries(element))
    if len(found) > 1:
        raise ChangedShapeError("a WFS feature has two geometries, and one column holds one")
    for geometry in found:
        for part in geometry.iter():
            name = part.get("srsName")
            if code and name:
                got = re.split(r"[:/#]", name)[-1]
                if ("4326" if got == "CRS84" else got) != code:
                    raise ChangedShapeError(f"the GML is in {name}, not the entry's EPSG:{code}")
    fid = next((v for k, v in element.attrib.items() if _local(k) in ("id", "fid")), None)
    error = None if all(_numbers(g) for g in found) else "a coordinate is not a number"
    return Feature(fid, error, bool(found))


def _read(body: bytes) -> pa.Table:
    import pyogrio  # loaded here: the registry imports every module, and only GML, shapefile and geodatabase need it

    pyogrio.set_gdal_config_options(_GML_CONFIG)
    with tempfile.TemporaryDirectory() as folder:  # GDAL writes its own schema file beside the page
        path = Path(folder) / "page.gml"
        path.write_bytes(body)
        try:
            meta, table = pyogrio.read_arrow(path)
        except Exception as exc:
            raise ChangedShapeError(f"the GML cannot be read: {exc}") from None
    geometry = str(meta.get("geometry_name") or "wkb_geometry")
    names = ["\0geometry" if n == geometry else n for n in table.column_names]
    return table.rename_columns(names).replace_schema_metadata()


def gml_table(bodies: Iterable[bytes], crs: str | None) -> pa.Table:
    """Every page's features as one table, sorted by `feature_id`."""
    code = crs.rsplit(":", 1)[-1] if crs else None
    features: list[Feature] = []
    pages: list[tuple[pa.Table, int]] = []
    for body in bodies:
        _, elements = gml_page(body)
        if not elements:
            continue
        here = [_feature(e, code) for e in elements]
        table = _read(body)
        if table.num_rows != len(here) or "gml_id" not in table.column_names:
            raise ChangedShapeError("a WFS feature has no string id")
        if table["gml_id"].to_pylist() != [f.fid for f in here]:
            raise ChangedShapeError("GDAL read the features in another order than the page's")
        features.extend(here)
        pages.append((table, table.num_rows))
    ids = [f.fid for f in features]
    if len(set(ids)) != len(ids):
        raise ChangedShapeError("a WFS feature id is served twice")
    names = list(dict.fromkeys(n for t, _ in pages for n in t.column_names if n not in ("gml_id", "\0geometry")))
    if {"feature_id", "geometry_wkb", "geometry_error"} & set(names):
        raise ChangedShapeError("a property is named feature_id, geometry_wkb or geometry_error")
    columns: dict[str, pa.Array] = {"feature_id": pa.array(ids, type=pa.string())}
    for name in names:
        values: list[Any] = []
        for table, rows in pages:
            values.extend(table[name].to_pylist() if name in table.column_names else [None] * rows)
        if any(isinstance(v, list) for v in values):
            values = [v if v is None or isinstance(v, list) else [v] for v in values]
            columns[name] = pa.array(values, type=pa.list_(pa.string()))
        else:
            columns[name] = pa.array(values, type=pa.string())
    if any(f.has_geometry for f in features):
        wkb: list[bytes | None] = []
        for table, rows in pages:
            wkb.extend(table["\0geometry"].to_pylist() if "\0geometry" in table.column_names else [None] * rows)
        errors = [
            f.error or ("GDAL could not read the geometry" if f.has_geometry and g is None else None)
            for f, g in zip(features, wkb, strict=True)
        ]
        columns["geometry_wkb"] = pa.array(
            [None if e else g for e, g in zip(errors, wkb, strict=True)], type=pa.binary()
        )
        if any(errors):
            columns["geometry_error"] = pa.array(errors, type=pa.string())
    result = pa.Table.from_pydict(columns)
    return result.take(pa.array(sorted(range(len(ids)), key=lambda i: ids[i] or ""), type=pa.int64()))
