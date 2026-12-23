"""The `arcgis` connector kind: ArcGIS REST feature layers read by paged `/query` calls (PIPELINE 3.2).

One kind for every ArcGIS server and every shape of one. The catalogue entry's `options:` say how:

    page_size, min_page_size, order_by   paging; a failing page is halved, a refused default order is replaced
    layers: ["65", "70"]                 several layers of one service are one source, a table each (`url` is the
                                         service; without `layers`, `url` is the layer and the table is `data`)
    gappy: true                          the server cannot return geometry for some rows (error 400 on the query):
                                         attributes are read first by object id, then geometry over windows of
                                         `geometry_window` object ids; a failing window is probed at five single
                                         rows and, if all fail, taken as failing whole, else bisected. A row the
                                         server will not give geometry for stays without one, never given a position
    max_allowable_offset: 0.0001         generalise geometry on the server (`maxAllowableOffset`, in the output
                                         units: degrees for EPSG:4326), for national layers too big at full detail
    envelopes: [[lon0, lat0, lon1, lat1]]  only features touching a box (a study area), read by object id in
                                         chunks, so a feature in two boxes is fetched once and the count is exact
    staged: {product, pins}              the layers are read from pinned copies in the staging store, not the
                                         server (the access ladder's last rung, D83): see `arcgis_staged.py`

Behaviour of a live layer:

- the change marker: the layer's metadata by a conditional request (`If-None-Match` with the last `ETag`, so an
  unchanged layer costs no body where the server honours it), plus `returnCountOnly`. The fingerprint is a digest of the
  field list and edit date with the count, and is strong only when the layer reports `editingInfo.lastEditDate`.
  (MINOCC's server sends a different `ETag` on each request, so the etag is a request saver, never the fingerprint.)
- the pages: `orderByFields` the object id (unique and stable, unlike a publisher's own number), `resultOffset`
  paging, in the order of the offset. The bodies are yielded exactly as served. A layer whose metadata says
  `supportsPagination: false` is read by object id in chunks instead, and a chunk short of a row is an error.
- Resumable: every page received is put in the `PageCache`; a rerun reads those first.
- A sample (`max_pages`) caps the pages and the geometry windows of each layer.
- `parse()` builds the typed tables (`arcgis_table.py`); geometry is the one column `geometry_wkb`.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, ClassVar, cast

import pyarrow as pa

from minetl.connectors.arcgis_layer import JSON, ArcgisQueryError, LayerInfo, arcgis_json
from minetl.connectors.arcgis_staged import StagedLayer, StagedOptions
from minetl.connectors.arcgis_table import build_table, left_out
from minetl.connectors.kind import AUX, Ask, Body, Fetched, Get, Paged, PointsAt, Traits, Unit, beside
from minetl.connectors.ports import (
    ConnectorContext,
    ConnectorSpec,
    FilteredOptions,
    HalvingOptions,
    OrderedOptions,
    Probe,
)
from minetl.connectors.registry import connector
from minetl.contracts.states import Named, Part
from minetl.contracts.types import Storage
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import Validators

DATA = "data"
ID_CHUNK = 100  # object ids a request names when a study area is read (200 seven-digit ids made a URL a host refused)


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class ArcgisOptions(HalvingOptions, FilteredOptions, OrderedOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    page_size: int = 2000
    """Rows a page (`resultRecordCount`); a page that keeps failing is retried at half the size."""
    gappy: bool = False
    """The server cannot give geometry for some rows: attributes are read first, then geometry over windows."""
    geometry_window: int = 2000
    """Object ids a geometry window of a gappy layer spans."""
    layers: tuple[str, ...] = ()
    """Several layers of one service, a table each; `url` is then the service."""
    staged: StagedOptions | None = None
    """The layers are read from pinned copies in the staging store, not the server."""
    envelopes: tuple[tuple[float, float, float, float], ...] = ()
    """Lon/lat boxes: only features that touch one."""
    max_allowable_offset: float | None = None
    """`maxAllowableOffset` (output units), which generalises geometry on the server."""


class _Mode(Named):
    """How a layer's units are asked for."""

    OFFSET = "offset"  # `resultOffset` paging
    KEYSET = "keyset"  # a gappy layer's attributes, by the ids after the last one received
    IDS = "ids"  # chunks of object ids
    WINDOW = "window"  # a gappy layer's geometry over a window of object ids
    STAGED = "staged"  # pinned copies, no requests


