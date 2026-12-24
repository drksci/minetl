"""Fakes shared by the minetl tests: an ArcGIS layer served from recorded features, no network."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from minetl.core.errors import TransientError
from minetl.core.http import HostStats, HttpResponse, Validators

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "minetl" / "arcgis"
LAYER_URL = "https://example.test/arcgis/rest/services/Mining/MapServer/12"


def recorded_layer() -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads((FIXTURES / "layer.json").read_text()))


def recorded_features() -> list[dict[str, Any]]:
    """Six features recorded from the live MINOCC layer (attributes and point geometry as served)."""
    return cast("list[dict[str, Any]]", json.loads((FIXTURES / "features.json").read_text())["features"])


class FakeArcgis:
    """Implements `core.http.HttpClient` for one layer and records every request.

    Knobs: `features` (the rows served), `etag`, `count_override`, `fail_pages` (exceptions raised for the next
    page requests, in order), `max_per_page` (the server's own limit) and `layer` (the metadata JSON).
    """

    def __init__(self, features: list[dict[str, Any]] | None = None) -> None:
        self.features = list(recorded_features() if features is None else features)
        self.layer = recorded_layer()
        self.etag: str | None = '"v1"'
        self.count_override: int | None = None
        self.fail_pages: list[Exception] = []
        self.max_per_page = 2000
        self.calls: list[tuple[str, int, int]] = []  # (kind, offset, size) of every request
        self.not_modified = 0
        self._requests = 0
        self._bytes = 0

    # -- the port ---------------------------------------------------------------------------------------------------

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise AssertionError("FakeArcgis takes no POST")

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
        max_bytes: int | None = None,
        alternates: Sequence[str] = (),
        to: Path | None = None,
        **_: Any,
    ) -> HttpResponse:
        """With `to` the body is written there, as the client does."""
        reply = self._answer(url, params, validators)
        if to is None or reply.status != 200:
            return reply
        to.write_bytes(reply.body)
        return reply._replace(body=b"")

    def _answer(self, url: str, params: Mapping[str, str | int] | None, validators: Validators | None) -> HttpResponse:
        params = dict(params or {})
        if url.rstrip("/").endswith("/query"):
            return self._query(params)
        self.calls.append(("layer", 0, 0))
        if validators and validators.etag and validators.etag == self.etag:
            self.not_modified += 1
            return HttpResponse(304, {}, b"")
        headers = {"etag": self.etag} if self.etag else {}
        return self._reply(self.layer, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return {"example.test": HostStats(requests=self._requests, bytes=self._bytes)}

    # -- the layer --------------------------------------------------------------------------------------------------

    def _reply(self, payload: object, headers: dict[str, str] | None = None) -> HttpResponse:
        body = json.dumps(payload).encode()
        self._requests += 1
        self._bytes += len(body)
        return HttpResponse(200, headers or {}, body)

    def _query(self, params: dict[str, str | int]) -> HttpResponse:
        if params.get("returnCountOnly"):
            self.calls.append(("count", 0, 0))
            count = len(self.features) if self.count_override is None else self.count_override
            return self._reply({"count": count})
        if params.get("returnIdsOnly"):
            self.calls.append(("ids", 0, 0))
            return self._reply({"objectIds": [f["attributes"]["objectid"] for f in self.features]})
        offset, size = int(params["resultOffset"]), int(params["resultRecordCount"])
        self.calls.append(("page", offset, size))
        if self.fail_pages:
            raise self.fail_pages.pop(0)
        size = min(size, self.max_per_page)
        rows = self.features[offset : offset + size]
        page: dict[str, Any] = {"features": rows}
        if offset + size < len(self.features):
            page["exceededTransferLimit"] = True
        return self._reply(page)

    @property
    def page_calls(self) -> list[tuple[int, int]]:
        return [(o, s) for kind, o, s in self.calls if kind == "page"]


def transient(message: str = "HTTP 503") -> TransientError:
    return TransientError(message)


def make_connector(fake: Any, **kw: Any) -> Any:
    """The `arcgis` connector over a fake server: keyword arguments are its options, plus `cache` and the remembered
    `known_etag` and `known_digest` of an earlier run."""
    from minetl.connectors.arcgis import ArcgisConnector, ArcgisOptions
    from minetl.connectors.ports import ConnectorContext, ConnectorSpec
    from minetl.publish.stores import LocalObjectStore

    cache = kw.pop("cache", None)
    known = {"etags": {"data": kw.pop("known_etag", None)}, "digests": {"data": kw.pop("known_digest", None)}}
    options = ArcgisOptions(page_size=kw.pop("page_size", 2), min_page_size=kw.pop("min_page_size", 1), **kw)
    spec = ConnectorSpec(source_id="au_qld_minocc", kind="arcgis", url=LAYER_URL, crs="EPSG:4283")
    context = ConnectorContext(http=fake, staging=LocalObjectStore(Path("/nonexistent")), known=known)
    made = ArcgisConnector(spec, options, context, log=_silent)
    if cache is not None:
        made.cache = cache
    return made


def _silent(_message: str) -> None:
    return None
