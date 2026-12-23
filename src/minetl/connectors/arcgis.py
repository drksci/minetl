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

- `probe()`: the layer's metadata by a conditional request (`If-None-Match` with the last `ETag`, so an unchanged
  layer costs no body where the server honours it), plus `returnCountOnly`. The fingerprint is a digest of the
  field list and edit date with the count, and is strong only when the layer reports `editingInfo.lastEditDate`.
  (MINOCC's server sends a different `ETag` on each request, so the etag is a request saver, never the fingerprint.)
- `pages()`: `orderByFields` the object id (unique and stable, unlike a publisher's own number), `resultOffset`
  paging, in the order of the offset. The bodies are yielded exactly as served. A layer whose metadata says
  `supportsPagination: false` is read by object id in chunks instead, and a chunk short of a row is an error.
- Resumable: every page received is put in the `PageCache`; a rerun reads those first.
- `decode()` builds the typed tables (`arcgis_table.py`); geometry is the one column `geometry_wkb`.
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, cast

import pyarrow as pa

from minetl.connectors.arcgis_layer import JSON, ArcgisQueryError, LayerInfo, arcgis_json
from minetl.connectors.arcgis_staged import StagedLayer, StagedOptions
from minetl.connectors.arcgis_table import build_table, left_out
from minetl.connectors.ports import (
    ConnectorContext,
    ConnectorSpec,
    FilteredOptions,
    HalvingOptions,
    OrderedOptions,
    Page,
    PageCache,
    Probe,
)
from minetl.connectors.kind import PointsAt, Traits
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, Validators

DATA = "data"
ID_CHUNK = 100  # object ids a request names when a study area is read (200 seven-digit ids made a URL a host refused)


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class ArcgisOptions(HalvingOptions, FilteredOptions, OrderedOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    page_size: int = 2000
    gappy: bool = False
    geometry_window: int = 2000
    layers: tuple[str, ...] = ()
    staged: StagedOptions | None = None
    envelopes: tuple[tuple[float, float, float, float], ...] = ()  # lon/lat boxes: only features that touch one
    max_allowable_offset: float | None = None  # `maxAllowableOffset` (output units) generalises geometry server-side


class LiveLayer:
    """One layer on a server."""

    def __init__(
        self,
        url: str,
        options: ArcgisOptions,
        out_sr: int | None,
        http: HttpClient,
        *,
        known_etag: str | None,
        known_digest: str | None,
        log: Callable[[str], None],
    ) -> None:
        self._url = url.rstrip("/")
        self._options = options
        self._out_sr = out_sr
        self._http = http
        self.cache: PageCache | None = None
        self._known_etag = known_etag
        self._known_digest = known_digest
        self._log = log
        self._layer: LayerInfo | None = None
        self._count: int | None = None
        self._ids: list[int] | None = None
        self._size = options.page_size
        self._where = options.where or "1=1"  # a layer that mixes kinds of feature has a filter
        self._order = options.order_by or "objectid"

    @property
    def digest(self) -> str | None:
        return self._layer.digest if self._layer else self._known_digest

    @property
    def etag(self) -> str | None:
        """The layer's etag as last seen: from the response, or the one given when a 304 said nothing changed."""
        return self._layer.etag if self._layer else self._known_etag

    # -- metadata ---------------------------------------------------------------------------------------------------

    @property
    def left_out(self) -> tuple[str, ...]:
        """The fields the table will not have, from the metadata already read; it is never fetched for this."""
        return left_out(self._layer) if self._layer else ()

    def layer(self) -> LayerInfo:
        """The layer's metadata, fetched once."""
        if self._layer is None:
            reply = self._http.get(self._url, {"f": "json"})
            self._layer = LayerInfo.parse(reply.body, reply.headers.get("etag"))
        return self._layer

    def probe(self) -> Probe:
        """Cheap: the metadata by a conditional request (a 304 costs no body) and the row count."""
        etag = self._known_etag
        modified: datetime | None = None
        edit: int | None = None
        reply = self._http.get(self._url, {"f": "json"}, validators=Validators(etag=etag) if etag else None)
        if reply.status != 304:
            self._layer = LayerInfo.parse(reply.body, reply.headers.get("etag"))
            edit = self._layer.last_edit_ms
        if edit is not None:
            modified = datetime.fromtimestamp(edit / 1000, tz=UTC)
        count = self.count()
        # Not the etag: this server gives a different one on every request, so it says nothing about the data.
        return Probe(fingerprint=f"layer={self.digest};count={count}", modified_at=modified, strong=edit is not None)

    def count(self) -> int | None:
        if self._count is None and self._options.envelopes:
            self._count = len(self.object_ids())
        elif self._count is None:
            reply = self._http.get(f"{self._url}/query", {"where": self._where, "returnCountOnly": "true", "f": "json"})
            value = arcgis_json(reply.body).get("count")
            if not isinstance(value, int):
                raise ChangedShapeError("returnCountOnly gave no integer `count`")
            self._count = value
        return self._count

    # -- paging -----------------------------------------------------------------------------------------------------

    def pages(self) -> Iterator[bytes]:
        """Every row with its attributes (and its geometry, unless the layer is gappy: see `geometry_pages`)."""
        if self._options.envelopes:
            return self._id_pages()
        if self._options.gappy:
            return self._keyset_pages()
        return self._offset_pages() if self.layer().paginates else self._id_pages()

    def _offset_pages(self) -> Iterator[bytes]:
        offset, order = 0, self._order
        while True:
            params = self._query(self._where, order=order, offset=offset)
            try:
                body = self._cached(f"offset-{offset:09d}", params)
            except ArcgisQueryError as exc:
                # A layer whose object id has another name refuses the default order. Only the default is replaced.
                oid = self.layer().object_id_field
                if exc.code != 400 or "order_by" in self._options.model_fields_set or order == oid:
                    raise
                order = oid
                continue
            features = self._features(body)
            yield body
            if not arcgis_json(body).get("exceededTransferLimit") or not features:
                return
            offset += len(features)

    def _keyset_pages(self) -> Iterator[bytes]:
        """Attributes only, by object id: each page asks for the ids after the last one received."""
        oid = self.layer().object_id_field
        last = -1
        while True:
            params = self._query(f"{oid}>{last}", order=oid, geometry=False)
            body = self._cached(f"after-{last:09d}", params)
            features = self._features(body)
            yield body
            if not features:
                return
            last_id = cast("dict[str, Any]", features[-1]["attributes"]).get(oid)
            if not isinstance(last_id, int):
                raise ChangedShapeError(f"a feature has no integer {oid}")
            if len(features) < self._size and not arcgis_json(body).get("exceededTransferLimit"):
                return
            last = last_id

    def _id_pages(self) -> Iterator[bytes]:
        """A study area, or a layer that cannot page, is read by object id in chunks, so a feature in two boxes is
        fetched once."""
        ids = self.object_ids()
        layer = self.layer()
        size = ID_CHUNK if layer.paginates else min(ID_CHUNK, layer.max_record_count or ID_CHUNK)
        for start in range(0, len(ids), size):
            params = self._query("1=1", order=layer.object_id_field)
            del params["where"]
            chunk = ids[start : start + size]
            params["objectIds"] = ",".join(str(i) for i in chunk)
            key = f"ids-{start:09d}"
            yield self._cached(key, params) if layer.paginates else self._whole_chunk(key, params, chunk)

    def geometry_pages(self) -> Iterator[bytes]:
        """Gappy layers only: the geometry of every row the server will give it for, over windows of object ids.

        Each is a window's response as served (the object id and the geometry); a window the server failed is
        not a page. Rows with no geometry afterwards are the layer's gap.
        """
        if not self._options.gappy:
            return
        ids = self.object_ids()
        step = self._options.geometry_window
        for start in range(0, len(ids), step):
            yield from self._cover(ids[start : start + step])

    def object_ids(self) -> list[int]:
        """Every object id the source reads, sorted: one request, or one for each envelope of a study area."""
        if self._ids is None:
            found: set[int] = set()
            for envelope in self._options.envelopes or (None,):
                params: dict[str, str | int] = {"where": self._where, "returnIdsOnly": "true", "f": "json"}
                if envelope is not None:
                    params |= {
                        "geometry": ",".join(f"{v:.6f}" for v in envelope),
                        "geometryType": "esriGeometryEnvelope",
                        "inSR": 4326,
                        "spatialRel": "esriSpatialRelIntersects",
                    }
                ids = arcgis_json(self._http.get(f"{self._url}/query", params).body).get("objectIds")
                if ids is not None and not (
                    isinstance(ids, list) and all(isinstance(i, int) for i in cast("list[object]", ids))
                ):
                    raise ChangedShapeError("returnIdsOnly gave no list of integer `objectIds`")
                found |= set(cast("list[int]", ids or []))
            self._ids = sorted(found)
        return self._ids

    def _cover(self, ids: list[int]) -> Iterator[bytes]:
        body = self._window(ids[0], ids[-1])
        if body is not None:
            yield body
            return
        if len(ids) == 1:
            return
        n = len(ids)
        probes = sorted({ids[0], ids[n // 4], ids[n // 2], ids[(3 * n) // 4], ids[-1]})
        if all(self._window(i, i) is None for i in probes):
            return  # first, quarter, middle, three-quarter and last all fail: the window is taken as failing
        mid = n // 2
        yield from self._cover(ids[:mid])
        yield from self._cover(ids[mid:])

    def _window(self, lo: int, hi: int) -> bytes | None:
        """The response for object ids `lo` to `hi`, or None when the server fails the query (a gap, not an error)."""
        oid = self.layer().object_id_field
        key = f"geometry-{lo:09d}-{hi:09d}"
        body = self.cache.get(key) if self.cache else None
        if body is None:
            params = self._query(f"{oid}>={lo} AND {oid}<={hi}", out_fields=oid)
            body = self._http.get(f"{self._url}/query", params, retries=2).body
            if self.cache:
                self.cache.put(key, body)
        try:
            arcgis_json(body)
        except ArcgisQueryError as exc:
            if exc.code == 400:
                return None
            raise
        return body

    # -- requests ---------------------------------------------------------------------------------------------------

    def _cached(self, key: str, params: dict[str, str | int]) -> bytes:
        body = self.cache.get(key) if self.cache else None
        if body is None:
            body = self._fetch(params)
            if self.cache:
                self.cache.put(key, body)
        return body

    def _whole_chunk(self, key: str, params: dict[str, str | int], ids: list[int]) -> bytes:
        """The rows of `ids` from a layer that cannot page: no `resultRecordCount`, and none may be missing."""
        body = self.cache.get(key) if self.cache else None
        if body is None:
            body = self._http.get(f"{self._url}/query", params, retries=2).body
            oid = self.layer().object_id_field
            got = {cast("dict[str, Any]", f.get("attributes") or {}).get(oid) for f in self._features(body)}
            if missing := set(ids) - got:
                raise ChangedShapeError(f"a query by object id gave {len(missing)} of {len(ids)} rows too few")
            if self.cache:
                self.cache.put(key, body)
        return body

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
        """Query parameters; paged (`resultRecordCount` is set at fetch) when `order` is given."""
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
        if self._out_sr is not None:
            params["outSR"] = self._out_sr
        if geometry and self._options.max_allowable_offset is not None:
            params["maxAllowableOffset"] = str(self._options.max_allowable_offset)
        return params

    def _fetch(self, params: dict[str, str | int]) -> bytes:
        """One page, retried; a transient failure halves the page size (`resultRecordCount`) and tries again."""
        while True:
            params = {**params, "resultRecordCount": self._size}
            try:
                body = self._http.get(f"{self._url}/query", params, retries=2).body
                arcgis_json(body)  # an error body or a cut-short body is raised here, so it can be halved
                return body
            except TransientError as exc:
                if self._size // 2 < self._options.min_page_size:
                    raise
                self._size //= 2
                self._log(f"  page {params.get('where')} failed ({exc}); trying {self._size} rows a page")


class _Prefixed:
    """A `PageCache` seen through a name, so the layers of one source do not share keys."""

    def __init__(self, cache: PageCache, prefix: str) -> None:
        self._cache, self._prefix = cache, prefix

    def get(self, key: str) -> bytes | None:
        return self._cache.get(f"{self._prefix}-{key}")

    def put(self, key: str, body: bytes) -> None:
        self._cache.put(f"{self._prefix}-{key}", body)

    def clear(self) -> None:
        self._cache.clear()


Layer = LiveLayer | StagedLayer


@connector("arcgis")
class ArcgisConnector:
    """Implements `connectors.ports.Connector`: a source of one or more layers, live or staged."""

    traits = Traits(
        points_at=PointsAt.SERVER,
        layer_in_path=r"/(?:MapServer|FeatureServer)/(?P<layer>\d+)$",
        layers_option="layers",
        layer_path="/{}",
        reads_study_area=True,
    )
    Options = ArcgisOptions

    def __init__(
        self,
        spec: ConnectorSpec,
        options: ArcgisOptions,
        context: ConnectorContext,
        *,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._options = options
        self._cache: PageCache | None = None
        etags = cast("Mapping[str, str | None]", context.known.get("etags") or {})
        digests = cast("Mapping[str, str | None]", context.known.get("digests") or {})
        out_sr = _epsg(spec.crs)
        names = options.layers or (DATA,)
        self._layers: dict[str, Layer] = {}
        for name in names:
            if options.staged is not None:
                self._layers[name] = StagedLayer(context.staging, options.staged, name)
            else:
                url = f"{spec.url.rstrip('/')}/{name}" if options.layers else spec.url
                self._layers[name] = LiveLayer(
                    url,
                    options,
                    out_sr,
                    context.http,
                    known_etag=etags.get(name),
                    known_digest=digests.get(name),
                    log=log or _stderr,
                )

    # -- the port ---------------------------------------------------------------------------------------------------

    @property
    def cache(self) -> PageCache | None:
        return self._cache

    @cache.setter
    def cache(self, cache: PageCache | None) -> None:
        self._cache = cache
        for name, layer in self._layers.items():
            layer.cache = _Prefixed(cache, name) if cache is not None else None

    @property
    def state(self) -> Mapping[str, Any]:
        return {
            "etags": {n: layer.etag for n, layer in self._layers.items()},
            "digests": {n: layer.digest for n, layer in self._layers.items()},
        }

    @property
    def left_out(self) -> Mapping[str, tuple[str, ...]]:
        """Table -> the fields it will not have, for the snapshot; layers with none are not named."""
        return {name: layer.left_out for name, layer in self._layers.items() if layer.left_out}

    def row_key(self, table: str) -> str | None:
        return self._layers[table].layer().object_id_field

    def probe(self) -> Probe:
        probes = {name: layer.probe() for name, layer in self._layers.items()}
        if len(probes) == 1:
            return next(iter(probes.values()))
        modified = [p.modified_at for p in probes.values() if p.modified_at is not None]
        return Probe(
            fingerprint=";".join(f"{n}={p.fingerprint}" for n, p in sorted(probes.items())),
            modified_at=max(modified) if modified else None,
            strong=all(p.strong for p in probes.values()),
        )

    def count(self) -> int | None:
        counts = [layer.count() for layer in self._layers.values()]
        return None if any(c is None for c in counts) else sum(cast("list[int]", counts))

    # A cap on the pages read from each layer: set only by a sampled run (`registry.Sampled`), never by a catalogue.
    max_pages: int | None = None

    def pages(self) -> Iterator[Page]:
        index = 0
        for name, layer in self._layers.items():
            for body in itertools.islice(layer.pages(), self.max_pages):
                yield Page(index=index, body=body, media_type=JSON, table=name)
                index += 1
            for body in itertools.islice(layer.geometry_pages(), self.max_pages):
                yield Page(index=index, body=body, media_type=JSON, table=name, part="geometry")
                index += 1

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        rows: dict[str, list[bytes]] = {name: [] for name in self._layers}
        geometry: dict[str, list[bytes]] = {name: [] for name in self._layers}
        for page in pages:
            (geometry if page.part == "geometry" else rows)[page.table].append(page.body)
        return {name: build_table(layer.layer(), rows[name], geometry[name]) for name, layer in self._layers.items()}


def _epsg(crs: str | None) -> int | None:
    if crs is None or not crs.startswith("EPSG:") or not crs[5:].isdigit():
        return None
    return int(crs[5:])
