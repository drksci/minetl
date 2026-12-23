"""The `wfs` connector kind: OGC WFS 2.0 feature types read as GeoJSON or GML pages (PLATFORM 3.2).

One kind for every service that answers `GetFeature` with GeoJSON, or with GML only (`gml.py`).
The catalogue entry's `options:` say how:

    type_name         the feature type (`prefix:name`); required
    page_size         features a page (`count`); a page that keeps failing is retried at half the size. A first page
                      answered with a 500 is tried twice more, the last time at half the size, and no further
    sort_by           a property that orders pages (`sortBy`), so `startIndex` paging is stable; the service's own
                      feature id order when absent
    cql_filter        a CQL filter, for a layer that mixes jurisdictions or kinds of feature
    output_format     the service's own name for GeoJSON, as its capabilities list it (`application/json` when unset),
                      or its name for GML where it serves no GeoJSON: a name holding `gml` is read as GML

Behaviour:

- `probe()`: `resultType=hits` gives `numberMatched`; the fingerprint is that count, which is weak (a count can stay
  equal while rows change), so a weekly source is fetched once a week regardless (PIPELINE 4.2).
- `pages()`: `startIndex` paging in order, every body exactly as served. The geometry is asked for in the
  catalogue's `crs`. A service that answers an `ExceptionReport` with status 200 is a failed page, never data.
- `decode()`: one table, `data`. Every property is a column under its own name; a feature's id (not a property) is
  `feature_id`, which the service guarantees unique. Column types come from the values served, since an
  app-schema service gives `DescribeFeatureType` no field list: all integers is `int64`, integers and decimals is
  `float64`, booleans `bool`, text (dates included, as served) `string`, an object or list its JSON text, and a
  column that is null throughout `string`. Two kinds of value in one column is a changed shape. Geometry is the one
  column `geometry_wkb`, as published (no repair, no reprojection). Rows are sorted by `feature_id`. A GML page's
  values are all text, as served (`gml.py`).
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import json
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, cast

import pyarrow as pa
import shapely
from pydantic import BaseModel, ConfigDict
from shapely.geometry import shape

from minetl.connectors.gml import GML_MEDIA, gml_page, gml_table, matched
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe, own_name
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, TransientError

DATA = "data"
JSON = "application/json"
FEATURE_ID = "feature_id"
GEOMETRY_WKB = "geometry_wkb"
_MATCHED = re.compile(rb'numberMatched="(\d+)"')


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class WfsOptions(BaseModel):
    """The keys of `options:` this kind reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type_name: str
    page_size: int = 2000
    min_page_size: int = 100
    sort_by: str | None = None
    cql_filter: str | None = None
    output_format: str = JSON


def _collection(body: bytes) -> dict[str, Any]:
    """The page as a GeoJSON feature collection; an XML exception report or any other body is refused."""
    if body.lstrip()[:1] != b"{":
        raise ChangedShapeError(f"a WFS page is not JSON: {body[:200]!r}")
    try:
        page = cast("dict[str, Any]", json.loads(body))
    except ValueError as exc:
        raise TransientError(f"a WFS page is cut short: {exc}") from None  # a body the server stopped sending
    if page.get("type") != "FeatureCollection" or not isinstance(page.get("features"), list):
        raise ChangedShapeError("a WFS page is not a GeoJSON FeatureCollection")
    return page


@connector("wfs")
class WfsConnector:
    """Implements `connectors.ports.Connector` for one feature type."""

    Options = WfsOptions

    def __init__(
        self,
        spec: ConnectorSpec,
        options: WfsOptions,
        context: ConnectorContext,
        *,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._spec, self._options, self._http = spec, options, context.http
        self._log = log or _stderr
        self._size = options.page_size
        self._unkeyed = False  # a GML service whose features have no id
        self._id = FEATURE_ID  # our id column, as `decode` named it
        self._gml = "gml" in options.output_format.lower()
        self._count: int | None = None
        self.cache: PageCache | None = None
        self.max_pages: int | None = None  # a sample stops after this many pages

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return None if self._unkeyed else self._id

    # -- requests ---------------------------------------------------------------------------------------------------

    def _params(self, request_type: str | None = None) -> dict[str, str | int]:
        o = self._options
        params: dict[str, str | int] = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": o.type_name,
        }
        if request_type is not None:
            params["resultType"] = request_type
        else:
            params["outputFormat"] = o.output_format
            if self._spec.crs:
                params["srsName"] = self._spec.crs
            if o.sort_by:
                params["sortBy"] = o.sort_by
        if o.cql_filter:
            params["cql_filter"] = o.cql_filter
        return params

    def probe(self) -> Probe:
        return Probe(fingerprint=f"type={self._options.type_name};count={self.count()}", strong=False)

    def count(self) -> int | None:
        if self._count is None:
            body = self._http.get(self._spec.url, self._params("hits")).body
            found = _MATCHED.search(body[:4096])
            if found is None:
                raise ChangedShapeError(f"resultType=hits gave no numberMatched: {body[:200]!r}")
            self._count = int(found.group(1))
        return self._count

    def pages(self) -> Iterator[Page]:
        start, index = 0, 0
        while True:
            key = f"start-{start:09d}"
            body = self.cache.get(key) if self.cache else None
            if body is None:
                body = self._fetch(start)
                if self.cache:
                    self.cache.put(key, body)
            returned, total = self._counts(body)
            yield Page(index=index, body=body, media_type=GML_MEDIA if self._gml else JSON)
            index += 1
            start += returned
            if not returned or (total is not None and start >= total) or index == self.max_pages:
                return

    def _counts(self, body: bytes) -> tuple[int, int | None]:
        """The features a page holds and the number matched, if it says; a body that is no page is refused."""
        if self._gml:
            root, features = gml_page(body)
            return len(features), matched(root)
        page = _collection(body)
        total = page.get("numberMatched")
        return len(cast("list[object]", page["features"])), total if isinstance(total, int) else None

    def _fetch(self, start: int) -> bytes:
        """One page, retried; a transient failure halves the page size and tries again.

        A 500 on the first page says the service will not answer this request, not that the page is too big, so it
        gets one smaller size and no more.
        """
        last_try = False
        while True:
            params = {**self._params(), "startIndex": start, "count": self._size}
            try:
                retries = 0 if last_try else 1 if start == 0 and self._size == self._options.page_size else 2
                body = self._http.get(self._spec.url, params, retries=retries).body
                self._counts(body)  # an exception report or a cut-short body is raised here, so it can be halved
                return body
            except TransientError as exc:
                if last_try or self._size // 2 < self._options.min_page_size:
                    raise
                last_try = start == 0 and exc.status == 500
                self._size //= 2
                self._log(f"  page at {start} failed ({exc}); trying {self._size} features a page")

    # -- decoding ---------------------------------------------------------------------------------------------------

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        if self._gml:
            table = gml_table((page.body for page in pages), self._spec.crs)
            self._id = table.column_names[0]
            self._unkeyed = bool(table.num_rows) and table[self._id].null_count == table.num_rows
            return {DATA: table}
        features: list[dict[str, Any]] = []
        for page in pages:
            features.extend(cast("list[dict[str, Any]]", _collection(page.body)["features"]))
        table = build_table(features)
        self._id = table.column_names[0]
        return {DATA: table}


