"""The `wfs` connector kind: OGC WFS 2.0 feature types read as GeoJSON or GML pages (PLATFORM 3.2).

One kind for every service that answers `GetFeature` with GeoJSON, or with GML only (`gml.py`).
The catalogue entry's `options:` say how:

    type_name         the feature type (`prefix:name`); required
    page_size         features a page (`count`); a page that keeps failing is retried at half the size. A first page
                      answered with a 500 is tried twice more, the last time at half the size, and no further
    sort_by           a property that orders pages (`sortBy`), so `startIndex` paging is stable; the service's own
                      feature id order when absent
    cql_filter        a CQL filter, for a layer that mixes jurisdictions or kinds of feature
    output_format     the service's own name for GeoJSON, or for GML where it serves no GeoJSON: a name holding `gml`
                      is read as GML. Unset: the JSON name its capabilities list for `GetFeature`
    is_paged          false for a service that ignores `startIndex` and gives every feature in one answer

Behaviour:

- the change marker: `resultType=hits` gives `numberMatched`; the fingerprint is that count, which is weak (a count
  can stay equal while rows change), so a weekly source is fetched once a week regardless (PIPELINE 4.2). A service
  that answers without `numberMatched` states no count: there is no marker, and the paging ends at an empty page.
- the pages: `startIndex` paging in order, every body exactly as served. The geometry is asked for in the
  catalogue's `crs`. A service that answers an `ExceptionReport` with status 200 is a failed page, never data. A
  GeoJSON collection with no `features` list is an empty one and ends the paging; if `numberMatched` says features
  are still owed, it is a changed shape. MapServer answers a page past the last feature with no body at all: that is
  the end after a page that held fewer features than the first, and anywhere else a failed page. A page with the
  features of the one before is a changed shape: the service ignores `startIndex`, and would be asked for ever. Its
  entry says `is_paged: false`; the one answer is refused when it holds as many features as were asked for and no total.
- The output format, when the entry names none, is asked of `GetCapabilities` once a fetch, before the first page it
  asks for: `application/json` if listed, else another GeoJSON or JSON name. With none listed, or an answer that is no
  capabilities document, `application/json` is asked for. `parse()` asks nothing.
- `parse()`: one table, `data`. Every property is a column under its own name; a feature's id (not a property) is
  `feature_id`, which the service guarantees unique; where a service gives its features none, it is null, the rows
  stay in the order served and the table has no row key. Column types come from the values served, since an
  app-schema service gives `DescribeFeatureType` no field list: all integers is `int64`, integers and decimals is
  `float64`, booleans `bool`, text (dates included, as served) `string`, an object or list its JSON text, and a
  column that is null throughout `string`. Two kinds of value in one column is a changed shape. Geometry is the one
  column `geometry_wkb`, as published (no repair, no reprojection). Rows are sorted by `feature_id`. A GML page's
  values are all text, as served (`gml.py`).
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import contextlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast

import pyarrow as pa

from minetl.connectors.capabilities import constraints
from minetl.connectors.drive import json_answer
from minetl.connectors.gml import GML_MEDIA, gml_page, gml_table, local_name, matched
from minetl.connectors.kind import Ask, Body, Fetched, Get, LayerList, Paged, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import (
    DATA,
    GEOJSON,
    JSON,
    WGS84,
    ConnectorContext,
    ConnectorSpec,
    HalvingOptions,
    Probe,
    own_name,
    require_crs,
)
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, TransientError, UpstreamError
from minetl.core.spatial import geojson_wkb

FEATURE_ID = "feature_id"
GEOMETRY_WKB = "geometry_wkb"
# How GeoServer names the features of a layer that has no key: a number made up for the answer.
_MADE_UP = re.compile(r"\.fid-+[0-9a-f]+_[0-9a-f]+_-?[0-9a-f]+$")
_MATCHED = re.compile(rb'numberMatched="(\d+)"')


class WfsOptions(HalvingOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    type_name: str
    """The feature type (`prefix:name`)."""
    page_size: int = 2000
    """Features a page (`count`); a page that keeps failing is retried at half the size."""
    sort_by: str | None = None
    """A property that orders pages (`sortBy`); unset: the service's own feature id order."""
    cql_filter: str | None = None
    """A CQL filter, for a layer that mixes jurisdictions or kinds of feature."""
    output_format: str | None = None
    """The service's own name for GeoJSON or GML; unset: the JSON name its capabilities list."""
    is_paged: bool = True
    """False: the service ignores `startIndex` and gives every feature in one answer, so it is asked once."""


