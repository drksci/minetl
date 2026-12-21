"""The `arcgis` connector: an ArcGIS REST layer read by paged `/query` calls (PIPELINE 3.2).

- `probe()`: the layer's metadata by a conditional request (`If-None-Match` with the last `ETag`, so an unchanged
  layer costs no body where the server honours it), plus `returnCountOnly`. The fingerprint is a digest of the
  field list and edit date with the count, and is strong only when the layer reports `editingInfo.lastEditDate`.
  (MINOCC's server sends a different `ETag` on each request, so the etag is a request saver, never the fingerprint.)
- `pages()`: `orderByFields` the object id (unique and stable, unlike a publisher's own number),
  `resultOffset` paging, in the order of the offset. The bodies are yielded exactly as served.
- Resumable: every page received is put in the `PageCache` under its offset; a rerun reads those first and
  continues from the first offset not cached.
- `gappy` layers (`kind: arcgis_gappy`): a server that fails a query for the geometry of some rows (Queensland's
  mine openings, object ids 1210 to 9554, answer `error 400: Failed to execute query`). `pages()` then reads every
  row's attributes by object id (`returnGeometry=false`, keyset on the object id), so the layer is complete as a
  table, and `geometry_pages()` reads the geometry over windows of object ids. A failing window is probed at five
  single rows; if all five fail the window is taken as failing as a whole (the observed failure is one contiguous
  block of ids), otherwise it is bisected. A row whose geometry the server will not give stays without one: it is
  never given a position.
- A page that keeps failing with a transient error is retried at half the size (down to `min_page_size`),
  and paging carries on from the last good offset. Anything the client could not recover is raised typed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from minetl.connectors.ports import Page, PageCache, Probe
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError
from minetl.core.http import HttpClient, Validators

JSON = "application/json"
_TRANSIENT_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
_REFUSED_CODES = frozenset({401, 403, 498, 499})


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class ArcgisConfig(BaseModel):
    """The part of a catalogue entry this connector reads."""

    model_config = ConfigDict(frozen=True)

    url: str  # the layer, e.g. .../MapServer/12
    order_by: str = "objectid"
    page_size: int = 2000
    min_page_size: int = 100
    out_sr: int | None = None  # the EPSG code to ask for; None leaves the layer's own
    gappy: bool = False  # attributes first, geometry in windows of object ids (see the module docstring)
    geometry_window: int = 2000  # object ids per geometry request before a failing window is probed and split


class LayerField(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    type: str  # esriFieldTypeInteger, ...
    alias: str | None = None
    length: int | None = None


class LayerInfo(BaseModel):
    """What a layer says about itself (its metadata JSON), reduced to what extraction reads."""

    model_config = ConfigDict(frozen=True)

    geometry_type: str | None
    object_id_field: str
    fields: tuple[LayerField, ...]
    max_record_count: int | None = None
    last_edit_ms: int | None = None
    etag: str | None = None
    digest: str = ""  # of the field list, the geometry type and the edit date: what a schema change would move

    @classmethod
    def parse(cls, body: bytes, etag: str | None) -> LayerInfo:
        data = _json(body)
        try:
            fields = tuple(LayerField.model_validate(f) for f in cast("list[Any]", data["fields"]))
        except (KeyError, ValidationError, TypeError) as exc:
            raise ChangedShapeError(f"layer metadata has no readable `fields`: {type(exc).__name__}") from None
        oid = [f.name for f in fields if f.type == "esriFieldTypeOID"]
        if len(oid) != 1:
            raise ChangedShapeError(f"layer metadata names {len(oid)} object id fields, expected 1")
        editing = cast("dict[str, Any]", data.get("editingInfo") or {})
        last_edit = editing.get("lastEditDate")
        max_records = data.get("maxRecordCount")
        geometry_type = cast("str | None", data.get("geometryType"))
        shape = "|".join(f"{f.name}:{f.type}" for f in fields) + f"|{geometry_type}|{last_edit}"
        return cls(
            digest=hashlib.sha256(shape.encode()).hexdigest()[:16],
            geometry_type=geometry_type,
            object_id_field=oid[0],
            fields=fields,
            max_record_count=max_records if isinstance(max_records, int) else None,
            last_edit_ms=last_edit if isinstance(last_edit, int) else None,
            etag=etag,
        )


class ArcgisQueryError(ChangedShapeError):
    """The server answered a query with `{"error": {"code": ...}}`. `code` is the one it gave."""

    def __init__(self, message: str, *, code: int | None) -> None:
        super().__init__(message)
        self.code = code


def _json(body: bytes) -> dict[str, Any]:
    """Parse a body and turn an ArcGIS `{"error": ...}` (often served with HTTP 200) into a typed error."""
    try:
        data = cast("object", json.loads(body))
    except ValueError:
        # An HTML error page from a proxy, or a body cut short: worth another try, so transient.
        raise TransientError(f"response is not JSON ({len(body)} bytes)") from None
    if not isinstance(data, dict):
        raise ChangedShapeError("response is JSON but not an object")
    obj = cast("dict[str, Any]", data)
    if "error" in obj:
        err = obj["error"]
        code = cast("dict[str, Any]", err).get("code") if isinstance(err, dict) else None
        message = str(cast("dict[str, Any]", err).get("message", "")) if isinstance(err, dict) else str(err)
        text = f"arcgis error {code}: {message}"
        if code in _TRANSIENT_CODES:
            raise TransientError(text)
        if code in _REFUSED_CODES:
            raise RefusedError(text)
        raise ArcgisQueryError(text, code=code if isinstance(code, int) else None)
    return obj


class ArcgisConnector:
    """Implements `connectors.ports.Connector` for one layer."""

    kind = "arcgis"

    def __init__(
        self,
        config: ArcgisConfig,
        http: HttpClient,
        *,
        cache: PageCache | None = None,
        known_etag: str | None = None,
        known_digest: str | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._config = config
        self._http = http
        self.cache = cache
        self._known_etag = known_etag
        self._known_digest = known_digest
        self._log = log or _stderr
        self._layer: LayerInfo | None = None
        self._count: int | None = None
        self._ids: list[int] | None = None
        self._size = config.page_size

    @property
    def digest(self) -> str | None:
        return self._layer.digest if self._layer else self._known_digest

    @property
    def etag(self) -> str | None:
        """The layer's etag as last seen: from the response, or the one given when a 304 said nothing changed."""
        return self._layer.etag if self._layer else self._known_etag

    # -- metadata ---------------------------------------------------------------------------------------------------

    def layer(self) -> LayerInfo:
        """The layer's metadata, fetched once per connector."""
        if self._layer is None:
            reply = self._http.get(self._config.url, {"f": "json"})
            self._layer = LayerInfo.parse(reply.body, reply.headers.get("etag"))
        return self._layer

    def probe(self) -> Probe:
        """Cheap: the metadata by a conditional request (a 304 costs no body) and the row count."""
        etag = self._known_etag
        modified: datetime | None = None
        strong = False
        edit: int | None = None
        reply = self._http.get(self._config.url, {"f": "json"}, validators=Validators(etag=etag) if etag else None)
        if reply.status != 304:
            self._layer = LayerInfo.parse(reply.body, reply.headers.get("etag"))
            etag, edit = self._layer.etag, self._layer.last_edit_ms
        if edit is not None:
            strong = True
            modified = datetime.fromtimestamp(edit / 1000, tz=UTC)
        count = self.count()
        # Not the etag: this server gives a different one on every request, so it says nothing about the data.
        return Probe(fingerprint=f"layer={self.digest};count={count}", modified_at=modified, strong=strong)

    def count(self) -> int | None:
        if self._count is None:
            reply = self._http.get(
                f"{self._config.url.rstrip('/')}/query", {"where": "1=1", "returnCountOnly": "true", "f": "json"}
            )
            value = _json(reply.body).get("count")
            if not isinstance(value, int):
                raise ChangedShapeError("returnCountOnly gave no integer `count`")
            self._count = value
        return self._count

    # -- paging -----------------------------------------------------------------------------------------------------

    def pages(self) -> Iterator[Page]:
        """Every row with its attributes (and its geometry, unless the layer is gappy: see `geometry_pages`)."""
        if self._config.gappy:
            return self._keyset_pages()
        return self._offset_pages()

    def _offset_pages(self) -> Iterator[Page]:
        offset = 0
        index = 0
        while True:
            params = self._query("1=1", order=self._config.order_by, offset=offset)
            body = self._cached(f"offset-{offset:09d}", params)
            features = self._features(body)
            yield Page(index=index, body=body, media_type=JSON)
            index += 1
            received = len(features)
            if not _json(body).get("exceededTransferLimit") or received == 0:
                return
            offset += received

    def _keyset_pages(self) -> Iterator[Page]:
        """Attributes only, by object id: each page asks for the ids after the last one received."""
        oid = self.layer().object_id_field
        last = -1
        index = 0
        while True:
            params = self._query(f"{oid}>{last}", order=oid, geometry=False)
            body = self._cached(f"after-{last:09d}", params)
            features = self._features(body)
            yield Page(index=index, body=body, media_type=JSON)
            index += 1
            if not features:
                return
            last_id = cast("dict[str, Any]", features[-1]["attributes"]).get(oid)
            if not isinstance(last_id, int):
                raise ChangedShapeError(f"a feature has no integer {oid}")
            exceeded = _json(body).get("exceededTransferLimit")
            if len(features) < self._size and not exceeded:
                return
            last = last_id

    def geometry_pages(self) -> Iterator[Page]:
        """Gappy layers only: the geometry of every row the server will give it for, over windows of object ids.

        Each page is a window's response as served (the object id and the geometry); a window the server failed is
        not a page. Rows with no geometry afterwards are the layer's gap.
        """
        if not self._config.gappy:
            return
        index = 0
        ids = self.object_ids()
        step = self._config.geometry_window
        for start in range(0, len(ids), step):
            for body in self._cover(ids[start : start + step]):
                yield Page(index=index, body=body, media_type=JSON)
                index += 1

    def object_ids(self) -> list[int]:
        """Every object id of the layer, sorted, in one request."""
        if self._ids is None:
            reply = self._http.get(
                f"{self._config.url.rstrip('/')}/query", {"where": "1=1", "returnIdsOnly": "true", "f": "json"}
            )
            ids = _json(reply.body).get("objectIds")
            if not isinstance(ids, list) or not all(isinstance(i, int) for i in cast("list[object]", ids)):
                raise ChangedShapeError("returnIdsOnly gave no list of integer `objectIds`")
            self._ids = sorted(cast("list[int]", ids))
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
        cached = self.cache.get(key) if self.cache else None
        body = cached
        if body is None:
            params = self._query(f"{oid}>={lo} AND {oid}<={hi}", out_fields=oid)
            body = self._http.get(f"{self._config.url.rstrip('/')}/query", params, retries=2).body
            if self.cache:
                self.cache.put(key, body)
        try:
            _json(body)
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

    @staticmethod
    def _features(body: bytes) -> list[Any]:
        features = _json(body).get("features")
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
        if self._config.out_sr is not None:
            params["outSR"] = self._config.out_sr
        return params

    def _fetch(self, params: dict[str, str | int]) -> bytes:
        """One page, retried; a transient failure halves the page size (`resultRecordCount`) and tries again."""
        while True:
            params = {**params, "resultRecordCount": self._size}
            try:
                body = self._http.get(f"{self._config.url.rstrip('/')}/query", params, retries=2).body
                _json(body)  # an error body or a cut-short body is raised here, so it can be halved
                return body
            except TransientError as exc:
                if self._size // 2 < self._config.min_page_size:
                    raise
                self._size //= 2
                self._log(f"  page {params.get('where')} failed ({exc}); trying {self._size} rows a page")
