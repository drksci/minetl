"""Gives the area each publisher states for a document, so that documents can be searched by area.

The `extent` producer: it needs no text read. One row per document and stated extent, from the `documents` table of
a report source: the shape the publisher gave, in WGS84. The connector keeps one shape a record, the finest the
record has, so an envelope that only repeats it has no row. A named reference system is converted; an unnamed one is
read as it stands and `crs_as_stated` is null. A shape that names a system nobody knows, or is no longitude and
latitude afterwards, has no row: the published table still holds it as stated (D176).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, cast

import numpy as np
import pyarrow as pa
import shapely
from pyproj import Transformer
from pyproj.exceptions import CRSError

from minetl.contracts.states import Cost
from minetl.producers.spec import Output, ProducerSpec

EXTENT = ProducerSpec(
    id="extent",
    version=1,
    outputs=(Output("document_extent", id=("document_id", "stated_in")),),
    cost=Cost.CPU,
)
COLUMNS = ("urn", "geometry_wkb", "geometry_field", "crs")  # of `documents`
SCHEMA = pa.schema(
    [
        ("document_id", pa.string()),
        ("geometry", pa.binary()),  # WKB, WGS84
        ("bbox", pa.list_(pa.float64())),  # west, south, east, north
        ("stated_in", pa.string()),  # the publisher's field
        ("crs_as_stated", pa.string()),
        ("licence", pa.string()),
    ]
)


@lru_cache
def _to_wgs84(crs: str) -> Transformer | None:
    try:
        return Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    except CRSError:
        return None


def _wgs84(shape: Any, crs: str | None) -> Any:
    if crs is None:
        return shape
    transformer = _to_wgs84(crs)
    if transformer is None:
        return None

    def convert(xy: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        return np.array(list(cast("Any", transformer).itransform(xy)))

    return shapely.transform(shape, convert)


def extent_rows(documents: pa.Table, *, licence: str | None) -> pa.Table:
    """The rows of one part of a report source's `documents` table, `licence` that source's."""
    rows: dict[str, list[Any]] = {name: [] for name in SCHEMA.names}
    for batch in documents.select(list(COLUMNS)).to_batches(4096):
        urns, wkb, fields, systems = (batch[c].to_pylist() for c in COLUMNS)
        shapes = cast("Any", shapely.from_wkb(np.array(wkb, dtype=object), on_invalid="ignore"))
        for urn, shape, field, crs in zip(urns, shapes, fields, systems, strict=True):
            if shape is None or shape.is_empty:
                continue
            shape = _wgs84(shape, crs)
            if shape is None:
                continue
            x0, y0, x1, y1 = shape.bounds
            if not (-180 <= x0 <= x1 <= 180 and -90 <= y0 <= y1 <= 90):
                continue
            wkb84 = cast("bytes", shapely.to_wkb(shape))
            values: tuple[Any, ...] = (urn, wkb84, [x0, y0, x1, y1], field, crs, licence)
            for name, value in zip(SCHEMA.names, values, strict=True):
                rows[name].append(value)
    return pa.Table.from_pydict(rows, schema=SCHEMA)