@dataclass(frozen=True)
class _At:
    mode: _Mode
    url: str = ""
    oid: str = ""  # the object id field
    start: int = 0  # the offset, the last id, or the place of a chunk in `ids`
    ids: tuple[int, ...] = ()
    size: int = 0  # ids a chunk holds
    whole: bool = False  # a layer that cannot page: every row of a chunk, or an error
    todo: tuple[tuple[int, int], ...] = ()  # windows still to cover, as slices of `ids`
    probes: tuple[int, ...] = ()  # the single rows still to try in the first window of `todo`


@connector("arcgis")
class ArcgisConnector(Paged):
    """One or more layers of an ArcGIS service, live or staged."""

    traits = Traits(
        storage=(Storage.KEEP, Storage.NEVER),
        points_at=PointsAt.SERVER,
        layer_in_path=r"/(?:MapServer|FeatureServer)/(?P<layer>\d+)$",
        layers_option="layers",
        layer_path="/{}",
        reads_study_area=True,
    )
    Options = ArcgisOptions
    options: ArcgisOptions
    retries_on: ClassVar[tuple[type[Exception], ...]] = (TransientError, ArcgisQueryError)

    def __init__(
        self,
        spec: ConnectorSpec,
        options: ArcgisOptions,
        context: ConnectorContext,
        *,
        log: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(spec, options, context)
        self._log = log or _stderr

    # -- the layers -------------------------------------------------------------------------------------------------

    def _names(self) -> tuple[str, ...]:
        return self.options.layers or (DATA,)

    def _url(self, name: str) -> str:
        url = f"{self.spec.url.rstrip('/')}/{name}" if self.options.layers else self.spec.url
        return url.rstrip("/")

    def _staged(self, name: str) -> StagedLayer | None:
        if self.options.staged is None:
            return None
        return StagedLayer(self.context.staging, self.options.staged, name)

    def _metadata(self, name: str, validators: Validators | None = None) -> Ask:
        return Ask(self._url(name), {"f": "json"}, validators=validators, hold=True)

    def _layer(self, name: str, get: Get) -> LayerInfo:
        """The layer's metadata, asked once."""
        reply = get(self._metadata(name))
        return LayerInfo.parse(reply.body, reply.headers.get("etag"))

    def _known(self, what: str, name: str) -> str | None:
        return cast("Mapping[str, str | None]", self.context.known.get(what) or {}).get(name)

    def _where(self) -> str:
        return self.options.where or "1=1"  # a layer that mixes kinds of feature has a filter

    # -- marker and counts ------------------------------------------------------------------------------------------

    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {name: self._mark_layer(name, get) for name in self._names()}

    def _mark_layer(self, name: str, get: Get) -> Probe:
        """Cheap: the metadata by a conditional request (a 304 costs no body) and the row count."""
        if staged := self._staged(name):
            return staged.probe()
        etag = self._known("etags", name)
        digest, edit = self._known("digests", name), None
        reply = get(self._metadata(name, Validators(etag=etag) if etag else None), fresh=True)
        if reply.status != 304:
            layer = LayerInfo.parse(reply.body, reply.headers.get("etag"))
            digest, edit = layer.digest, layer.last_edit_ms
        modified = None if edit is None else datetime.fromtimestamp(edit / 1000, tz=UTC)
        count = self._count(name, get)
        # Not the etag: this server gives a different one on every request, so it says nothing about the data.
        return Probe(fingerprint=f"layer={digest};count={count}", modified_at=modified, strong=edit is not None)

    def _count(self, name: str, get: Get) -> int | None:
        if self.options.staged is not None:
            return None  # a staged file does not report a count of its own to check the rows against
        if self.options.envelopes:
            return len(self._object_ids(name, get))
        params: dict[str, str | int] = {"where": self._where(), "returnCountOnly": "true", "f": "json"}
        value = arcgis_json(get(Ask(f"{self._url(name)}/query", params, hold=True)).body).get("count")
        if not isinstance(value, int):
            raise ChangedShapeError("returnCountOnly gave no integer `count`")
        return value

    def total(self, get: Get) -> int | None:
        counts = [self._count(name, get) for name in self._names()]
        return None if any(c is None for c in counts) else sum(cast("list[int]", counts))

    def _object_ids(self, name: str, get: Get) -> tuple[int, ...]:
        """Every object id the source reads, sorted: one request, or one for each envelope of a study area."""
        found: set[int] = set()
        for envelope in self.options.envelopes or (None,):
            params: dict[str, str | int] = {"where": self._where(), "returnIdsOnly": "true", "f": "json"}
            if envelope is not None:
                params |= {
                    "geometry": ",".join(f"{v:.6f}" for v in envelope),
                    "geometryType": "esriGeometryEnvelope",
                    "inSR": 4326,
                    "spatialRel": "esriSpatialRelIntersects",
                }
            ids = arcgis_json(get(Ask(f"{self._url(name)}/query", params, hold=True)).body).get("objectIds")
            if ids is not None and not (
                isinstance(ids, list) and all(isinstance(i, int) for i in cast("list[object]", ids))
            ):
                raise ChangedShapeError("returnIdsOnly gave no list of integer `objectIds`")
            found |= set(cast("list[int]", ids or []))
        return tuple(sorted(found))

    # -- units ------------------------------------------------------------------------------------------------------

    def units(self, get: Get) -> Iterable[Unit]:
        """Layer by layer: every row with its attributes (and its geometry, unless the layer is gappy, whose geometry
        follows as windows of object ids)."""
        for name in self._names():
            if self.options.staged is not None:
                yield Unit(name, f"{name}-staged", Ask(""), JSON, at=_At(_Mode.STAGED))
                continue
            url = self._url(name)
            if self.options.envelopes:
                yield from self._id_units(name, url, self._object_ids(name, get), self._layer(name, get))
            else:
                layer = self._layer(name, get)
                if self.options.gappy:
                    yield self._keyset(name, url, layer.object_id_field, -1, self.options.page_size)
                elif layer.paginates:
                    order = self.options.order_by or "objectid"
                    yield self._offset(name, url, layer.object_id_field, 0, order, self.options.page_size)
                else:
                    yield from self._id_units(name, url, self._object_ids(name, get), layer)
            if self.options.gappy:
                ids = self._object_ids(name, get)
                oid = self._layer(name, get).object_id_field if ids else ""
                step = self.options.geometry_window
                for start in range(0, len(ids), step):
                    at = _At(_Mode.WINDOW, url, oid, ids=ids, todo=((start, min(start + step, len(ids))),))
                    yield self._window(name, at)

    def _page(self, name: str, key: str, at: _At, params: dict[str, str | int]) -> Unit:
        return Unit(
            name, f"{name}-{key}", Ask(f"{at.url}/query", params, retries=2), JSON, cached=True, at=at
        )  # fmt: skip

    def _offset(self, name: str, url: str, oid: str, offset: int, order: str, size: int) -> Unit:
        params = self._query(self._where(), order=order, offset=offset) | {"resultRecordCount": size}
        return self._page(name, f"offset-{offset:09d}", _At(_Mode.OFFSET, url, oid, offset), params)

    def _keyset(self, name: str, url: str, oid: str, last: int, size: int) -> Unit:
        """Attributes only, by object id: each page asks for the ids after the last one received."""
        params = self._query(f"{oid}>{last}", order=oid, geometry=False) | {"resultRecordCount": size}
        return self._page(name, f"after-{last:09d}", _At(_Mode.KEYSET, url, oid, last), params)

    def _id_units(self, name: str, url: str, ids: tuple[int, ...], layer: LayerInfo) -> Iterable[Unit]:
        """A study area, or a layer that cannot page, is read by object id in chunks, so a feature in two boxes is
        fetched once."""
        size = ID_CHUNK if layer.paginates else min(ID_CHUNK, layer.max_record_count or ID_CHUNK)
        if ids:
            at = _At(_Mode.IDS, url, layer.object_id_field, ids=ids, size=size, whole=not layer.paginates)
            yield self._chunk(name, at, self.options.page_size)

    def _chunk(self, name: str, at: _At, size: int) -> Unit:
        params = self._query("1=1", order=at.oid)
        del params["where"]
        params["objectIds"] = ",".join(str(i) for i in at.ids[at.start : at.start + at.size])
        if not at.whole:
            params["resultRecordCount"] = size
        return self._page(name, f"ids-{at.start:09d}", at, params)

    def _window(self, name: str, at: _At) -> Unit:
        """The next request of a gappy layer's geometry: the first window still to cover, or one of its probes."""
        if at.probes:
            lo = hi = at.probes[0]
        else:
            start, end = at.todo[0]
            lo, hi = at.ids[start], at.ids[end - 1]
        params = self._query(f"{at.oid}>={lo} AND {at.oid}<={hi}", out_fields=at.oid)
        unit = self._page(name, f"geometry-{lo:09d}-{hi:09d}", at, params)
        return replace(unit, part=Part.GEOMETRY)

    # -- fetching ---------------------------------------------------------------------------------------------------

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        at = cast("_At", unit.at)
        if at.mode is _Mode.STAGED:
            staged = cast("StagedLayer", self._staged(unit.table))
            return Fetched(staged.pages())
        if at.mode is _Mode.WINDOW:
            return self.answered(unit, get(unit.ask).body)
        if at.whole:  # no `resultRecordCount`, and no row may be missing
            body = get(unit.ask).body
            got = {cast("dict[str, Any]", f.get("attributes") or {}).get(at.oid) for f in self._features(body)}
            if missing := set(at.ids[at.start : at.start + at.size]) - got:
                count = len(at.ids[at.start : at.start + at.size])
                raise ChangedShapeError(f"a query by object id gave {len(missing)} of {count} rows too few")
            return self.answered(unit, body)
        return super().fetch(unit, get)

    def smaller(self, unit: Unit, error: Exception) -> Unit | None:
        """Half the page size after a transient failure; after a refused default order, the object id's own."""
        at, params = cast("_At", unit.at), dict(unit.ask.params or {})
        if isinstance(error, ArcgisQueryError):
            # A layer whose object id has another name refuses the default order. Only the default is replaced.
            refused = at.mode is _Mode.OFFSET and error.code == 400 and self.options.order_by is None
            if not refused or params["orderByFields"] == at.oid:
                return None
            return replace(unit, ask=replace(unit.ask, params=params | {"orderByFields": at.oid}))
        if "resultRecordCount" not in params or int(params["resultRecordCount"]) // 2 < self.options.min_page_size:
            return None
        size = int(params["resultRecordCount"]) // 2
        self._log(f"  page {params.get('where')} failed ({error}); trying {size} rows a page")
        return replace(unit, ask=replace(unit.ask, params=params | {"resultRecordCount": size}))

    def answered(self, unit: Unit, body: bytes) -> Fetched:
        if cast("_At", unit.at).mode is not _Mode.WINDOW:
            return super().answered(unit, body)
        return self._covered(unit, body)

    def _covered(self, unit: Unit, body: bytes) -> Fetched:
        """A window the server gave is a page. One it fails is probed at five single rows and, if all fail, taken as
        failing whole, else bisected. A row the server will not give geometry for stays without one."""
        at = cast("_At", unit.at)
        try:
            arcgis_json(body)
            given = True
        except ArcgisQueryError as exc:
            if exc.code != 400:
                raise
            given = False
        (start, end), rest = at.todo[0], at.todo[1:]
        n = end - start
        pages: tuple[bytes, ...] = ()
        if not at.probes:
            if given:
                pages = (body,)
            elif n > 1:
                ids = at.ids
                spread = (start, start + n // 4, start + n // 2, start + 3 * n // 4, end - 1)
                probes = sorted({ids[i] for i in spread})
                return Fetched(next=self._window(unit.table, replace(at, probes=tuple(probes))), answer=body)
        elif given:  # not the whole window: each half on its own
            mid = start + n // 2
            rest = ((start, mid), (mid, end), *rest)
        elif len(at.probes) > 1:
            return Fetched(next=self._window(unit.table, replace(at, probes=at.probes[1:])), answer=body)
        following = self._window(unit.table, replace(at, todo=rest, probes=())) if rest else None
        return Fetched(pages, following, body)

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        at, params = cast("_At", unit.at), dict(unit.ask.params or {})
        size = int(params.get("resultRecordCount", self.options.page_size))
        features = self._features(body)
        more = arcgis_json(body).get("exceededTransferLimit")
        if at.mode is _Mode.IDS:
            following = at.start + at.size
            return self._chunk(unit.table, replace(at, start=following), size) if following < len(at.ids) else None
        if not features:
            return None
        if at.mode is _Mode.OFFSET:
            if not more:
                return None
            order = str(params["orderByFields"])
            return self._offset(unit.table, at.url, at.oid, at.start + len(features), order, size)
        last_id = cast("dict[str, Any]", features[-1]["attributes"]).get(at.oid)
        if not isinstance(last_id, int):
            raise ChangedShapeError(f"a feature has no integer {at.oid}")
        if len(features) < size and not more:
            return None
        return self._keyset(unit.table, at.url, at.oid, last_id, size)

    # -- requests ---------------------------------------------------------------------------------------------------

    @staticmethod
    def _features(body: bytes) -> list[Any]:
        features = arcgis_json(body).get("features")
        if not isinstance(features, list):
            raise ChangedShapeError("a query page has no `features` list")
        return cast("list[Any]", features)

    def _query(
        self,
        where: str,
        *,
        order: str | None = None,
        offset: int | None = None,
        geometry: bool = True,
        out_fields: str = "*",
    ) -> dict[str, str | int]:
        """Query parameters; a page adds its `resultRecordCount`."""
        params: dict[str, str | int] = {
            "where": where,
            "outFields": out_fields,
            "returnGeometry": "true" if geometry else "false",
            "f": "json",
        }
        if order is not None:
            params["orderByFields"] = order
        if offset is not None:
            params["resultOffset"] = offset
        out_sr = _epsg(self.spec.crs)
        if out_sr is not None:
            params["outSR"] = out_sr
        if geometry and self.options.max_allowable_offset is not None:
            params["maxAllowableOffset"] = str(self.options.max_allowable_offset)
        return params

    # -- parsing ----------------------------------------------------------------------------------------------------

    def aux(self) -> Iterable[Ask]:
        if self.options.staged is not None:
            return ()
        return tuple(self._metadata(name) for name in self._names())

    def _stored_layer(self, name: str, bodies: Sequence[Body]) -> LayerInfo:
        if staged := self._staged(name):
            return staged.layer()
        return LayerInfo.parse(beside(bodies, self._metadata(name)), None)

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows: dict[str, list[bytes]] = {name: [] for name in self._names()}
        geometry: dict[str, list[bytes]] = {name: [] for name in self._names()}
        metadata: list[Body] = []
        for body in bodies:
            if body.part == AUX:
                metadata.append(body)
                continue
            data = body.data if isinstance(body.data, bytes) else body.data.read_bytes()
            (geometry if body.part == Part.GEOMETRY else rows)[body.table].append(data)
        return {
            name: build_table(self._stored_layer(name, metadata), rows[name], geometry[name]) for name in self._names()
        }

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        return self._stored_layer(table, bodies).object_id_field

    def left_out_of(self, bodies: Sequence[Body]) -> Mapping[str, tuple[str, ...]]:
        """Table -> the fields it will not have (a raster, say); layers with none are not named."""
        fields = {name: left_out(self._stored_layer(name, bodies)) for name in self._names()}
        return {name: found for name, found in fields.items() if found}

    def remember(self, get: Get) -> Mapping[str, Any]:
        etags: dict[str, str | None] = {}
        digests: dict[str, str | None] = {}
        for name in self._names():
            if self.options.staged is not None:
                etags[name], digests[name] = None, self.options.staged.pins[name].layer[:16]
            elif held := get.held(self._metadata(name)):
                etags[name] = held.reply.headers.get("etag")
                digests[name] = LayerInfo.parse(held.reply.body, etags[name]).digest
            else:  # a 304 said nothing changed
                etags[name], digests[name] = self._known("etags", name), self._known("digests", name)
        return {"etags": etags, "digests": digests}


def _epsg(crs: str | None) -> int | None:
    if crs is None or not crs.startswith("EPSG:") or not crs[5:].isdigit():
        return None
    return int(crs[5:])