def get_feature_formats(root: ET.Element) -> list[str]:
    """The output formats `GetFeature` offers, as the capabilities list them for every type."""
    for operation in root.iter():
        if local_name(operation.tag) == "Operation" and operation.get("name") == "GetFeature":
            for parameter in operation:
                if local_name(parameter.tag) == "Parameter" and parameter.get("name") == "outputFormat":
                    return [(e.text or "").strip() for e in parameter.iter() if local_name(e.tag) == "Value"]
    return []


def geojson_format(offered: list[str]) -> str | None:
    """The service's own name for GeoJSON; None when it lists no JSON format."""
    for want in (JSON, GEOJSON):
        if want in offered:
            return want
    for part in ("geojson", "json"):
        if found := next((f for f in offered if part in f.lower()), None):
            return found
    return None


def feature_collection(body: bytes, what: str, *, requires_features: bool = False) -> dict[str, Any]:
    """The page `what` as a GeoJSON feature collection. An exception report or any other body is refused; one the
    server stopped sending is transient."""
    if body.lstrip()[:1] != b"{":
        raise ChangedShapeError(f"{what} is not JSON: {body[:200]!r}")
    page = cast("dict[str, Any]", json_answer(body, f"{what} is cut short"))
    features = page.get("features")
    held = isinstance(features, list) or (features is None and not requires_features)
    if page.get("type") != "FeatureCollection" or not held:
        raise ChangedShapeError(f"{what} is not a GeoJSON FeatureCollection")
    return page


def typed_array(name: str, values: list[Any], dtype: pa.DataType) -> pa.Array:
    """A column of the publisher's values as `dtype`; values that do not fit it are a changed shape."""
    try:
        return pa.array(values, type=dtype)
    except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
        raise ChangedShapeError(f"column {name!r} does not fit {dtype}: {exc}") from None


@dataclass(frozen=True)
class _At:
    start: int
    total: int | None = None  # the last `numberMatched` a page gave
    last_try: bool = False
    first: int = 0  # the features the first page held
    is_after_short: bool = False  # the page before held fewer than the first
    before: str = ""  # the digest of the features of the page before