def _kind(values: Sequence[object]) -> str:
    kinds = {
        "bool"
        if isinstance(v, bool)
        else "int"
        if isinstance(v, int)
        else "float"
        if isinstance(v, float)
        else "text"
        if isinstance(v, str)
        else "json"
        for v in values
        if v is not None
    }
    if not kinds:
        return "text"
    if kinds == {"int", "float"}:
        return "float"
    if len(kinds) > 1:
        raise ChangedShapeError(f"a column holds {sorted(kinds)} values")
    return next(iter(kinds))


def build_table(features: list[dict[str, Any]], *, require_id: bool = True, unique_ids: bool = True) -> pa.Table:
    """The features as one table: feature id first, every property, and `geometry_wkb` when any feature has geometry.
    A property with the name of one of our two columns keeps it, and ours is renamed (`own_name`).

    WFS guarantees a string id. Other GeoJSON does not (`require_id=False`): a numeric id is written as text, a feature
    with no id has a null `feature_id` and follows the others in the order served. Nothing is numbered for it.
    """
    ids: list[str | None] = []
    for f in features:
        fid = f.get("id")
        if not require_id and isinstance(fid, int | float) and not isinstance(fid, bool):
            fid = str(fid)
        if not isinstance(fid, str) and (require_id or fid is not None):
            raise ChangedShapeError("a WFS feature has no string id" if require_id else "a feature id is not a value")
        ids.append(fid)
    served = [i for i in ids if i is not None]
    if unique_ids and len(set(served)) != len(served):
        raise ChangedShapeError("a WFS feature id is served twice")
    order = sorted(range(len(features)), key=lambda i: (ids[i] is None, ids[i] or ""))
    names: list[str] = []
    for f in features:
        for name in cast("dict[str, Any]", f.get("properties") or {}):
            if name not in names:
                names.append(name)
    arrays: list[pa.Array] = [pa.array([ids[i] for i in order], type=pa.string())]
    fields: list[pa.Field[Any]] = [pa.field(own_name(FEATURE_ID, names), pa.string())]
    for name in names:
        values = [cast("dict[str, Any]", features[i].get("properties") or {}).get(name) for i in order]
        kind = _kind(values)
        if kind == "json":
            values = [None if v is None else json.dumps(v, sort_keys=True, separators=(",", ":")) for v in values]
        elif kind == "text":
            values = [None if v is None else str(v) for v in values]
        dtype = {"bool": pa.bool_(), "int": pa.int64(), "float": pa.float64()}.get(kind, pa.string())
        try:
            arrays.append(pa.array(values, type=dtype))
        except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
            raise ChangedShapeError(f"column {name!r} does not fit {dtype}: {exc}") from None
        fields.append(pa.field(name, dtype))
    geometries = [features[i].get("geometry") for i in order]
    if any(g is not None for g in geometries):
        arrays.append(pa.array([_wkb(g) for g in geometries], type=pa.binary()))
        fields.append(pa.field(own_name(GEOMETRY_WKB, names), pa.binary()))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


def _wkb(geometry: object) -> bytes | None:
    if not isinstance(geometry, dict):
        return None
    try:
        return bytes(shapely.to_wkb(shape(cast("dict[str, Any]", geometry)), byte_order=1))
    except (ValueError, KeyError, TypeError) as exc:
        raise ChangedShapeError(f"a WFS geometry cannot be read: {exc}") from None
