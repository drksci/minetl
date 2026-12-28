"""WFS pages in GML, for a service that answers no GeoJSON.

The properties are read here, from the XML: every value is the text served, and none is typed. A column is an element
or an XML attribute of the feature, named by the local names that lead to it (`code`, `inspireId.Identifier.localId`,
an attribute `use_href`), so nothing with a name already taken is dropped. A repeated one is a list of strings. The
envelope (`boundedBy`) is not a property. The feature's `gml:id` is `feature_id`; where a service gives its features
none, it is null, nothing is numbered and the table has no row key.

GDAL reads the geometry (through `pyogrio`), with x = longitude or easting whatever axis order the CRS declares.
Nothing is reprojected: a `srsName` that is not the entry's `crs` refuses the page. GDAL reads a coordinate that is
not a number as zero, so the coordinates are checked here first: such a feature has a null `geometry_wkb` and the
reason in `geometry_error`.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio and pyarrow ship partial types)
import re
import tempfile
import warnings
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

import pyarrow as pa

from minetl.connectors.ports import own_name
from minetl.core.arrow import with_added
from minetl.core.errors import ChangedShapeError, TransientError

GML_MEDIA = "application/gml+xml"
_GML_CONFIG = {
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
    values: dict[str, list[str | None]]
    error: str | None  # why its geometry cannot be read
    has_geometry: bool


def local_name(tag: str) -> str:
    """An element's or attribute's name without its namespace."""
    return tag.rsplit("}", 1)[-1]


def gml_page(body: bytes) -> tuple[ET.Element, list[ET.Element]]:
    """A GML feature collection's root and features; an exception report or any other body is refused."""
    if body.lstrip()[:1] != b"<":
        raise ChangedShapeError(f"a WFS page is not GML: {body[:200]!r}")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise TransientError(f"a WFS page is cut short: {exc}") from None
    if local_name(root.tag) != "FeatureCollection":
        raise ChangedShapeError(f"a WFS page is not a GML FeatureCollection: {body[:200]!r}")
    members = [c for c in root if local_name(c.tag) in ("member", "featureMember", "featureMembers")]
    return root, [feature for member in members for feature in member]


def matched(root: ET.Element) -> int | None:
    value = root.get("numberMatched", "")
    return int(value) if value.isdigit() else None


def _geometries(element: ET.Element) -> Iterator[ET.Element]:
    """The outermost geometries under a feature; its envelope is not one."""
    for child in element:
        if local_name(child.tag) in _GEOMETRIES:
            yield child
        elif local_name(child.tag) != "boundedBy":
            yield from _geometries(child)


def _numbers(geometry: ET.Element) -> bool:
    for element in geometry.iter():
        if local_name(element.tag) in _COORDINATES and len(element) == 0:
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
    fid = next((v for k, v in element.attrib.items() if local_name(k) in ("id", "fid")), None)
    values: dict[str, list[str | None]] = {}
    _values(element, "", values)
    error = None if all(_numbers(g) for g in found) else "a coordinate is not a number"
    return Feature(fid, values, error, bool(found))


def _values(element: ET.Element, path: str, into: dict[str, list[str | None]]) -> None:
    for child in element:
        name = local_name(child.tag)
        if name in _GEOMETRIES or name == "boundedBy":
            continue
        here = f"{path}.{name}" if path else name
        for attribute, value in child.attrib.items():
            into.setdefault(f"{here}_{local_name(attribute)}", []).append(value)
        if len(child):
            _values(child, here, into)
        else:
            into.setdefault(here, []).append(child.text if child.text and child.text.strip() else None)


def _geometry_column(body: bytes) -> list[bytes | None]:
    """The geometry of each feature of a page, in the page's order."""
    import pyogrio  # loaded here: the registry imports every module, and only GML, shapefile and geodatabase need it

    pyogrio.set_gdal_config_options(_GML_CONFIG)
    with tempfile.TemporaryDirectory() as folder, warnings.catch_warnings():  # GDAL writes a schema beside the page
        warnings.simplefilter("ignore", RuntimeWarning)  # about its own columns, which are not used
        path = Path(folder) / "page.gml"
        path.write_bytes(body)
        try:
            meta, table = pyogrio.read_arrow(path)
        except Exception as exc:
            raise ChangedShapeError(f"the GML cannot be read: {exc}") from None
    name = str(meta.get("geometry_name") or "wkb_geometry")
    return table[name].to_pylist() if name in table.column_names else [None] * table.num_rows


def gml_table(bodies: Iterable[bytes], crs: str | None) -> pa.Table:
    """Every page's features as one table, sorted by `feature_id`, or as served when they have none."""
    code = crs.rsplit(":", 1)[-1] if crs else None
    features: list[Feature] = []
    wkb: list[bytes | None] = []
    for body in bodies:
        _, elements = gml_page(body)
        here = [_feature(e, code) for e in elements]
        if any(f.has_geometry for f in here):
            geometries = _geometry_column(body)
            if len(geometries) != len(here):
                raise ChangedShapeError("GDAL read another number of features than the page holds")
        else:
            geometries = [None] * len(here)
        features.extend(here)
        wkb.extend(geometries)
    ids = [f.fid for f in features]
    served = [i for i in ids if i is not None]
    if served and len(served) != len(ids):
        raise ChangedShapeError("some WFS features have an id and some have none")
    if len(set(served)) != len(served):
        raise ChangedShapeError("a WFS feature id is served twice")
    names = list(dict.fromkeys(n for f in features for n in f.values))
    columns: dict[str, pa.Array] = {own_name("feature_id", names): pa.array(ids, type=pa.string())}
    for name in names:
        values = [f.values.get(name) for f in features]
        if any(v is not None and len(v) > 1 for v in values):
            columns[name] = pa.array(values, type=pa.list_(pa.string()))
        else:
            columns[name] = pa.array([v[0] if v else None for v in values], type=pa.string())
    if any(f.has_geometry for f in features):
        errors = [
            f.error or ("GDAL could not read the geometry" if f.has_geometry and g is None else None)
            for f, g in zip(features, wkb, strict=True)
        ]
        columns[own_name("geometry_wkb", names)] = pa.array(
            [None if e else g for e, g in zip(errors, wkb, strict=True)], type=pa.binary()
        )
        if any(errors):
            columns[own_name("geometry_error", names)] = pa.array(errors, type=pa.string())
    ours = (own_name(n, names) for n in ("feature_id", "geometry_wkb", "geometry_error"))
    result = with_added(pa.Table.from_pydict(columns), *ours)
    return result.take(pa.array(sorted(range(len(ids)), key=lambda i: ids[i] or ""), type=pa.int64()))