@connector("wfs")
class WfsConnector(Paged):
    """One feature type, paged by `startIndex`."""

    traits = Traits(
        storage=(Storage.KEEP, Storage.NEVER),
        points_at=PointsAt.SERVER,
        lists_layers=LayerList.FEATURE_TYPES,
        layer_in_query=("typenames", "typename"),
        address=r"(?i)service=wfs|/(wfs|ows)/?(?=$|\?)|WFSServer|WFService",
        answers=lambda answer: b"wfs_capabilities" in answer.head,
        part_option="type_name",
    )
    Options = WfsOptions
    at_types = (_At,)
    options: WfsOptions

    def __init__(
        self,
        spec: ConnectorSpec,
        options: WfsOptions,
        context: ConnectorContext,
        *,
        log: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(spec, options, context, log=log)
        self._gml = "gml" in (options.output_format or "").lower()

    # -- requests ---------------------------------------------------------------------------------------------------

    def _params(self, result_type: str | None = None) -> dict[str, str | int]:
        """A `GetFeature` request, but for a page's output format, start and size."""
        o = self.options
        params: dict[str, str | int] = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": o.type_name,
        }
        if result_type is not None:
            params["resultType"] = result_type
        else:
            if self.spec.crs:
                params["srsName"] = self.spec.crs
            if o.sort_by:
                params["sortBy"] = o.sort_by
        if o.cql_filter:
            params["cql_filter"] = o.cql_filter
        return params

    def _capabilities(self) -> Ask:
        return Ask(self.spec.url, {"service": "WFS", "version": "2.0.0", "request": "GetCapabilities"}, hold=True)

    def _output_format(self, get: Get) -> str:
        if self.options.output_format is not None:
            return self.options.output_format
        offered: list[str] = []
        with contextlib.suppress(UpstreamError, ET.ParseError):  # no capabilities; a refusal or outage is raised
            offered = get_feature_formats(ET.fromstring(get(self._capabilities()).body))
        return geojson_format(offered) or JSON

    def total(self, get: Get) -> int | None:
        body = get(Ask(self.spec.url, self._params("hits"), hold=True)).body
        if found := _MATCHED.search(body[:4096]):
            return int(found.group(1))
        gml_page(body)  # an exception report or any other body is refused
        return None

    def records(self, body: Body) -> int | None:
        page = body.read()
        return self._read(page)[0] or 0 if page.strip() else 0

    def mark(self, get: Get) -> Mapping[str, Probe]:
        count = self.total(get)
        if count is None:  # the source has only its cadence
            return {}
        return {DATA: Probe(fingerprint=f"type={self.options.type_name};count={count}", strong=False)}

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        """Of the capabilities, which are asked for only when the entry names no output format."""
        return () if page else constraints(get, self._capabilities())

    def units(self, get: Get) -> Iterable[Unit]:
        size = self.options.page_size
        ask = Ask(self.spec.url, {**self._params(), "startIndex": 0, "count": size}, retries=1)
        media = GML_MEDIA if self._gml else JSON
        yield Unit(DATA, f"start-{0:09d}", ask, media, cached=True, at=_At(0))

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        params = unit.ask.params or {}
        if "outputFormat" not in params:  # asked for before the first request, then carried from page to page
            asked = {**params, "outputFormat": self._output_format(get)}
            unit = replace(unit, ask=replace(unit.ask, params=asked))
        return super().fetch(unit, get)

    def smaller(self, unit: Unit, error: Exception) -> Unit | None:
        """Half the size. A 500 on the first page says the service will not answer this request, not that the page is
        too big, so it gets one smaller size and no more."""
        at = cast("_At", unit.at)
        other = None if at.last_try else self.halved(unit, "count")
        if other is None:
            return None
        last_try = at.start == 0 and cast("TransientError", error).status == 500
        size = (other.ask.params or {})["count"]
        self._log(f"  page at {at.start} failed ({error}); trying {size} features a page")
        ask = replace(other.ask, retries=0 if last_try else 2)
        return replace(other, ask=ask, at=replace(at, last_try=last_try))

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        at, params = cast("_At", unit.at), dict(unit.ask.params or {})
        if not body.strip() and at.is_after_short and (at.total is None or at.start >= at.total):
            return None
        returned, said, digest = self._read(body)
        total = at.total if said is None else said
        if not self.options.is_paged:
            self._require_whole(returned or 0, total, int(params["count"]))
            return None
        if returned and digest == at.before:
            raise ChangedShapeError("the service ignores `startIndex`: a page repeats the one before (see `is_paged`)")
        if returned is None:  # no `features` list: the end, unless features are still owed
            if total is not None and at.start < total:
                raise ChangedShapeError(f"a WFS page has no features with {total - at.start} of {total} still owed")
            returned = 0
        start = at.start + returned
        if not returned or (total is not None and start >= total):
            return None
        ask = replace(unit.ask, params=params | {"startIndex": start}, retries=2)
        first = at.first or returned
        following = replace(
            at, start=start, total=total, last_try=False, first=first, is_after_short=returned < first, before=digest
        )
        return replace(unit, key=f"start-{start:09d}", ask=ask, at=following)

    def _require_whole(self, returned: int, total: int | None, asked: int) -> None:
        """The one answer of a service that does not page holds every feature."""
        if total is not None and returned < total:
            raise ChangedShapeError(f"the one answer lacks {total - returned} of {total} features")
        if total is None and returned == asked:
            raise ChangedShapeError(
                f"the one answer holds the {asked} features asked for: some may be missing (`page_size`)"
            )

    def _read(self, body: bytes) -> tuple[int | None, int | None, str]:
        """The features a page holds (None: it has no `features` list), the number matched, if it says, and a digest
        of its features alone, since the rest may name the time. A body that is no page is refused."""
        if self._gml:
            root, elements = gml_page(body)
            return len(elements), matched(root), sha256_hex(b"".join(ET.tostring(e) for e in elements))
        page = feature_collection(body, "a WFS page")
        total = page.get("numberMatched")
        features = cast("list[object] | None", page.get("features"))
        digest = sha256_hex(json.dumps(features, sort_keys=True).encode())
        return None if features is None else len(features), total if isinstance(total, int) else None, digest

    # -- parsing ----------------------------------------------------------------------------------------------------

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        if parsed is None:
            return FEATURE_ID
        first = next((v for v in parsed[parsed.column_names[0]].to_pylist() if v), "")
        if _MADE_UP.search(first):
            return None
        column = parsed.column_names[0]  # ours, as `parse` named it; null throughout when a GML service gives no id
        return None if parsed.num_rows and parsed[column].null_count == parsed.num_rows else column

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        """As the first page that states one has it: a page of features without geometry may not. GeoJSON of which no
        page does is in WGS 84, as the format has it. `parse` compares what GML states."""
        if self._gml:
            return self.spec.crs
        stated = next((s for b in bodies if (s := _stated_crs(b.read()))), WGS84)
        require_crs(stated, self.spec.crs or stated, "the WFS answer")
        return self.spec.crs or stated

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        pages = (page for b in bodies if (page := b.read()).strip())  # an empty one ended the paging
        if self._gml:
            return {DATA: gml_table(pages, self.spec.crs)}
        features: list[dict[str, Any]] = []
        for page in pages:
            features.extend(cast("list[dict[str, Any]]", feature_collection(page, "a WFS page").get("features") or []))
        return {DATA: build_table(features)}


