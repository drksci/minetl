"""The `ogc_api` connector kind: OGC API - Features collections read as GeoJSON pages.

`url` is one collection (`.../collections/<id>`), read as the table `data`; with `options.collections` it is the API's
root, and each collection named is a table of that name.

    collections: [a, b]   the collections of one API that make up the source
    page_size             features a page (`limit`)
    format: json          the `f` query parameter of the first request; null sends none

- `probe()`: `numberMatched` of a one-feature request for each collection. A count can stay equal while rows change, so
  the fingerprint is weak; a service that gives no count is read once each cadence period.
- `pages()`: the first page of `items`, then the `next` link each page serves, on the same host only. Bodies are kept
  exactly as served.
- `decode()`: the columns of `wfs.py` (`feature_id`, every property, `geometry_wkb`); a numeric id is written as text,
  and a feature with no id has a null `feature_id`, so its table then has no row key.
  Geometry is the service's default, CRS84 (longitude, latitude), so an entry's `crs` is unset or EPSG:4326: asking for
  another geographic CRS would swap the axes.
"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.connectors.ports import ConnectorContext, ConnectorSpec, FormatOptions, Page, PageCache, PagedOptions, Probe
from minetl.connectors.registry import PointsAt, Traits, connector
from minetl.connectors.wfs import FEATURE_ID, build_table
from minetl.core.errors import ChangedShapeError, OptionsError, TransientError

DATA = "data"
GEOJSON = "application/geo+json"


class OgcApiOptions(PagedOptions, FormatOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    collections: tuple[str, ...] = ()
    page_size: int = 1000
    format: str | None = "json"


def _collection(body: bytes) -> dict[str, Any]:
    if body.lstrip()[:1] != b"{":
        raise ChangedShapeError(f"an OGC API page is not JSON: {body[:200]!r}")
    try:
        page = cast("dict[str, Any]", json.loads(body))
    except ValueError as exc:
        raise TransientError(f"an OGC API page is cut short: {exc}") from None
    if page.get("type") != "FeatureCollection" or not isinstance(page.get("features"), list):
        raise ChangedShapeError("an OGC API page is not a GeoJSON FeatureCollection")
    return page


def _next(page: dict[str, Any], url: str) -> str | None:
    """The `next` link of a page, resolved against the request; a link to another host is refused."""
    for link in cast("list[dict[str, Any]]", page.get("links") or []):
        if link.get("rel") == "next" and isinstance(link.get("href"), str):
            found = urllib.parse.urljoin(url, link["href"])
            if urllib.parse.urlsplit(found)[:2] != urllib.parse.urlsplit(url)[:2]:
                raise ChangedShapeError(f"the next page is on another host: {urllib.parse.urlsplit(found).netloc}")
            return found
    return None


@connector("ogc_api")
class OgcApiConnector:
    """Implements `connectors.ports.Connector` for the collections of one API."""

    traits = Traits(
        points_at=PointsAt.SERVER,
        layer_in_path=r"^(?P<server>.*)/collections/(?P<layer>[^/]+)(/items)?$",
        layers_option="collections",
        layer_path="/collections/{}",
        standard_crs="EPSG:4326",
    )
    Options = OgcApiOptions

    def __init__(self, spec: ConnectorSpec, options: OgcApiOptions, context: ConnectorContext) -> None:
        if spec.crs not in (None, "EPSG:4326"):
            raise OptionsError(f"{spec.source_id}: an ogc_api source is read in CRS84; leave crs unset, not {spec.crs}")
        self._spec, self._options, self._http = spec, options, context.http
        self.cache: PageCache | None = None
        self.max_pages: int | None = None  # a sample stops after this many pages of each table
        self._unkeyed: set[str] = set()  # tables `decode` found a feature without an id in
        self._ids: dict[str, str] = {}  # table -> our id column, as `decode` named it

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return None if table in self._unkeyed else self._ids.get(table, FEATURE_ID)

    def _tables(self) -> list[tuple[str, str]]:
        """(table, address of its items)."""
        root = self._spec.url.rstrip("/")
        if not self._options.collections:
            return [(DATA, f"{root}/items")]
        return [(c, f"{root}/collections/{urllib.parse.quote(c)}/items") for c in self._options.collections]

    def _params(self, limit: int) -> dict[str, str | int]:
        params: dict[str, str | int] = {"limit": limit}
        if self._options.format:
            params["f"] = self._options.format
        return params

    def _matched(self) -> list[int | None]:
        found: list[int | None] = []
        for _, url in self._tables():
            matched = _collection(self._http.get(url, self._params(1)).body).get("numberMatched")
            found.append(matched if isinstance(matched, int) else None)
        return found

    def probe(self) -> Probe:
        counts = ",".join(f"{table}={n}" for (table, _), n in zip(self._tables(), self._matched(), strict=True))
        return Probe(fingerprint=f"count:{counts}", strong=False)

    def count(self) -> int | None:
        matched = self._matched()
        return None if None in matched else sum(n for n in matched if n is not None)

    def pages(self) -> Iterator[Page]:
        index = 0
        for table, items in self._tables():
            url, params = items, self._params(self._options.page_size)
            seen: set[str] = set()
            number = 0
            while url not in seen and (self.max_pages is None or number < self.max_pages):
                seen.add(url)
                key = f"{table}-{number:06d}"
                body = self.cache.get(key) if self.cache else None
                if body is None:
                    body = self._http.get(url, params).body
                    _collection(body)  # an error document is never kept
                    if self.cache:
                        self.cache.put(key, body)
                page = _collection(body)
                yield Page(index=index, body=body, media_type=GEOJSON, table=table)
                index, number = index + 1, number + 1
                following = _next(page, url)
                if following is None or not page["features"]:
                    break
                url, params = following, None
            else:
                if url in seen:
                    raise ChangedShapeError(f"the next link of {table} leads back to a page already read")

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        features: dict[str, list[dict[str, Any]]] = {}
        for page in pages:
            rows = features.setdefault(page.table, [])
            rows.extend(cast("list[dict[str, Any]]", _collection(page.body)["features"]))
        self._unkeyed = {table for table, rows in features.items() if any(f.get("id") is None for f in rows)}
        tables = {table: build_table(rows, require_id=False) for table, rows in features.items()}
        self._ids = {name: table.column_names[0] for name, table in tables.items()}
        return tables