def _stated_crs(page: bytes) -> str | None:
    if not page.strip():
        return None
    said = cast("dict[str, Any]", feature_collection(page, "a WFS page").get("crs") or {})
    return cast("dict[str, Any]", said.get("properties") or {}).get("name")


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

    A WFS id is a string, on every feature or (`feature_id` null, the order as served) on none (`require_id`). Other
    GeoJSON promises neither: a numeric id is written as text, and a feature with no id follows the others in the order
    served. Nothing is numbered.
    """
    ids: list[str | None] = []
    for f in features:
        fid = f.get("id")
        if not require_id and isinstance(fid, int | float) and not isinstance(fid, bool):
            fid = str(fid)
        if fid is not None and not isinstance(fid, str):
            raise ChangedShapeError("a WFS feature id is not a string" if require_id else "a feature id is not a value")
        ids.append(fid)
    served = [i for i in ids if i is not None]
    if require_id and served and len(served) != len(ids):
        raise ChangedShapeError("some WFS features have an id and some have none")
    if unique_ids and len(set(served)) != len(served):
        raise ChangedShapeError("a WFS feature id is served twice")
    order = sorted(range(len(features)), key=lambda i: (ids[i] is None, ids[i] or ""))
    names: list[str] = []
    for f in features:
        for name in cast("dict[str, Any]", f.get("properties") or {}):
            if name not in names:
                names.append(name)
    arrays: list[pa.Array] = [pa.array([ids[i] for i in order], type=pa.string())]
    fields: list[pa.Field[Any]] = [added(own_name(FEATURE_ID, names), pa.string())]
    for name in names:
        values = [cast("dict[str, Any]", features[i].get("properties") or {}).get(name) for i in order]
        kind = _kind(values)
        if kind == "json":
            values = [None if v is None else json.dumps(v, sort_keys=True, separators=(",", ":")) for v in values]
        elif kind == "text":
            values = [None if v is None else str(v) for v in values]
        dtype = {"bool": pa.bool_(), "int": pa.int64(), "float": pa.float64()}.get(kind, pa.string())
        arrays.append(typed_array(name, values, dtype))
        fields.append(pa.field(name, dtype))
    geometries = [features[i].get("geometry") for i in order]
    if any(g is not None for g in geometries):
        arrays.append(pa.array([_wkb(g) for g in geometries], type=pa.binary()))
        fields.append(added(own_name(GEOMETRY_WKB, names), pa.binary()))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


def _wkb(geometry: object) -> bytes | None:
    if not isinstance(geometry, dict):
        return None
    try:
        return geojson_wkb(cast("dict[str, Any]", geometry))
    except (ValueError, KeyError, TypeError) as exc:
        raise ChangedShapeError(f"a WFS geometry cannot be read: {exc}") from None
